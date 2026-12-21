import asyncio
import shutil
import tempfile
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from python_multipart.exceptions import MultipartParseError
from starlette.datastructures import FormData, UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.types import Receive, Scope, Send

from toolsku.watermark import (
    UnsupportedFormat,
    UploadInfo,
    UploadTooLarge,
    WatermarkError,
    validate_request_size,
    validate_upload_size,
    validate_watermark,
)
from toolsku.watermark_jobs import Job, WatermarkJobs

router = APIRouter(prefix="/api/watermark-jobs")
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


async def _store(directory: Path, field: str, upload: UploadFile) -> Path:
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
            await asyncio.to_thread(target.write, chunk)
    validate_upload_size(field, total)
    signatures = {
        ".pdf": b"%PDF-", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff",
        ".png": b"\x89PNG\r\n\x1a\n", ".webp": b"RIFF",
    }
    if not header.startswith(signatures[suffix]) or (suffix == ".webp" and header[8:] != b"WEBP"):
        raise UnsupportedFormat("File contents do not match the extension.")
    return path


@router.post("", status_code=202)
async def submit(request: Request) -> JSONResponse:
    origins = request.headers.getlist("origin")
    if origins and origins != [f"{request.url.scheme}://{request.url.netloc}"]:
        raise error(403, "Cross-origin uploads are not allowed.")
    service: WatermarkJobs = request.app.state.watermarks
    if service.queue.qsize() + service.uploading >= service.queue.maxsize:
        raise error(503, "The watermark queue is full. Try again later.")

    # Reserve a waiting slot before the first await, including concurrent uploads.
    service.uploading += 1
    directory = None
    try:
        form = await _parse(request)
        try:
            settings = validate_watermark(
                (key, UploadInfo(value.filename or "", value.size or 0)
                 if isinstance(value, UploadFile) else value)
                for key, value in form.multi_items()
            )
            directory = Path(tempfile.mkdtemp(dir=service.root))
            source = await _store(directory, "file", form["file"])
            logo = await _store(directory, "logo", form["logo"]) if "logo" in form else None
        finally:
            await form.close()
        job = Job(str(uuid4()), source, directory / ("watermarked" + source.suffix), logo)
        service.queue.put_nowait((job, settings))
        service.jobs[job.id] = job
        directory = None
        return JSONResponse(job.public_data(), status_code=202, headers=PRIVATE)
    except UploadTooLarge as exc:
        raise error(413, str(exc)) from exc
    except UnsupportedFormat as exc:
        raise error(415, str(exc)) from exc
    except WatermarkError as exc:
        raise error(422, str(exc)) from exc
    finally:
        service.uploading -= 1
        if directory:
            shutil.rmtree(directory, ignore_errors=True)


@router.get("/{job_id}")
async def status(request: Request, job_id: str) -> JSONResponse:
    job = request.app.state.watermarks.lookup(job_id)
    if not job:
        raise error(404, "Watermark job unavailable.")
    return JSONResponse(job.public_data(), headers=PRIVATE)


class Download(FileResponse):
    def __init__(self, job: Job, service: WatermarkJobs) -> None:
        self.job = job
        self.service = service
        super().__init__(
            job.output, filename=job.output.name, media_type=MEDIA[job.output.suffix],
            headers={**PRIVATE, "X-Content-Type-Options": "nosniff"},
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        self.job.downloads += 1
        try:
            await super().__call__(scope, receive, send)
        finally:
            self.job.downloads -= 1
            if self.job.id not in self.service.jobs:
                self.job.cleanup()


@router.get("/{job_id}/download")
async def download(request: Request, job_id: str) -> FileResponse:
    service = request.app.state.watermarks
    job = service.lookup(job_id)
    if not job or job.status != "completed" or not job.output.is_file():
        raise error(404, "Watermarked file unavailable.")
    return Download(job, service)
