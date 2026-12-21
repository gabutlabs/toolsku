import logging
import tempfile
from datetime import date
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from toolsku.core.logging import application_logging, logger
from toolsku.utils.image import FORMAT_BY_SUFFIX, image_format_from_header
from toolsku.web import app
from toolsku.workers import compression, watermark


class ImageFormatTests(TestCase):
    def test_supported_headers_and_extensions(self):
        cases = [
            (b"\xff\xd8\xff", "jpeg", [".jpg", ".jpeg"]),
            (b"\x89PNG\r\n\x1a\n", "png", [".png"]),
            (b"RIFF\x14\x00\x00\x00WEBP", "webp", [".webp"]),
        ]
        for header, expected, suffixes in cases:
            with self.subTest(expected=expected):
                self.assertEqual(image_format_from_header(header), expected)
                self.assertIsNone(image_format_from_header(header[:-1]))
                for suffix in suffixes:
                    self.assertEqual(FORMAT_BY_SUFFIX[suffix], expected)

    def test_rejects_unrelated_headers(self):
        for header in (b"", b"%PDF-", b"GIF89a", b"RIFF1234WAVE", b"xxxx1234WEBP"):
            self.assertIsNone(image_format_from_header(header))


class LoggingTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("toolsku.core.logging.LOGS_DIR", self.root))

    def test_daily_rotation_and_retention_boundary(self):
        oldest = self.root / "toolsku-2026-01-01.log"
        unrelated = self.root / "toolsku-not-a-date.log"
        oldest.touch()
        unrelated.touch()
        with patch("toolsku.core.logging.date", wraps=date) as clock:
            clock.today.return_value = date(2026, 1, 8)
            with application_logging():
                logger.info("Before midnight")
                self.assertTrue(oldest.exists())
                clock.today.return_value = date(2026, 1, 9)
                logger.info("After midnight")
        self.assertFalse(oldest.exists())
        self.assertTrue(unrelated.exists())
        self.assertIn("Before midnight", (self.root / "toolsku-2026-01-08.log").read_text())
        self.assertIn("After midnight", (self.root / "toolsku-2026-01-09.log").read_text())

    def test_lifespan_releases_logging_hooks_and_storage(self):
        access = logging.getLogger("uvicorn.access")
        handlers = logger.handlers.copy()
        filters = access.filters.copy()
        with patch("tempfile.gettempdir", return_value=str(self.root)):
            for _ in range(2):
                with (
                    patch.object(compression, "process_queue", wraps=compression.process_queue) as compress,
                    patch.object(watermark, "process_queue", wraps=watermark.process_queue) as mark,
                    TestClient(app),
                ):
                    compress.assert_awaited_once_with(app.state.compression)
                    mark.assert_awaited_once_with(app.state.watermarks)
                    self.assertEqual(len(logger.handlers), len(handlers) + 1)
                    self.assertEqual(len(access.filters), len(filters) + 1)
                    compression_root = app.state.compression.root
                    watermark_root = app.state.watermarks.root
                    self.assertTrue(compression_root.is_dir())
                    self.assertTrue(watermark_root.is_dir())
                self.assertEqual(logger.handlers, handlers)
                self.assertEqual(access.filters, filters)
                self.assertFalse(compression_root.exists())
                self.assertFalse(watermark_root.exists())
