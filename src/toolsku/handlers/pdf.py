from pathlib import Path
from typing import Annotated

from fastapi import File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import ValidationError

from toolsku.core.logging import logger
from toolsku.handlers.compression import display_filename, submit_compression
from toolsku.schemas.compression import PDFCompressionRequest, pdf_validation_error


async def create_job(
    request: Request,
    file: Annotated[UploadFile, File()],
    size_option: Annotated[str, Form()] = "recommended",
    custom_size_mb: Annotated[str | None, Form()] = None,
    custom_size_kb: Annotated[str | None, Form()] = None,
) -> dict[str, object]:
    try:
        settings = PDFCompressionRequest.model_validate(
            {
                "size_option": size_option,
                "custom_size_mb": custom_size_mb,
                "custom_size_kb": custom_size_kb,
            }
        )
    except ValidationError as exc:
        detail, reason = pdf_validation_error(exc)
        logger.warning("Compression request rejected reason=%s", reason)
        raise HTTPException(status_code=422, detail=detail) from exc
    filename = display_filename(file.filename)
    if not filename.lower().endswith(".pdf"):
        logger.warning("PDF upload rejected reason=invalid_extension")
        await file.close()
        raise HTTPException(status_code=415, detail="Choose a PDF file to continue.")

    return await submit_compression(request, filename, file, settings)


async def get_job(request: Request, job_id: str) -> dict[str, object]:
    job = request.app.state.compression.lookup(job_id, "pdf")
    if job is None:
        logger.warning("PDF job lookup failed id=%s reason=not_found", job_id)
        raise HTTPException(status_code=404, detail="This compression job could not be found.")
    logger.info("PDF job status checked id=%s status=%s", job.id, job.status)
    return job.public_data()


async def download_job(request: Request, job_id: str) -> FileResponse:
    job = request.app.state.compression.download(job_id, "pdf")
    if job is None:
        logger.warning("PDF download rejected id=%s reason=unavailable", job_id)
        raise HTTPException(status_code=404, detail="This compressed PDF is no longer available.")
    stem = Path(job.filename).stem or "document"
    logger.info("PDF download served id=%s output_bytes=%s", job.id, job.output_size)
    return FileResponse(
        path=job.output_path,
        media_type="application/pdf",
        filename=f"compressed-{stem}.pdf",
        headers={"X-Content-Type-Options": "nosniff"},
    )
