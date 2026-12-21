from pathlib import Path
from typing import Annotated

from fastapi import File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import ValidationError

from toolsku.handlers.compression import display_filename, submit_compression
from toolsku.schemas.compression import ImageCompressionRequest, image_validation_error
from toolsku.utils.image import FORMAT_BY_SUFFIX


async def create_image_job(
    request: Request,
    file: Annotated[UploadFile, File()],
    size_option: Annotated[str, Form()] = "recommended",
    custom_size_kb: Annotated[str | None, Form()] = None,
    output_format: Annotated[str, Form()] = "source",
) -> dict[str, object]:
    try:
        settings = ImageCompressionRequest.model_validate({
            "size_option": size_option,
            "custom_size_kb": custom_size_kb,
            "output_format": output_format,
        })
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=image_validation_error(exc)) from exc
    filename = display_filename(file.filename)
    if Path(filename).suffix.lower() not in FORMAT_BY_SUFFIX:
        await file.close()
        raise HTTPException(status_code=415, detail="Choose a JPG, PNG, or WebP image.")

    return await submit_compression(request, filename, file, settings)


async def get_image_job(request: Request, job_id: str) -> dict[str, object]:
    job = request.app.state.compression.lookup(job_id, "image")
    if job is None:
        raise HTTPException(status_code=404, detail="This image compression job could not be found.")
    return job.public_data()


async def download_image_job(request: Request, job_id: str) -> FileResponse:
    job = request.app.state.compression.download(job_id, "image")
    if job is None:
        raise HTTPException(status_code=404, detail="This compressed image is no longer available.")
    media_types = {"jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
    output_format = job.output_format
    stem = Path(job.filename).stem or "image"
    return FileResponse(
        path=job.output_path,
        media_type=media_types[output_format],
        filename=f"compressed-{stem}{job.output_path.suffix}",
        headers={"X-Content-Type-Options": "nosniff"},
    )
