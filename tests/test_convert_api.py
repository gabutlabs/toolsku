import tempfile
from io import BytesIO
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from uuid import UUID
from zipfile import ZipFile

from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfReader, PdfWriter

from toolsku.web import app

API = "/api/convert-jobs"


class ConversionApiTests(TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch("toolsku.core.logging.LOGS_DIR", Path(root)))
        self.enterContext(patch("tempfile.gettempdir", return_value=root))
        self.client = self.enterContext(TestClient(app))
        self.service = app.state.conversions
        data = BytesIO()
        Image.new("RGB", (64, 32), "red").save(data, "PNG")
        self.image = ("files", ("../../<script>.png", data.getvalue()))
        writer = PdfWriter()
        for _ in range(3):
            writer.add_blank_page(72, 72)
        data = BytesIO()
        writer.write(data)
        self.pdf = ("files", ("sample.pdf", data.getvalue()))

    def submit(self, files, **options):
        response = self.client.post(API, files=files, data=options, headers={"Origin": "http://testserver"})
        self.assertEqual(response.status_code, 202, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        job = response.json()
        self.assertEqual(job["status"], "queued")
        self.assertEqual(UUID(job["id"]).version, 4)
        return API + "/" + job["id"]

    def test_real_jobs_and_expiry(self):
        images = self.submit([self.image] * 2, rotations="[90,0]")
        direct = self.submit([self.pdf], pages="3")
        archive = self.submit([self.pdf], pages="3,1,3", format="png")
        failed = self.submit([self.pdf], pages="4")
        self.client.portal.call(self.service.queue.join)
        self.assertEqual(len(self.service.jobs), 4)
        for url in (images, direct, archive, failed):
            result = self.client.get(url)
            self.assertEqual(result.headers["cache-control"], "no-store")
            self.assertEqual(result.json()["status"], "failed" if url == failed else "completed")
        pages = PdfReader(BytesIO(self.client.get(images + "/download").content)).pages
        self.assertEqual([page.mediabox.width for page in pages], [24, 48])
        result = self.client.get(direct + "/download")
        self.assertEqual(result.headers["content-disposition"], 'attachment; filename="page-0003.jpg"')
        self.assertEqual(result.headers["cache-control"], "no-store")
        self.assertEqual(Image.open(BytesIO(result.content)).size, (150, 150))
        with ZipFile(BytesIO(self.client.get(archive + "/download").content)) as output:
            self.assertEqual(output.namelist(), ["page-0001.png", "page-0003.png"])
        job = self.service.jobs[direct.split("/")[-1]]
        self.client.portal.call(self.service.expire, job)
        self.assertEqual(self.client.get(direct).status_code, 404)
        for url in (direct, failed, API + "/missing"):
            self.assertEqual(self.client.get(url + "/download").status_code, 404)
        self.assertEqual(self.client.get(images + "/download").status_code, 200)

    def test_rejection_releases_storage(self):
        for files, code in [
            ([self.image, self.pdf], 422), ([self.pdf] * 2, 422), ([self.image] * 31, 422),
            ([self.image, ("pages", (None, "1"))], 422),
            ([self.pdf, ("pages", (None, "1")), ("pages", (None, "2"))], 422),
            ([("files", ("fake.pdf", b"wrong"))], 415),
            ([("files", ("fake.svg", b"wrong"))], 415),
            ([("files", ("empty.png", b""))], 422),
        ]:
            response = self.client.post(API, files=files)
            self.assertEqual(response.status_code, code, response.text)
            self.assertEqual(response.headers["cache-control"], "no-store")
        for key, value, status in [
            ("origin", "null", 403), ("content-length", "x", 400),
            ("content-length", "51000001", 413), ("content-length", "1", 400),
        ]:
            response = self.client.post(API, files=[self.image], headers={key: value})
            self.assertEqual(response.status_code, status)
        self.assertFalse(self.service.jobs)
        self.assertEqual(self.service.uploading, 0)
        self.assertEqual(list(self.service.root.iterdir()), [self.service.root / ".lock"])

    def test_reserve_before_parse_and_stream_limits(self):
        with patch.object(self.service, "uploading", self.service.queue.maxsize):
            self.assertEqual(self.client.post(API).status_code, 503)
        headers = {"content-type": "multipart/form-data; boundary=x"}
        body = b'--x\r\nContent-Disposition: form-data; name="files"; filename="a.pdf"\r\n\r\n%PDF-'
        for limit, expected in [(100, 400), (4, 413)]:
            with patch("toolsku.handlers.convert.MAX_UPLOAD_BYTES", limit):
                result = self.client.post(API, content=iter([body, b"abc"]), headers=headers)
                self.assertEqual(result.status_code, expected)
        with patch("toolsku.schemas.convert.MAX_REQUEST_BYTES", len(body)):
            result = self.client.post(API, content=iter([body, b"abc"]), headers=headers)
            self.assertEqual(result.status_code, 413)
        self.assertEqual(self.service.uploading, 0)
        self.assertFalse(self.service.jobs)

    def test_disconnected_upload_releases_reservation(self):
        from starlette.requests import ClientDisconnect, Request
        from toolsku.handlers.convert import submit

        events = iter([
            {"type": "http.request", "more_body": True, "body": (
                b'--x\r\nContent-Disposition: form-data; name="files"; filename="a.pdf"\r\n\r\n'
                + b"%PDF-" + b"a" * 1_100_000
            )},
            {"type": "http.disconnect"},
        ])

        async def receive():
            return next(events)

        request = Request({"type": "http", "app": app, "headers": [
            (b"content-type", b"multipart/form-data; boundary=x"),
        ]}, receive)
        with self.assertRaises(ClientDisconnect):
            self.client.portal.call(submit, request)
        self.assertFalse(self.service.jobs)
        self.assertEqual(self.service.uploading, 0)
        self.assertEqual(list(self.service.root.iterdir()), [self.service.root / ".lock"])
