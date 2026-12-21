"""Run the shared PDF and image compression queue outside the HTTP layer."""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from tempfile import TemporaryDirectory

from toolsku.core.logging import logger
from toolsku.schemas.compression import CompressionJob, CompressionOutcome
from toolsku.services.compression import CompressionError
from toolsku.services.compression.image import compress_image
from toolsku.services.compression.jobs import CompressionJobs, cleanup_job, finish_job
from toolsku.services.compression.pdf import compress_pdf
from toolsku.utils.file import run_file_task


def _compress(job: CompressionJob) -> CompressionOutcome:
    """Convert the form's decimal KB or MB target to bytes once per job."""
    if job.kind == "image":
        target = job.target_kb * 1_000 if job.target_kb is not None else None
        return compress_image(job.source_path, job.output_path, target, job.output_format)
    target = job.target_mb * 1_000_000 if job.target_mb is not None else None
    return compress_pdf(job.source_path, job.output_path, target)


async def process_queue(service: CompressionJobs) -> None:
    """Process one job at a time without blocking status requests."""
    while True:
        job = await service.queue.get()
        try:
            job.status = "processing"
            label = "image" if job.kind == "image" else "PDF"
            job.message = f"Compressing your {label}. This may take a little while."
            logger.info("%s compression started id=%s input_bytes=%s", job.kind, job.id, job.original_size)
            outcome = await run_file_task(_compress, job)
            finish_job(job, outcome)
        except CompressionError as exc:
            job.status = "failed"
            job.message = str(exc)
            logger.warning("File compression failed id=%s reason=%s", job.id, exc)
        except Exception:
            logger.exception("File compression failed for job %s", job.id)
            job.status = "failed"
            job.message = "Something went wrong while compressing this file. Try another one."
        finally:
            try:
                cleanup_job(job)
            except OSError:
                logger.exception("Could not clean temporary compression files id=%s", job.id)
            finally:
                service.queue.task_done()


@asynccontextmanager
async def compression_service() -> AsyncGenerator[CompressionJobs]:
    """Own one worker and its private storage for the application lifetime."""
    with TemporaryDirectory(prefix="toolsku-files-") as directory:
        service = CompressionJobs(Path(directory))
        worker = asyncio.create_task(process_queue(service))
        logger.info("Compression worker started")
        try:
            yield service
        finally:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker
            logger.info("Compression worker stopped")
