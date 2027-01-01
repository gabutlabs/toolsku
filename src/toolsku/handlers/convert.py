import asyncio
import shutil
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from python_multipart.exceptions import MultipartParseError
from starlette.datastructures import FormData, UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.types import Receive, Scope, Send

from toolsku.schemas.convert import (
    MAX_FILES, MAX_UPLOAD_BYTES, ConvertError, ConvertUploadTooLarge, UploadInfo,
    validate_image_pdf_request, validate_pdf_request, validate_request_size,
)
from toolsku.services.convert.jobs import ConvertJob, ConvertJobs
from toolsku.utils.file import run_file_task
from toolsku.utils.image import FORMAT_BY_SUFFIX, image_format_from_header

PRIVATE = {"Cache-Control": "no-store"}
MEDIA = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".png": "image/png", ".zip": "application/zip"}


def error(status: int, detail: str) -> HTTPException:
    return HTTPException(status, detail, headers=PRIVATE)


class UploadParser(MultiPartParser):
    complete = False
    file_bytes = 0

    def on_part_data(self, data: bytes, start: int, end: int) -> None:
        if self._current_part.file is not None:
            self.file_bytes += end - start
            if self.file_bytes > MAX_UPLOAD_BYTES:
                raise ConvertUploadTooLarge("Choose files totaling up to 50 MB.")
        super().on_part_data(data, start, end)

    def on_end(self) -> None:
        self.complete = True

    async def parse(self) -> FormData:
        try:
            form = await super().parse()
            if not self.complete:
                raise MultiPartException("Incomplete multipart body.")
            return form
        except BaseException:
            # Also close partial spools on disconnect, cancellation or a parser error.
            for spool in self._files_to_close_on_error:
                spool.close()
            raise


async def _parse(request: Request) -> FormData:
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "multipart/form-data":
        raise error(400, "Expected multipart form data.")
    lengths = request.headers.getlist("content-length")
    if lengths:
        length = lengths[0]
        if len(lengths) != 1 or not length.isascii() or not length.isdigit() or len(length) > 20:
            raise error(400, "Invalid content length.")
        validate_request_size(int(length))

    async def limited_stream():
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            validate_request_size(total)
            yield chunk
        if lengths and total != int(lengths[0]):
            raise error(400, "Incorrect content length.")

    parser = UploadParser(request.headers, limited_stream(), max_files=MAX_FILES,
                          max_fields=4, max_part_size=4096)
    try:
        return await parser.parse()
    except ConvertUploadTooLarge:
        raise
    except MultiPartException as exc:
        if exc.message.startswith("Too many"):
            raise error(422, "Choose one PDF or up to 30 images with valid options.") from exc
        raise error(400, "Invalid multipart body.") from exc
    except (MultipartParseError, ValueError, LookupError) as exc:
        raise error(400, "Invalid multipart body.") from exc


def _store(directory: Path, uploads: list[UploadFile]) -> tuple[Path, ...]:
    sources = []
    for index, upload in enumerate(uploads):
        suffix = Path(upload.filename or "").suffix.lower()
        header = upload.file.read(12)
        if suffix == ".pdf":
            matches = header.startswith(b"%PDF-")
        else:
            matches = image_format_from_header(header) == FORMAT_BY_SUFFIX[suffix]
        if not matches:
            raise error(415, "File contents do not match the extension.")
        path = directory / f"input-{index}{suffix}"
        with path.open("xb") as target:
            target.write(header)
            shutil.copyfileobj(upload.file, target)
        sources.append(path)
    return tuple(sources)


async def submit(request: Request) -> JSONResponse:
    origins = request.headers.getlist("origin")
    if origins and origins != [f"{request.url.scheme}://{request.url.netloc}"]:
        raise error(403, "Cross-origin uploads are not allowed.")
    service: ConvertJobs = request.app.state.conversions
    try:
        with service.reserve() as directory:
            form = await _parse(request)
            try:
                uploads = [item for item in form.getlist("files") if isinstance(item, UploadFile)]
                suffixes = {Path(item.filename or "").suffix.lower() for item in uploads}
                if suffixes - FORMAT_BY_SUFFIX.keys() - {".pdf"}:
                    raise error(415, "Choose PDF, JPG, PNG or WebP files.")
                validate = validate_pdf_request if ".pdf" in suffixes else validate_image_pdf_request
                _, settings = validate(
                    (key, UploadInfo(value.filename or "", value.size or 0)
                     if isinstance(value, UploadFile) else value)
                    for key, value in form.multi_items()
                )
                sources = await run_file_task(_store, directory, uploads)
            finally:
                await form.close()
            job = service.enqueue(sources, settings)
        return JSONResponse(job.public_data(), status_code=202, headers=PRIVATE)
    except asyncio.QueueFull as exc:
        raise error(503, "The conversion queue is full. Try again later.") from exc
    except ConvertUploadTooLarge as exc:
        raise error(413, str(exc)) from exc
    except ConvertError as exc:
        raise error(422, str(exc)) from exc


async def status(request: Request, job_id: str) -> JSONResponse:
    job = request.app.state.conversions.lookup(job_id)
    if not job:
        raise error(404, "Conversion job unavailable.")
    return JSONResponse(job.public_data(), headers=PRIVATE)


class Download(FileResponse):
    def __init__(self, job: ConvertJob, service: ConvertJobs) -> None:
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
    service = request.app.state.conversions
    job = service.lookup(job_id)
    if not job or job.status != "completed" or not job.output.is_file():
        raise error(404, "Converted file unavailable.")
    return Download(job, service)
