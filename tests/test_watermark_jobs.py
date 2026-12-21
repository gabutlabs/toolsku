import asyncio
import tempfile
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from toolsku.schemas.watermark import UploadInfo, validate_watermark
from toolsku.services.watermark.jobs import watermark_storage
from toolsku.workers.watermark import watermark_service


class WatermarkJobTests(IsolatedAsyncioTestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch("tempfile.gettempdir", return_value=root))

    def test_live_storage_survives_another_startup(self):
        with watermark_storage() as first:
            source = first.root / "source.png"
            source.touch()
            with watermark_storage() as second:
                self.assertTrue(source.exists())
            self.assertFalse(second.root.exists())
            self.assertTrue(source.exists())
        self.assertFalse(first.root.exists())

    def test_cancelled_upload_releases_slot_and_files(self):
        with watermark_storage() as service:
            service.queue = asyncio.Queue(maxsize=1)
            with self.assertRaises(asyncio.CancelledError), service.reserve() as directory:
                (directory / "source.png").touch()
                raise asyncio.CancelledError
            self.assertFalse(directory.exists())
            with service.reserve() as retry:
                self.assertTrue(retry.exists())

    async def test_shutdown_reaps_running_child(self):
        settings = validate_watermark([
            ("file", UploadInfo("x.png", 1)), ("kind", "text"), ("text", "COPY")
        ])
        launch = asyncio.create_subprocess_exec
        started = asyncio.get_running_loop().create_future()

        async def capture(*args, **kwargs):
            child = await launch(*args, **kwargs)
            started.set_result(child)
            return child

        with patch("asyncio.create_subprocess_exec", capture):
            async with watermark_service() as service:
                with service.reserve() as directory:
                    source = directory / "source.png"
                    source.touch()
                    service.enqueue(source, None, settings)
                child = await asyncio.wait_for(started, 5)
                self.assertIsNone(child.returncode)
            self.assertIsNotNone(child.returncode)
            self.assertFalse(service.root.exists())
            await asyncio.wait_for(service.queue.join(), 1)
