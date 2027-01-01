"""Private storage, bounded admission and expiry for conversion jobs."""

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

from toolsku.schemas.convert import ImagePdfSettings, PdfImageSettings

MAX_WAITING_JOBS = 8
RETENTION_SECONDS = 15 * 60


@dataclass
class ConvertJob:
    id: str
    sources: tuple[Path, ...]
    output: Path
    settings: ImagePdfSettings | PdfImageSettings
    status: str = "queued"
    expires: asyncio.TimerHandle | None = None
    downloads: int = 0

    def cleanup(self) -> None:
        if not self.downloads:
            shutil.rmtree(self.output.parent, ignore_errors=True)

    def public_data(self) -> dict[str, str]:
        messages = {
            "queued": "Waiting in the queue.", "processing": "Converting your file.",
            "completed": "Your file is ready.", "failed": "Could not convert your file. Check it and try again.",
        }
        return {"id": self.id, "status": self.status, "message": messages[self.status]}


class ConvertJobs:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.jobs: dict[str, ConvertJob] = {}
        self.queue: asyncio.Queue[ConvertJob] = asyncio.Queue(maxsize=MAX_WAITING_JOBS)
        self.uploading = 0

    @contextmanager
    def reserve(self) -> Generator[Path]:
        if self.queue.qsize() + self.uploading >= self.queue.maxsize:
            raise asyncio.QueueFull
        directory = Path(tempfile.mkdtemp(dir=self.root))
        self.uploading += 1
        try:
            yield directory
        except BaseException:
            shutil.rmtree(directory, ignore_errors=True)
            raise
        finally:
            self.uploading -= 1

    def enqueue(self, sources: tuple[Path, ...], settings: ImagePdfSettings | PdfImageSettings) -> ConvertJob:
        job = ConvertJob(str(uuid4()), sources, sources[0].parent / "result", settings)
        self.queue.put_nowait(job)
        self.jobs[job.id] = job
        return job

    def finish(self, job: ConvertJob, success: bool) -> None:
        if success:
            for source in job.sources:
                with suppress(OSError):
                    source.unlink()
            success = job.output.is_file() and job.output.stat().st_size > 0
        if not success:
            job.cleanup()
        job.status = "completed" if success else "failed"
        job.expires = asyncio.get_running_loop().call_later(RETENTION_SECONDS, self.expire, job)

    def expire(self, job: ConvertJob) -> None:
        self.jobs.pop(job.id, None)
        job.cleanup()

    def lookup(self, job_id: str) -> ConvertJob | None:
        job = self.jobs.get(job_id)
        if job and job.expires and asyncio.get_running_loop().time() >= job.expires.when():
            return None
        return job

    @contextmanager
    def active_download(self, job: ConvertJob) -> Generator[None]:
        job.downloads += 1
        try:
            yield
        finally:
            job.downloads -= 1
            if job.id not in self.jobs:
                job.cleanup()


@contextmanager
def convert_storage() -> Generator[ConvertJobs]:
    prefix = f"toolsku-convert-{os.getuid()}-"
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
        service = ConvertJobs(root)
        try:
            yield service
        finally:
            for job in service.jobs.values():
                if job.expires:
                    job.expires.cancel()
    finally:
        shutil.rmtree(root, ignore_errors=True)
        os.close(lock)
