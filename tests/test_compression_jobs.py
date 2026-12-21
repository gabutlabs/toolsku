import asyncio
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from toolsku.schemas.compression import CompressionOutcome, PDFCompressionRequest
from toolsku.services.compression.jobs import CompressionJobs
from toolsku.workers.compression import compression_service


class CompressionJobTests(IsolatedAsyncioTestCase):
    async def test_cancelled_upload_releases_the_last_slot_and_removes_partial_files(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        service = CompressionJobs(root)
        settings = PDFCompressionRequest()
        for _ in range(7):
            await service.submit("queued.pdf", BytesIO(b"%PDF-"), settings)

        reading = Event()
        release = Event()

        class SlowUpload(BytesIO):
            def read(self, size: int | None = -1) -> bytes:
                reading.set()
                if not release.wait(5):
                    raise TimeoutError("Test upload stalled")
                return super().read(size)

        upload = asyncio.create_task(service.submit("slow.pdf", SlowUpload(b"%PDF-"), settings))
        try:
            self.assertTrue(await asyncio.to_thread(reading.wait, 2))
            with self.assertRaises(asyncio.QueueFull):
                await service.submit("excess.pdf", BytesIO(b"%PDF-"), settings)
            upload.cancel()
            await asyncio.sleep(0)
            self.assertFalse(upload.done())
        finally:
            release.set()
            with self.assertRaises(asyncio.CancelledError):
                await upload
        self.assertEqual({path.name for path in root.iterdir()}, set(service.jobs))
        await service.submit("next.pdf", BytesIO(b"%PDF-"), settings)
        self.assertEqual(service.queue.qsize(), 8)

    async def test_shutdown_waits_for_encoder_before_removing_storage(self):
        started = Event()
        release = Event()
        files_available = Event()
        shutting_down = asyncio.Event()

        def encode(source, output, target):
            started.set()
            if not release.wait(5):
                raise TimeoutError("Test encoder stalled")
            if source.is_file():
                files_available.set()
            output.write_bytes(b"result")
            return CompressionOutcome(6, None, "Ready")

        async def run_service():
            async with compression_service() as service:
                job = await service.submit("report.pdf", BytesIO(b"%PDF-"), PDFCompressionRequest())
                self.assertTrue(await asyncio.to_thread(started.wait, 2))
                self.assertEqual(job.status, "processing")
                # Leave the context while the encoder still holds its input.
                shutting_down.set()
            return service

        with patch("toolsku.workers.compression.compress_pdf", encode):
            task = asyncio.create_task(run_service())
            try:
                await asyncio.wait_for(shutting_down.wait(), 3)
                await asyncio.sleep(0)
                self.assertFalse(task.done())
            finally:
                release.set()
            service = await asyncio.wait_for(task, 5)
        self.assertTrue(files_available.is_set())
        self.assertFalse(service.root.exists())
        await asyncio.wait_for(service.queue.join(), 1)
        self.assertEqual(await asyncio.to_thread(str, "ready"), "ready")
