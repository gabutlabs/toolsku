"""Run one image-to-PDF conversion in a resource-limited child process."""

import asyncio
import json
import os
import resource
import signal
import sys
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from dataclasses import asdict
from pathlib import Path
from threading import Thread
from time import sleep

from toolsku.core.constants import COMMAND_TIMEOUT_SECONDS
from toolsku.schemas.convert import ImagePdfSettings, PdfImageSettings
from toolsku.services.convert.jobs import ConvertJob, ConvertJobs, convert_storage

MEMORY_BYTES = 1024**3
OUTPUT_BYTES = 200_000_000


async def generate(job: ConvertJob) -> bool:
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "toolsku.workers.convert", str(job.output.parent),
        *(str(path) for path in job.sources),
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
        start_new_session=True,
    )
    group_killed = False
    try:
        settings = asdict(job.settings) | {"kind": "pdf" if isinstance(job.settings, PdfImageSettings) else "images"}
        try:
            await asyncio.wait_for(process.communicate(json.dumps(settings).encode()), COMMAND_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            _kill_group(process.pid)
            group_killed = True
            return False
        except asyncio.CancelledError:
            _kill_group(process.pid)
            group_killed = True
            raise
        if isinstance(job.settings, PdfImageSettings):
            if not job.settings.pages:
                expected = {"pages.zip", f"page-0001.{job.settings.format}"}
            elif len(job.settings.pages) == 1:
                expected = {f"page-{job.settings.pages[0]:04d}.{job.settings.format}"}
            else:
                expected = {"pages.zip"}
        else:
            expected = {"converted.pdf"}
        inputs = {path.resolve() for path in job.sources}
        outputs = [path for path in job.output.parent.iterdir()
                   if path.name in expected and path.resolve() not in inputs
                   and not path.is_symlink() and path.is_file()]
        if process.returncode or len(outputs) != 1 or not outputs[0].is_file() or not outputs[0].stat().st_size:
            _kill_group(process.pid)
            group_killed = True
            return False
        job.output = outputs[0]
        return True
    finally:
        if process.returncode is None and not group_killed:
            _kill_group(process.pid)
        await process.wait()


def _kill_group(process_id: int) -> None:
    try:
        os.killpg(process_id, signal.SIGKILL)
    except ProcessLookupError:
        pass


async def process_queue(service: ConvertJobs) -> None:
    while True:
        job = await service.queue.get()
        try:
            job.status = "processing"
            try:
                success = await generate(job)
            except asyncio.CancelledError:
                service.finish(job, False)
                raise
            except Exception:
                success = False
            service.finish(job, success)
        finally:
            service.queue.task_done()


@asynccontextmanager
async def convert_service() -> AsyncGenerator[ConvertJobs]:
    with convert_storage() as service:
        worker = asyncio.create_task(process_queue(service))
        try:
            yield service
        finally:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker


def _watch_memory() -> None:
    # macOS does not enforce RLIMIT_AS; ru_maxrss is already reported in bytes.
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
    output_directory, *sources = map(Path, sys.argv[1:])
    settings = json.load(sys.stdin)
    if settings.pop("kind") == "pdf":
        from toolsku.schemas.convert import PdfImageSettings
        from toolsku.services.convert.pdf_to_images import pdf_to_images

        pdf_to_images(sources[0], output_directory, PdfImageSettings(**settings))
    else:
        from toolsku.schemas.convert import ImagePdfSettings
        from toolsku.services.convert.images_to_pdf import images_to_pdf

        images_to_pdf(tuple(sources), output_directory / "converted.pdf", ImagePdfSettings(**settings))


if __name__ == "__main__":
    main()
