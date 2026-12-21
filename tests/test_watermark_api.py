import asyncio
import logging
import os
import signal
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from threading import Event
from unittest import TestCase
from unittest.mock import patch
from uuid import UUID

from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfReader, PdfWriter
from starlette.responses import FileResponse

from toolsku.services.watermark import jobs as watermark_jobs
from toolsku.workers import watermark as watermark_worker
from toolsku.web import app

API = "/api/watermark-jobs"


def png() -> bytes:
    stream = BytesIO()
    Image.new("RGB", (64, 64), "white").save(stream, "PNG")
    return stream.getvalue()


def pdf(encrypted=False) -> bytes:
    stream = BytesIO()
    writer = PdfWriter()
    for _ in range(5):
        writer.add_blank_page(200, 100)
    if encrypted:
        writer.encrypt("fixture")
    writer.write(stream)
    return stream.getvalue()


class WatermarkApiTests(TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch("toolsku.core.logging.LOGS_DIR", Path(root)))
        self.enterContext(patch("tempfile.gettempdir", return_value=root))
        self.abandoned = Path(root) / f"toolsku-watermark-{os.getuid()}-abandoned"
        self.abandoned.mkdir()
        (self.abandoned / ".lock").touch()
        (self.abandoned / "source.pdf").write_bytes(b"fixture")
        self.client = self.enterContext(TestClient(app))
        self.service = app.state.watermarks

    def post(self, source=None, **fields):
        return self.client.post(API, files={"file": source or ("sample.png", png())},
                                data={"kind": "text", "text": "COPY"} | fields)

    def wait(self, response, expected="completed"):
        self.assertEqual(response.status_code, 202, response.text)
        data = response.json()
        self.assertEqual(data["status"], "queued")
        self.assertEqual(UUID(data["id"]).version, 4)
        url = API + "/" + data["id"]
        for _ in range(500):
            status = self.client.get(url)
            self.assertEqual(status.headers["cache-control"], "no-store")
            if status.json()["status"] in ("completed", "failed"):
                self.assertEqual(status.json()["status"], expected, status.text)
                return url
            time.sleep(0.02)
        self.fail("Worker did not finish")

    def test_editor_loads_without_uploading(self):
        self.assertIn('href="/watermark"', self.client.get("/").text)
        page = self.client.get("/watermark")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.headers["cache-control"], "no-store")
        self.assertIn('method="post" action="/api/watermark-jobs"', page.text)
        self.assertEqual(page.text.count('name="position"'), 9)
        for path in ("js/watermark.js", "js/watermark-preview.js", "css/watermark.css",
                     "fonts/aileron.ttf", "pdfjs/pdf.min.mjs", "pdfjs/pdf.worker.min.mjs"):
            self.assertEqual(self.client.get("/assets/" + path).status_code, 200)
        self.assertFalse(self.service.jobs)

    def test_pdf_and_logo(self):
        url = self.wait(self.post(("sample.PDF", pdf()), pages="1,3-5", position="top-right"))
        result = self.client.get(url + "/download")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.headers["content-type"], "application/pdf")
        self.assertEqual(result.headers["x-content-type-options"], "nosniff")
        self.assertEqual(result.headers["cache-control"], "no-store")
        self.assertIn("watermarked.pdf", result.headers["content-disposition"])
        pages = PdfReader(BytesIO(result.content)).pages
        self.assertEqual([p.get_contents() is not None for p in pages], [True, False, True, True, True])
        url = self.wait(self.client.post(API, files={
            "file": ("photo.png", png()), "logo": ("logo.png", png())},
            data={"kind": "logo", "rotation": "-30", "repeat": "true"}))
        self.assertEqual(self.client.get(url + "/download").headers["content-type"], "image/png")
        for job in self.service.jobs.values():
            self.assertEqual(list(job.output.parent.iterdir()), [job.output])

    def test_rejected_uploads(self):
        for source, code in [(("sample.png", b""), 422), (("bad.gif", b"GIF"), 415),
                             (("fake.png", pdf()), 415), (("x.png", bytes(20_000_001)), 413)]:
            self.assertEqual(self.post(source).status_code, code)
        for fields in ({"color": "red"}, {"opacity": "101"}, {"text": " "},
                       {"pages": "1"}, {"extra": "x"}, {"repeat": "true", "position": "center"}):
            self.assertEqual(self.post(**fields).status_code, 422)
        duplicate = [("file", ("x.png", png()))] * 2
        self.assertEqual(self.client.post(API, files=duplicate).status_code, 422)
        self.assertEqual(self.client.post(API, content=b"bad").status_code, 400)
        self.assertEqual(self.client.post(API, content=b"--x\r\n", headers={
            "Content-Type": "multipart/form-data; boundary=x"}).status_code, 400)
        oversized = self.client.post(API, files={"file": ("x.png", png()),
            "logo": ("x.png", bytes(5_000_001))}, data={"kind": "logo"})
        self.assertEqual(oversized.status_code, 413)
        self.assertFalse(self.service.jobs)
        self.assertEqual(list(self.service.root.iterdir()), [self.service.root / ".lock"])

    def test_validation_error_contract(self):
        source = ("sample.pdf", pdf())
        unexpected = "Unexpected field for these settings."
        cases = [
            ({"kind": "logo", "size": "0"}, "Choose either text or a logo."),
            ({"text": "  ", "color": "bad"}, "Enter one line of 1 to 120 characters."),
            ({"text": "COPY\n"}, "Enter one line of 1 to 120 characters."),
            ({"color": "red", "repeat": "1"}, "Choose a color in #RRGGBB format."),
            ({"repeat": "True", "position": "bad"}, "Repeat must be true or false."),
            ({"position": "left", "size": "4"}, "Choose a valid position."),
            ({"size": "4", "opacity": "101"}, "Size must be between 5 and 100."),
            ({"opacity": "1.0", "rotation": "181"}, "Opacity must be between 0 and 100."),
            ({"rotation": "+90", "pages": "0"}, "Rotation must be between -180 and 180."),
            ({"pages": "01", "other": "x"}, "Use page numbers or ranges such as 1,3-5."),
            ({"pages": "3-1"}, "Page ranges must be ascending."),
            ({"repeat": "true", "position": "bad"}, unexpected),
            ({"repeat": "true", "position": "bad", "size": "0"}, "Size must be between 5 and 100."),
            ({"other": "x"}, unexpected),
        ]
        for fields, detail in cases:
            with self.subTest(fields=fields):
                response = self.post(source, **fields)
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json(), {"detail": detail})
                self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertFalse(self.service.jobs)

    def test_multipart_error_contract(self):
        image = ("file", ("sample.png", png()))
        logo = ("logo", ("logo.png", png()))
        cases = [
            ([image, image], {}, 422, "Duplicate field."),
            ([image, ("kind", (None, "text")), ("kind", (None, "logo"))], {}, 422, "Duplicate field."),
            ([logo], {"kind": "logo"}, 422, "Choose a source file."),
            ([image], {"kind": "text"}, 422, "Enter one line of 1 to 120 characters."),
            ([image, logo], {"kind": "text", "text": "COPY"}, 422, "Choose either text or a logo."),
            ([image, logo], {"kind": "logo", "color": "bad"}, 422, "Unexpected field for these settings."),
            ([image, logo], {"kind": "logo", "pages": "0"}, 422, "Unexpected field for these settings."),
            ([("file", ("x.gif", b"GIF"))], {}, 415, "Choose a supported image format."),
            ([("file", ("x.png", b"wrong"))], {"kind": "text", "text": "COPY"}, 415,
             "File contents do not match the extension."),
            ([image, ("logo", ("x.png", bytes(5_000_001)))], {}, 413, "The logo exceeds 5 MB."),
        ]
        for files, data, code, detail in cases:
            with self.subTest(data=data, detail=detail):
                response = self.client.post(API, files=files, data=data)
                self.assertEqual(response.status_code, code)
                self.assertEqual(response.json(), {"detail": detail})
        self.assertFalse(self.service.jobs)

    def test_fields_and_page_ranges(self):
        source = ("pages.pdf", pdf())
        for fields in ({"text": "x" * 121}, {"text": "two\nlines"}, {"kind": "logo"},
                       {"rotation": "181"}, {"size": "4"}, {"position": "outside"},
                       {"pages": "0"}, {"pages": "3-1"}):
            with self.subTest(fields=fields):
                self.assertEqual(self.post(source, **fields).status_code, 422)
        for selection in ("all", "1-4,3-5"):
            url = self.wait(self.post(source, pages=selection, text="x" * 120))
            data = self.client.get(url + "/download").content
            for page in PdfReader(BytesIO(data)).pages:
                resources = page["/Resources"]
                if not isinstance(resources, dict):
                    self.fail("Expected a PDF resource dictionary")
                self.assertEqual(len(resources["/XObject"]), 1)

    def test_streaming_limit_and_exact_sizes(self):
        response = self.client.post(API, files={"file": ("x.png", bytes(26_000_001))})
        self.assertEqual(response.status_code, 413)
        with patch("toolsku.schemas.watermark.MAX_REQUEST_BYTES", 256):
            response = self.client.post(API, headers={"Content-Type": "multipart/form-data; boundary=x"},
                                        content=iter([b"--x\r\n", bytes(256)]))
            self.assertEqual(response.status_code, 413)
        response = self.client.post(API, files={"file": ("x.png", png().ljust(20_000_000, b" ")),
            "logo": ("x.png", png().ljust(5_000_000, b" "))}, data={"kind": "logo"})
        self.wait(response)

    def test_invalid_content_and_recovery(self):
        for source, fields in [(("x.pdf", pdf()), {"pages": "6"}),
                               (("x.pdf", pdf(True)), {}),
                               (("x.png", png()[:16]), {})]:
            url = self.wait(self.post(source, **fields), "failed")
            self.assertEqual(self.client.get(url + "/download").status_code, 404)
            self.assertFalse(self.service.jobs[url.split("/")[-1]].source.parent.exists())

        launch = asyncio.create_subprocess_exec
        children = []

        async def capture(*args, **kwargs):
            child = await launch(*args, **kwargs)
            children.append((args, child))
            return child

        with (
            patch.object(watermark_worker, "COMMAND_TIMEOUT_SECONDS", 0.001),
            patch("asyncio.create_subprocess_exec", capture),
        ):
            url = self.wait(self.post(), "failed")
        (args, child), = children
        self.assertEqual(args[1:3], ("-m", "toolsku.workers.watermark"))
        self.assertNotIn("COPY", args)
        self.assertEqual(child.returncode, -signal.SIGKILL)
        self.assertFalse(self.service.jobs[url.split("/")[-1]].output.parent.exists())
        self.wait(self.post())

    def test_concurrent_admission(self):
        event = asyncio.Event()

        async def hold(job, settings):
            await event.wait()
            return False

        with patch.object(watermark_worker, "generate", hold):
            response = self.post()
            url = API + "/" + response.json()["id"]
            self.assertEqual(self.client.get(url).json()["status"], "processing")
            self.assertEqual(self.client.get(url + "/download").status_code, 404)
            with ThreadPoolExecutor(max_workers=10) as pool:
                results = list(pool.map(lambda _: self.post(), range(10)))
            self.assertEqual(sum(r.status_code == 503 for r in results), 2)
            self.assertEqual(len({r.json()["id"] for r in results if r.status_code == 202}), 8)
            self.client.portal.call(event.set)
            self.client.portal.call(self.service.queue.join)

    def test_expiry_and_download(self):
        self.assertFalse(self.abandoned.exists())
        url = self.wait(self.post())
        job = self.service.jobs[url.split("/")[-1]]
        started = Event()
        resume = asyncio.Event()
        original = FileResponse.__call__

        async def pause(response, scope, receive, send):
            started.set()
            await asyncio.wait_for(resume.wait(), 5)
            await original(response, scope, receive, send)

        with patch.object(FileResponse, "__call__", pause), ThreadPoolExecutor(1) as pool:
            transfer = pool.submit(self.client.get, url + "/download")
            self.assertTrue(started.wait(2))
            try:
                self.client.portal.call(self.service.expire, job)
                self.assertEqual(self.client.get(url).status_code, 404)
                self.assertEqual(self.client.get(url + "/download").status_code, 404)
                self.assertTrue(job.output.exists())
            finally:
                self.client.portal.call(resume.set)
            self.assertEqual(transfer.result().status_code, 200)
        self.assertFalse(job.output.exists())

    def test_automatic_expiry(self):
        for source, expected in [(None, "completed"), (("x.png", png()[:16]), "failed")]:
            with patch.object(watermark_jobs, "RETENTION_SECONDS", 0.25):
                url = self.wait(self.post(source), expected)
            job = self.service.jobs[url.split("/")[-1]]
            time.sleep(0.35)
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertNotIn(job.id, self.service.jobs)
            self.assertFalse(job.output.parent.exists())

    def test_animation_and_oversize(self):
        first = Image.new("RGB", (16, 16), "red")
        other = Image.new("RGB", (16, 16), "blue")
        stream = BytesIO()
        first.save(stream, "PNG", save_all=True, append_images=[other])
        self.wait(self.post(("animated.png", stream.getvalue())), "failed")
        stream = BytesIO()
        Image.new("1", (8001, 5000)).save(stream, "PNG")
        self.wait(self.post(("large.png", stream.getvalue())), "failed")

    def test_private_urls_and_origin(self):
        denied = self.client.post(API, headers={"Origin": "https://other.example"})
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.headers["cache-control"], "no-store")
        self.assertEqual(self.client.get(API + "/unknown").status_code, 404)
        self.assertFalse(self.service.jobs)
        payload = "<img src=x onerror=alert(1)>"
        url = self.wait(self.post(("../../private.png", png()), text=payload))
        self.assertNotIn(payload, self.client.get(url).text)
        response = self.client.get(url + "/download")
        self.assertNotIn("private", response.headers["content-disposition"])
        self.assertEqual(Image.open(BytesIO(response.content)).format, "PNG")
        access = logging.getLogger("uvicorn.access")
        with self.assertLogs(access) as logs:
            access.info("GET %s", url)
            access.info("GET /")
        self.assertEqual(len(logs.output), 1)
        self.assertNotIn(url, logs.output[0])
