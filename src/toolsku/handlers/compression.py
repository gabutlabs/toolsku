"""Shared HTTP handling for PDF and image compression uploads."""

import asyncio

from fastapi import HTTPException, Request, UploadFile

from toolsku.schemas.compression import ImageCompressionRequest, PDFCompressionRequest
from toolsku.services.compression import CompressionError
from toolsku.services.compression.image import ImageTooLargeError
from toolsku.services.compression.jobs import CompressionJobs, UploadTooLarge


def display_filename(filename: str | None) -> str:
    name = (filename or "document.pdf").replace("\\", "/").rsplit("/", 1)[-1]
    return name or "document.pdf"


async def submit_compression(
    request: Request,
    filename: str,
    file: UploadFile,
    settings: PDFCompressionRequest | ImageCompressionRequest,
) -> dict[str, object]:
    service: CompressionJobs = request.app.state.compression
    try:
        job = await service.submit(filename, file.file, settings)
        # Snapshot the queued response before closing a spooled upload yields to the worker.
        return job.public_data()
    except asyncio.QueueFull as exc:
        raise HTTPException(
            status_code=503,
            detail="The compression queue is full. Wait a moment, then try again.",
        ) from exc
    except (UploadTooLarge, ImageTooLargeError) as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except CompressionError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    finally:
        await file.close()
