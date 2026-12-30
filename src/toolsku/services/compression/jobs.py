"""Job admission, results and temporary storage for PDF and image compression."""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from typing import BinaryIO, Literal
from uuid import uuid4

from toolsku.core.logging import logger
from toolsku.schemas.compression import (
    MAX_UPLOAD_BYTES,
    CompressionJob,
    CompressionOutcome,
    ImageCompressionRequest,
    PDFCompressionRequest,
)
from toolsku.services.compression import CompressionError
from toolsku.services.compression.image import inspect_image
from toolsku.utils.file import run_file_task
from toolsku.utils.image import FORMAT_BY_SUFFIX

MAX_WAITING_JOBS = 8
UPLOAD_CHUNK_BYTES = 1024 * 1024
OUTPUT_SUFFIXES = {"jpeg": ".jpg", "png": ".png", "webp": ".webp"}


class UploadTooLarge(CompressionError):
    """The source exceeds the compression upload limit."""


def _store(upload: BinaryIO, path: Path, is_pdf: bool) -> int:
    """Copy a bounded stream, checking the PDF header before writing the first chunk."""
    total = 0
    with path.open("xb") as destination:
        while chunk := upload.read(UPLOAD_CHUNK_BYTES):
            if is_pdf and total == 0 and b"%PDF-" not in chunk[:1024]:
                raise CompressionError("This file doesn't look like a PDF.")
            total += len(chunk)
            if total > MAX_UPLOAD_BYTES:
                label = "PDF" if is_pdf else "image"
                raise UploadTooLarge(f"This {label} is larger than the 50 MB upload limit.")
            destination.write(chunk)
    if not total:
        if is_pdf:
            raise CompressionError("This file doesn't look like a PDF.")
        raise CompressionError("Choose an image file to continue.")
    return total


def _prepare_job(
    directory: Path,
    filename: str,
    upload: BinaryIO,
    settings: PDFCompressionRequest | ImageCompressionRequest,
) -> CompressionJob:
    """Prepare a private input file and resolve the output format before admission."""
    if isinstance(settings, PDFCompressionRequest):
        source = directory / "source.pdf"
        return CompressionJob(
            id=directory.name,
            filename=filename,
            directory=directory,
            source_path=source,
            output_path=directory / "compressed.pdf",
            original_size=_store(upload, source, is_pdf=True),
            target_mb=settings.target_mb,
            target_kb=settings.custom_size_kb,
        )

    source = directory / "source-image"
    size = _store(upload, source, is_pdf=False)
    image_format, width, height = inspect_image(source)
    if FORMAT_BY_SUFFIX.get(Path(filename).suffix.lower()) != image_format:
        raise CompressionError("The file extension doesn’t match the image format.")
    fmt = image_format if settings.output_format == "source" else settings.output_format
    return CompressionJob(
        id=directory.name,
        filename=filename,
        directory=directory,
        source_path=source,
        output_path=directory / f"compressed{OUTPUT_SUFFIXES[fmt]}",
        original_size=size,
        kind="image",
        target_mb=None,
        target_kb=settings.custom_size_kb,
        output_format=fmt,
        message=f"Image dimensions: {width} × {height} pixels.",
    )


def _missed_target_message(job: CompressionJob, size: int) -> str:
    if job.kind == "pdf":
        if job.target_kb is not None:
            smallest_size_kb = (size + 999) // 1_000
            return (
                f"We couldn't reduce this PDF to {job.target_kb} KB or less. "
                f"The smallest result was {smallest_size_kb} KB. "
                "Try a larger target."
            )
        smallest_size_mb = (size + 9_999) // 10_000 / 100
        return (
            f"We couldn't reduce this PDF to {job.target_mb} MB or less. "
            f"The smallest result was {smallest_size_mb:.2f} MB. "
            "Try a larger target."
        )
    if job.output_format == "png":
        return (
            f"PNG’s lossless compression couldn’t reduce this image to {job.target_kb} KB. "
            "Try WebP for a smaller file, or JPEG for a photo. "
            "JPEG fills transparent areas with white."
        )
    return f"We couldn’t reduce this image to {job.target_kb} KB or less. Try a larger limit."


def finish_job(job: CompressionJob, outcome: CompressionOutcome) -> None:
    """Publish only outputs that satisfy the requested size, if any."""
    output_size = outcome.output_size
    target_met = outcome.target_met
    target_bytes = job.target_bytes
    if job.kind == "pdf" and target_bytes is not None:
        output_size = job.output_path.stat().st_size
        target_met = outcome.target_met is True and output_size <= target_bytes
    job.output_size = output_size
    job.target_met = target_met
    job.output_format = outcome.output_format
    if target_met is False:
        job.status = "failed"
        job.message = _missed_target_message(job, output_size)
        logger.warning("%s target not met id=%s output_bytes=%s", job.kind, job.id, job.output_size)
        return
    job.status = "completed"
    job.message = outcome.message
    logger.info(
        "%s compression completed id=%s output_bytes=%s target_met=%s",
        job.kind, job.id, job.output_size, job.target_met,
    )


def cleanup_job(job: CompressionJob) -> None:
    """Keep only a completed download. Discard failed or interrupted work."""
    if job.status != "completed":
        shutil.rmtree(job.directory, ignore_errors=True)
        return
    for path in job.directory.iterdir():
        if path != job.output_path:
            path.unlink(missing_ok=True)


class CompressionJobs:
    """A single event loop owns admission and lookup for both compression tools."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.jobs: dict[str, CompressionJob] = {}
        self.queue: asyncio.Queue[CompressionJob] = asyncio.Queue(maxsize=MAX_WAITING_JOBS)
        self._preparing = 0

    async def submit(
        self,
        filename: str,
        upload: BinaryIO,
        settings: PDFCompressionRequest | ImageCompressionRequest,
    ) -> CompressionJob:
        """Stage the upload and publish the job only if a waiting slot is available."""
        # Reserve a slot before yielding so concurrent uploads cannot all copy
        # a 50 MB file to disk while competing for the same remaining slot.
        if self.queue.qsize() + self._preparing >= self.queue.maxsize:
            logger.warning("Compression upload rejected reason=queue_full")
            raise asyncio.QueueFull
        directory = self.root / uuid4().hex
        directory.mkdir()
        self._preparing += 1
        try:
            job = await run_file_task(_prepare_job, directory, filename, upload, settings)
            self.queue.put_nowait(job)
            self.jobs[job.id] = job
        except CompressionError as exc:
            logger.warning("Compression upload rejected id=%s reason=%s", directory.name, exc)
            raise
        except Exception:
            logger.exception("Compression upload failed id=%s", directory.name)
            raise
        finally:
            self._preparing -= 1
            if directory.name not in self.jobs:
                shutil.rmtree(directory, ignore_errors=True)
        logger.info(
            "%s upload accepted id=%s input_bytes=%s target_mb=%s target_kb=%s output_format=%s",
            job.kind, job.id, job.original_size, job.target_mb, job.target_kb, job.output_format,
        )
        return job

    def lookup(self, job_id: str, kind: Literal["pdf", "image"]) -> CompressionJob | None:
        job = self.jobs.get(job_id)
        return job if job is not None and job.kind == kind else None

    def download(self, job_id: str, kind: Literal["pdf", "image"]) -> CompressionJob | None:
        job = self.lookup(job_id, kind)
        if job and job.status == "completed" and job.output_path.is_file():
            return job
        return None
