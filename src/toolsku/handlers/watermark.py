import asyncio
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from python_multipart.exceptions import MultipartParseError
from starlette.datastructures import FormData, UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.types import Receive, Scope, Send

from toolsku.schemas.watermark import (
    UnsupportedFormat,
    UploadInfo,
    UploadTooLarge,
    WatermarkError,
    validate_request_size,
    validate_upload_size,
    validate_watermark,
)
from toolsku.services.watermark.jobs import WatermarkJob, WatermarkJobs
from toolsku.utils.file import run_file_task
from toolsku.utils.image import FORMAT_BY_SUFFIX, image_format_from_header

PRIVATE = {"Cache-Control": "no-store"}
MEDIA = {
    ".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".png": "image/png", ".webp": "image/webp",
}


def error(status: int, detail: str) -> HTTPException:
    return HTTPException(status, detail, headers=PRIVATE)


class UploadParser(MultiPartParser):
    complete = False

    def on_end(self) -> None:
        self.complete = True


async def _parse(request: Request) -> FormData:
    if request.headers.get("content-type", "").split(";")[0].lower() != "multipart/form-data":
        raise error(400, "Expected multipart form data.")
    length = request.headers.get("content-length")
    if length is not None:
        if not length.isascii() or not length.isdigit() or len(length) > 20:
            raise error(400, "Invalid content length.")
        validate_request_size(int(length))

    async def limited_stream():
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            try:
                validate_request_size(total)
            except UploadTooLarge as exc:
                # Starlette closes partially spooled files on multipart exceptions.
                raise MultiPartException(str(exc)) from exc
            yield chunk

    parser = UploadParser(request.headers, limited_stream(), max_files=3, max_fields=12)
    try:
        form = await parser.parse()
    except MultiPartException as exc:
        if isinstance(exc.__cause__, UploadTooLarge):
            raise exc.__cause__
        if exc.message.startswith("Too many"):
            raise error(422, "Too many form entries.") from exc
        raise error(400, "Invalid multipart body.") from exc
    except (MultipartParseError, ValueError) as exc:
        raise error(400, "Invalid multipart body.") from exc
    if not parser.complete:
        await form.close()
        raise error(400, "Incomplete multipart body.")
    return form


async def _store(directory: Path, field: str, upload: UploadFile | str) -> Path:
    if not isinstance(upload, UploadFile):
        raise WatermarkError("Expected a file upload.")
    suffix = Path(upload.filename or "").suffix.lower()
    path = directory / (field + suffix)
    total = 0
    header = b""
    # "x" creates the file only if it doesn't exist, and "b" writes raw upload bytes.
    with path.open("xb") as target:
        while chunk := await upload.read(1024 * 1024):
            if not total:
                header = chunk[:12]
            total += len(chunk)
            validate_upload_size(field, total)
            await run_file_task(target.write, chunk)
    validate_upload_size(field, total)
    if suffix == ".pdf":
        matches = header.startswith(b"%PDF-")
    else:
        matches = image_format_from_header(header) == FORMAT_BY_SUFFIX[suffix]
    if not matches:
        raise UnsupportedFormat("File contents do not match the extension.")
    return path


async def submit(request: Request) -> JSONResponse:
    origins = request.headers.getlist("origin")
    if origins and origins != [f"{request.url.scheme}://{request.url.netloc}"]:
        raise error(403, "Cross-origin uploads are not allowed.")
    service: WatermarkJobs = request.app.state.watermarks
    try:
        with service.reserve() as directory:
            form = await _parse(request)
            try:
                settings = validate_watermark(
                    (key, UploadInfo(value.filename or "", value.size or 0)
                     if isinstance(value, UploadFile) else value)
                    for key, value in form.multi_items()
                )
                source = await _store(directory, "file", form["file"])
                logo = await _store(directory, "logo", form["logo"]) if "logo" in form else None
            finally:
                await form.close()
            job = service.enqueue(source, logo, settings)
        return JSONResponse(job.public_data(), status_code=202, headers=PRIVATE)
    except asyncio.QueueFull as exc:
        raise error(503, "The watermark queue is full. Try again later.") from exc
    except UploadTooLarge as exc:
        raise error(413, str(exc)) from exc
    except UnsupportedFormat as exc:
        raise error(415, str(exc)) from exc
    except WatermarkError as exc:
        raise error(422, str(exc)) from exc


async def status(request: Request, job_id: str) -> JSONResponse:
    job = request.app.state.watermarks.lookup(job_id)
    if not job:
        raise error(404, "Watermark job unavailable.")
    return JSONResponse(job.public_data(), headers=PRIVATE)


class Download(FileResponse):
    def __init__(self, job: WatermarkJob, service: WatermarkJobs) -> None:
        self.job = job
        self.service = service
        super().__init__(
            job.output, filename=job.output.name, media_type=MEDIA[job.output.suffix],
            headers={**PRIVATE, "X-Content-Type-Options": "nosniff"},
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        with self.service.active_download(self.job):
            await super().__call__(scope, receive, send)


async def download(request: Request, job_id: str) -> FileResponse:
    service = request.app.state.watermarks
    job = service.download(job_id)
    if job is None:
        raise error(404, "Watermarked file unavailable.")
    return Download(job, service)
