import asyncio
import fcntl
import os
import shutil
import tempfile
from collections.abc import Generator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from toolsku.schemas.watermark import WatermarkSettings

MAX_WAITING_JOBS = 8
RETENTION_SECONDS = 15 * 60
MESSAGES = {
    "queued": "Waiting in the queue.",
    "processing": "Applying watermark.",
    "completed": "Your file is ready.",
    "failed": "Could not apply the watermark. Check your file and page selection.",
}


@dataclass
class WatermarkJob:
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


class WatermarkJobs:
    """Own watermark queue admission, result expiry and active transfers."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.jobs: dict[str, WatermarkJob] = {}
        self.queue: asyncio.Queue[tuple[WatermarkJob, WatermarkSettings]] = asyncio.Queue(maxsize=MAX_WAITING_JOBS)
        self._uploading = 0

    @contextmanager
    def reserve(self) -> Generator[Path]:
        """Reserve a slot before reading multipart data and remove rejected uploads."""
        if self.queue.qsize() + self._uploading >= self.queue.maxsize:
            raise asyncio.QueueFull
        directory = Path(tempfile.mkdtemp(dir=self.root))
        self._uploading += 1
        try:
            yield directory
        except BaseException:
            shutil.rmtree(directory, ignore_errors=True)
            raise
        finally:
            self._uploading -= 1

    def enqueue(
        self, source: Path, logo: Path | None, settings: WatermarkSettings
    ) -> WatermarkJob:
        """Publish a validated upload without yielding between enqueue and registration."""
        output = source.with_name("watermarked" + source.suffix)
        job = WatermarkJob(str(uuid4()), source, output, logo)
        self.queue.put_nowait((job, settings))
        self.jobs[job.id] = job
        return job

    def finish(self, job: WatermarkJob, success: bool) -> None:
        """Remove inputs immediately and retain terminal status for the download window."""
        if success:
            try:
                job.source.unlink()
                if job.logo:
                    job.logo.unlink()
            except OSError:
                success = False
        if not success:
            job.cleanup()
        job.status = "completed" if success else "failed"
        job.expires = asyncio.get_running_loop().call_later(RETENTION_SECONDS, self.expire, job)

    def expire(self, job: WatermarkJob) -> None:
        self.jobs.pop(job.id, None)
        job.cleanup()

    def lookup(self, job_id: str) -> WatermarkJob | None:
        job = self.jobs.get(job_id)
        if job and job.expires and asyncio.get_running_loop().time() >= job.expires.when():
            return None
        return job

    def download(self, job_id: str) -> WatermarkJob | None:
        job = self.lookup(job_id)
        if job and job.status == "completed" and job.output.is_file():
            return job
        return None

    @contextmanager
    def active_download(self, job: WatermarkJob) -> Generator[None]:
        """Delay deletion until the last transfer releases an expired result."""
        job.downloads += 1
        try:
            yield
        finally:
            job.downloads -= 1
            if job.id not in self.jobs:
                job.cleanup()


@contextmanager
def watermark_storage() -> Generator[WatermarkJobs]:
    """Keep a directory lock for the lifetime of this manager."""
    # Only reclaim directories left by a dead process, never another live server.
    prefix = f"toolsku-watermark-{os.getuid()}-"
    root = Path(tempfile.mkdtemp(prefix=prefix))
    lock = os.open(root, os.O_DIRECTORY)
    try:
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
        service = WatermarkJobs(root)
        try:
            yield service
        finally:
            for job in service.jobs.values():
                if job.expires:
                    job.expires.cancel()
    finally:
        shutil.rmtree(root, ignore_errors=True)
        os.close(lock)
