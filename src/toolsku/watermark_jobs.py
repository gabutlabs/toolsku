import asyncio
import fcntl
import json
import logging
import os
import shutil
import sys
import tempfile
from contextlib import asynccontextmanager, suppress
from dataclasses import asdict, dataclass
from pathlib import Path

from toolsku.compression import COMMAND_TIMEOUT_SECONDS
from toolsku.watermark import WatermarkSettings

RETENTION_SECONDS = 15 * 60
MESSAGES = {
    "queued": "Waiting in the queue.",
    "processing": "Applying watermark.",
    "completed": "Your file is ready.",
    "failed": "Could not apply the watermark. Check your file and page selection.",
}


@dataclass
class Job:
    id: str
    source: Path
    output: Path
    logo: Path | None
    status: str = "queued"
    downloads: int = 0
    expires: asyncio.TimerHandle | None = None

    def public_data(self) -> dict[str, str]:
        return {"id": self.id, "status": self.status, "message": MESSAGES[self.status]}

    def cleanup(self) -> None:
        if not self.downloads:
            shutil.rmtree(self.output.parent, ignore_errors=True)


async def generate(job: Job, settings: WatermarkSettings) -> bool:
    paths = [job.source, job.output]
    if job.logo:
        paths.append(job.logo)
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "toolsku.watermark_worker", *paths,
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


class WatermarkJobs:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.jobs: dict[str, Job] = {}
        self.queue: asyncio.Queue[tuple[Job, WatermarkSettings]] = asyncio.Queue(maxsize=8)
        self.uploading = 0

    def expire(self, job: Job) -> None:
        self.jobs.pop(job.id, None)
        job.cleanup()

    def lookup(self, job_id: str) -> Job | None:
        job = self.jobs.get(job_id)
        if job and job.expires and asyncio.get_running_loop().time() >= job.expires.when():
            return None
        return job

    async def run(self) -> None:
        while True:
            job, settings = await self.queue.get()
            job.status = "processing"
            try:
                if not await generate(job, settings):
                    raise RuntimeError("Worker failed")
                job.source.unlink()
                if job.logo:
                    job.logo.unlink()
                job.status = "completed"
            except Exception:
                job.cleanup()
                job.status = "failed"
            finally:
                del settings
                self.queue.task_done()
            job.expires = asyncio.get_running_loop().call_later(
                RETENTION_SECONDS, self.expire, job
            )


def _exclude_private_urls(record: logging.LogRecord) -> bool:
    return "/api/watermark-jobs" not in record.getMessage()


@asynccontextmanager
async def watermark_service():
    # Only reclaim directories left by a dead process, never another live server.
    prefix = f"toolsku-watermark-{os.getuid()}-"
    root = Path(tempfile.mkdtemp(prefix=prefix))
    lock = os.open(root, os.O_DIRECTORY)
    fcntl.flock(lock, fcntl.LOCK_EX)
    (root / ".lock").touch()
    for old in root.parent.glob(prefix + "*"):
        if old == root or not (old / ".lock").is_file():
            continue
        with suppress(OSError):
            previous = os.open(old, os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                if os.fstat(previous).st_uid == os.getuid():
                    fcntl.flock(previous, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    shutil.rmtree(old)
            finally:
                os.close(previous)
    access = logging.getLogger("uvicorn.access")
    access.addFilter(_exclude_private_urls)
    service = WatermarkJobs(root)
    worker = asyncio.create_task(service.run())
    try:
        yield service
    finally:
        worker.cancel()
        with suppress(asyncio.CancelledError):
            await worker
        for job in service.jobs.values():
            if job.expires:
                job.expires.cancel()
        access.removeFilter(_exclude_private_urls)
        shutil.rmtree(root, ignore_errors=True)
        os.close(lock)
