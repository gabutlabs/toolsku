"""Run each queued watermark conversion in a disposable subprocess."""

import asyncio
import json
import os
import resource
import sys
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from dataclasses import asdict
from pathlib import Path
from threading import Thread
from time import sleep

from toolsku.core.constants import COMMAND_TIMEOUT_SECONDS
from toolsku.schemas.watermark import WatermarkSettings
from toolsku.services.watermark.jobs import WatermarkJob, WatermarkJobs, watermark_storage

MEMORY_BYTES = 1024**3
OUTPUT_BYTES = 200_000_000


async def generate(job: WatermarkJob, settings: WatermarkSettings) -> bool:
    """Pass settings through stdin and reap the child even on timeout or cancellation."""
    paths = [job.source, job.output]
    if job.logo:
        paths.append(job.logo)
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "toolsku.workers.watermark", *paths,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        payload = json.dumps(asdict(settings)).encode()
        await asyncio.wait_for(process.communicate(payload), COMMAND_TIMEOUT_SECONDS)
        return process.returncode == 0 and job.output.stat().st_size > 0
    finally:
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()


async def process_queue(service: WatermarkJobs) -> None:
    """Process jobs serially and keep worker failures out of public error messages."""
    while True:
        job, settings = await service.queue.get()
        try:
            job.status = "processing"
            try:
                success = await generate(job, settings)
            except Exception:
                success = False
            service.finish(job, success)
        finally:
            # Drop private text while the worker is idle.
            del settings
            service.queue.task_done()


@asynccontextmanager
async def watermark_service() -> AsyncGenerator[WatermarkJobs]:
    """Stop the child process before releasing the manager's storage."""
    with watermark_storage() as service:
        worker = asyncio.create_task(process_queue(service))
        try:
            yield service
        finally:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker


def _watch_memory() -> None:
    # macOS does not enforce RLIMIT_AS. Its peak RSS is reported in bytes.
    while resource.getrusage(resource.RUSAGE_SELF).ru_maxrss <= MEMORY_BYTES:
        sleep(0.1)
    os._exit(1)


def main() -> None:
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CPU, (COMMAND_TIMEOUT_SECONDS, COMMAND_TIMEOUT_SECONDS))
    resource.setrlimit(resource.RLIMIT_FSIZE, (OUTPUT_BYTES, OUTPUT_BYTES))
    if sys.platform == "darwin":
        Thread(target=_watch_memory, daemon=True).start()
    else:
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_BYTES, MEMORY_BYTES))

    source, output, *logos = map(Path, sys.argv[1:])
    settings = WatermarkSettings(**json.load(sys.stdin))
    if source.suffix == ".pdf":
        from toolsku.services.watermark.pdf import watermark_pdf as render
    else:
        from toolsku.services.watermark.image import watermark_image as render

    render(source, output, settings, logos[0] if logos else None)


if __name__ == "__main__":
    main()
