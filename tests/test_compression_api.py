import asyncio
import random
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from threading import Event
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import UUID

from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfReader, PdfWriter

from toolsku.schemas.compression import CompressionOutcome
from toolsku.services.compression import CompressionError
from toolsku.web import app

PDF = "/api/jobs"
IMAGE = "/api/image-jobs"
WATERMARK = "/api/watermark-jobs"


def image_bytes(fmt="PNG"):
    output = BytesIO()
    Image.new("RGB", (32, 16), "blue").save(output, fmt)
    return output.getvalue()


def pdf_bytes():
    output = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(200, 100)
    writer.write(output)
    return output.getvalue()


def successful_encoder(source, output, target, fmt="pdf"):
    output.write_bytes(b"result")
    return CompressionOutcome(6, True if target else None, "Ready", fmt)


class CompressionApiTests(TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch("toolsku.core.logging.LOGS_DIR", Path(root)))
        self.enterContext(patch("tempfile.gettempdir", return_value=root))
        self.client = self.enterContext(TestClient(app))
        self.samples = {PDF: ("report.pdf", pdf_bytes()), IMAGE: ("photo.png", image_bytes())}

    def post(self, base, upload=None, **fields):
        return self.client.post(base, files={"file": upload or self.samples[base]}, data=fields)

    def drain(self):
        self.client.portal.call(asyncio.wait_for, app.state.compression.queue.join(), 15)

    def test_targets_and_public_responses(self):
        encode = self.enterContext(patch("toolsku.workers.compression.compress_pdf", side_effect=successful_encoder))
        for fields, target in [({}, None), ({"size_option": "recommended"}, None),
                               ({"size_option": "1"}, 1), ({"size_option": "2"}, 2),
                               ({"size_option": "custom", "custom_size_mb": "7"}, 7)]:
            with self.subTest(fields=fields):
                response = self.post(PDF, **fields)
                self.assertEqual(response.status_code, 202)
                job = response.json()
                job_id = job["id"]
                self.assertEqual(UUID(job_id, version=4).hex, job_id)
                self.assertEqual(job, {
                    "id": job_id, "filename": "report.pdf", "kind": "pdf", "status": "queued",
                    "original_size": len(self.samples[PDF][1]), "output_size": None,
                    "target_mb": target, "target_kb": None, "target_met": None,
                    "output_format": "pdf", "message": "Waiting in the queue.", "download_url": None,
                })
                self.drain()
                self.assertEqual(encode.call_args.args[2], target * 1_000_000 if target else None)
                url = f"{PDF}/{job_id}"
                self.assertEqual(self.client.get(url).json(), {
                    **job, "status": "completed", "message": "Ready", "output_size": 6,
                    "target_met": True if target else None, "download_url": url + "/download",
                })

    def test_pdf_kb_targets_and_public_responses(self):
        with patch("toolsku.workers.compression.compress_pdf", side_effect=successful_encoder) as encode:
            for value, expected in [("1", 1), ("300", 300), ("50000", 50000), ("0010", 10)]:
                with self.subTest(value=value):
                    response = self.post(PDF, size_option="custom", custom_size_kb=value)
                    self.assertEqual(response.status_code, 202)
                    queued = response.json()
                    self.assertEqual(queued["target_kb"], expected)
                    self.assertIsNone(queued["target_mb"])
                    self.drain()
                    self.assertEqual(encode.call_args.args[2], expected * 1_000)
                    status = self.client.get(f"{PDF}/{queued['id']}").json()
                    self.assertEqual(status["status"], "completed")
                    self.assertTrue(status["target_met"])
                    self.assertEqual(status["output_size"], 6)
                    self.assertEqual(self.client.get(status["download_url"]).content, b"result")

    def test_pdf_kb_invalid_and_ambiguous_targets(self):
        cases = [
            ({"custom_size_kb": "0"}, "Choose a size limit from 1 to 50,000 KB."),
            ({"custom_size_kb": "50001"}, "Choose a size limit from 1 to 50,000 KB."),
            ({"custom_size_kb": "300", "custom_size_mb": "1"},
             "Choose exactly one custom size in KB or MB."),
        ]
        cases += [({"custom_size_kb": value}, "Enter a whole-number target in KB.")
                  for value in ("-1", "+10", " 10", "1.5", "10.0", "1_000", "１０", "bad", "9" * 5000)]
        for fields, message in cases:
            with self.subTest(fields={key: value[:25] for key, value in fields.items()}):
                response = self.post(PDF, size_option="custom", **fields)
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json(), {"detail": message})
        for fields in ({}, {"custom_size_kb": ""}, {"custom_size_kb": "", "custom_size_mb": ""}):
            self.assertEqual(self.post(PDF, size_option="custom", **fields).status_code, 422)
        self.assertFalse(app.state.compression.jobs)
        self.assertFalse(list(app.state.compression.root.iterdir()))

    def test_pdf_kb_actual_size_is_the_download_boundary(self):
        for output_size in (299_999, 300_000, 300_001):
            with self.subTest(output_size=output_size):
                def encode(source, output, target):
                    self.assertEqual(target, 300_000)
                    output.write_bytes(bytes(output_size))
                    return CompressionOutcome(299_999, True, "Ready")

                with patch("toolsku.workers.compression.compress_pdf", side_effect=encode):
                    response = self.post(PDF, size_option="custom", custom_size_kb="300")
                    self.assertEqual(response.status_code, 202)
                    self.drain()
                job_id = response.json()["id"]
                url = f"{PDF}/{job_id}"
                status = self.client.get(url).json()
                self.assertEqual(status["output_size"], output_size)
                self.assertIs(status["target_met"], output_size <= 300_000)
                if output_size <= 300_000:
                    self.assertEqual(status["status"], "completed")
                    self.assertEqual(status["download_url"], url + "/download")
                    self.assertEqual(len(self.client.get(status["download_url"]).content), output_size)
                else:
                    self.assertEqual(status["status"], "failed")
                    self.assertIn("300 KB or less", status["message"])
                    self.assertIn("301 KB", status["message"])
                    self.assertIsNone(status["download_url"])
                    self.assertEqual(self.client.get(url + "/download").status_code, 404)
                    self.assertFalse(app.state.compression.jobs[job_id].directory.exists())

    @skipUnless(shutil.which("qpdf") and shutil.which("gs"), "qpdf and Ghostscript required")
    def test_real_pdf_kb_compression_download_and_unreachable_target(self):
        # A high-resolution synthetic page exercises image downsampling without any private files.
        image = Image.frombytes("RGB", (1200, 1600), random.Random(10).randbytes(1200 * 1600 * 3))
        buffer = BytesIO()
        image.save(buffer, "PDF", resolution=300, quality=95)
        source = buffer.getvalue()
        self.assertGreater(len(source), 300_000)
        for kb in (300, 1):
            with self.subTest(kb=kb):
                response = self.post(PDF, ("synthetic.pdf", source), size_option="custom", custom_size_kb=str(kb))
                self.assertEqual(response.status_code, 202)
                self.drain()
                url = f"{PDF}/{response.json()['id']}"
                status = self.client.get(url).json()
                if kb == 300:
                    self.assertEqual(status["status"], "completed", status["message"])
                    download = self.client.get(status["download_url"])
                    self.assertEqual(download.status_code, 200)
                    self.assertEqual(download.headers["content-type"], "application/pdf")
                    self.assertEqual(download.headers["x-content-type-options"], "nosniff")
                    self.assertEqual(len(download.content), status["output_size"])
                    self.assertLessEqual(len(download.content), 300_000)
                    self.assertEqual(len(PdfReader(BytesIO(download.content)).pages), 1)
                else:
                    self.assertEqual(status["status"], "failed", status["message"])
                    self.assertFalse(status["target_met"])
                    self.assertIsNone(status["download_url"])
                    self.assertEqual(self.client.get(url + "/download").status_code, 404)

    @skipUnless(shutil.which("qpdf"), "qpdf required")
    def test_real_pdf_already_meeting_kb_limit_is_unchanged(self):
        source = pdf_bytes()
        self.assertLess(len(source), 1_000)
        for data in (source, source + b" " * (1_000 - len(source))):
            with self.subTest(size=len(data)):
                response = self.post(PDF, ("small.pdf", data), size_option="custom", custom_size_kb="1")
                self.assertEqual(response.status_code, 202)
                self.drain()
                status = self.client.get(f"{PDF}/{response.json()['id']}").json()
                self.assertEqual(status["status"], "completed", status["message"])
                self.assertTrue(status["target_met"])
                self.assertEqual(self.client.get(status["download_url"]).content, data)

    def test_image_targets_and_source_formats(self):
        encode = self.enterContext(patch("toolsku.workers.compression.compress_image", side_effect=successful_encoder))
        for fmt, target in [("jpeg", 10), ("png", 50000), ("webp", None)]:
            with self.subTest(fmt=fmt):
                file = ("photo." + fmt, image_bytes(fmt))
                fields = {"size_option": "custom", "custom_size_kb": str(target)} if target else {}
                response = self.post(IMAGE, file, **fields)
                self.assertEqual(response.status_code, 202)
                job = response.json()
                self.assertEqual(job, {
                    "id": job["id"], "filename": file[0], "kind": "image", "status": "queued",
                    "original_size": len(file[1]), "output_size": None, "target_mb": None,
                    "target_kb": target, "target_met": None, "output_format": fmt,
                    "message": "Image dimensions: 32 × 16 pixels.", "download_url": None,
                })
                self.drain()
                self.assertEqual(encode.call_args.args[2:], (target * 1000 if target else None, fmt))

    def test_missing_file_keeps_fastapi_error(self):
        for base in (PDF, IMAGE):
            with self.subTest(base=base):
                response = self.client.post(base, data={"size_option": "custom"})
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json(), {"detail": [
                    {"type": "missing", "loc": ["body", "file"], "msg": "Field required", "input": None}
                ]})

    def test_invalid_fields_and_signatures(self):
        pdf_number = "Enter a whole-number target in megabytes, such as 3."
        image_number = "Enter a whole-number image size limit in KB."
        image_range = "Choose a size limit from 10 to 50,000 KB."
        cases = [
            (PDF, {"size_option": "unknown"}, "Choose a valid compression target."),
            (PDF, {"size_option": "custom"}, pdf_number),
            (PDF, {"size_option": "custom", "custom_size_mb": "0"}, "The target must be at least 1 MB."),
            (IMAGE, {"size_option": "unknown", "output_format": "gif"}, image_number),
            (IMAGE, {"size_option": "custom"}, image_number),
            (IMAGE, {"size_option": "custom", "custom_size_kb": "9", "output_format": "gif"}, image_range),
            (IMAGE, {"size_option": "custom", "custom_size_kb": "50001"}, image_range),
            (IMAGE, {"output_format": "gif"}, "Choose JPEG, PNG, or WebP as the output format."),
        ]
        for value in ("", "-1", "+10", " 10", "1.5", "10.0", "1_000", "１０", "bad"):
            cases.append((PDF, {"size_option": "custom", "custom_size_mb": value}, pdf_number))
            cases.append((IMAGE, {"size_option": "custom", "custom_size_kb": value}, image_number))
        for base, fields, detail in cases:
            with self.subTest(base=base, fields=fields):
                invalid = self.post(base, **fields)
                self.assertEqual(invalid.status_code, 422)
                self.assertEqual(invalid.json(), {"detail": detail})
        for base, file in [(PDF, ("report.txt", pdf_bytes())), (PDF, ("report.pdf", b"bad")),
                           (PDF, ("late.pdf", bytes(1020) + pdf_bytes())),
                           (IMAGE, ("image.jpg", image_bytes())), (IMAGE, ("empty.png", b""))]:
            self.assertEqual(self.post(base, file).status_code, 415)
        self.assertFalse(app.state.compression.jobs)
        self.assertFalse(list(app.state.compression.root.iterdir()))
        with patch("toolsku.workers.compression.compress_pdf", side_effect=successful_encoder):
            self.assertEqual(self.post(PDF, ("early.pdf", bytes(1019) + pdf_bytes())).status_code, 202)
            self.drain()

    def test_unused_custom_fields_are_ignored(self):
        self.enterContext(patch("toolsku.workers.compression.compress_pdf", side_effect=successful_encoder))
        self.enterContext(patch("toolsku.workers.compression.compress_image", side_effect=successful_encoder))
        for base, fields, key, expected in [
            (PDF, {"size_option": "1", "custom_size_mb": "invalid", "custom_size_kb": "bad"}, "target_mb", 1),
            (PDF, {"size_option": "custom", "custom_size_mb": "3", "custom_size_kb": ""}, "target_mb", 3),
            (PDF, {"size_option": "custom", "custom_size_mb": "", "custom_size_kb": "300"}, "target_kb", 300),
            (PDF, {"custom_size_mb": "0"}, "target_mb", None),
            (IMAGE, {"custom_size_kb": "invalid"}, "target_kb", None),
            (IMAGE, {"size_option": "custom", "custom_size_kb": "0010"}, "target_kb", 10),
        ]:
            with self.subTest(base=base, fields=fields):
                response = self.post(base, **fields)
                self.assertEqual(response.status_code, 202)
                self.assertEqual(response.json()[key], expected)
        self.drain()

    def test_byte_and_pixel_boundaries(self):
        self.enterContext(patch("toolsku.workers.compression.compress_pdf", side_effect=successful_encoder))
        self.enterContext(patch("toolsku.workers.compression.compress_image", side_effect=successful_encoder))
        for base, (name, data) in self.samples.items():
            with tempfile.TemporaryFile() as upload:
                upload.write(data)
                for limit, expected in [(50_000_000, 202), (50_000_001, 413)]:
                    upload.truncate(limit)
                    upload.seek(0)
                    self.assertEqual(self.post(base, (name, upload)).status_code, expected)
                    self.drain()
        # Only the PNG header is inspected before handing the file to the encoder.
        for pixels, expected in [(40_000_000, 202), (40_000_001, 413)]:
            header = image_bytes()[:16] + pixels.to_bytes(4, "big") + (1).to_bytes(4, "big")
            self.assertEqual(self.post(IMAGE, ("large.png", header)).status_code, expected)
            self.drain()
        self.assertEqual(len(app.state.compression.jobs), 3)
        self.assertEqual(len(list(app.state.compression.root.iterdir())), 3)

    def test_real_downloads_and_job_isolation(self):
        for base, fmt, suffix in [(PDF, "pdf", "pdf"), (IMAGE, "jpeg", "jpg"),
                                  (IMAGE, "png", "png"), (IMAGE, "webp", "webp")]:
            with self.subTest(fmt=fmt):
                fields = {"output_format": fmt} if base == IMAGE else {}
                queued = self.post(base, **fields).json()
                self.drain()
                job_id = queued["id"]
                status = self.client.get(f"{base}/{job_id}").json()
                self.assertEqual(status["status"], "completed", status["message"])
                self.assertEqual(status["download_url"], f"{base}/{job_id}/download")
                response = self.client.get(status["download_url"])
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["x-content-type-options"], "nosniff")
                stem = "report" if base == PDF else "photo"
                self.assertEqual(response.headers["content-disposition"],
                                 f'attachment; filename="compressed-{stem}.{suffix}"')
                self.assertEqual(len(response.content), status["output_size"])
                if base == PDF:
                    self.assertEqual(response.headers["content-type"], "application/pdf")
                    self.assertEqual(len(PdfReader(BytesIO(response.content)).pages), 1)
                else:
                    self.assertEqual(response.headers["content-type"], "image/" + fmt)
                    with Image.open(BytesIO(response.content)) as image:
                        image.load()
                        self.assertEqual(image.format, fmt.upper())
                self.assertFalse(app.state.compression.jobs[job_id].source_path.exists())
                for other in ({PDF, IMAGE, WATERMARK} - {base}):
                    for tail in ("", "/download"):
                        self.assertEqual(self.client.get(f"{other}/{job_id}{tail}").status_code, 404)

    def test_failure_cleanup_and_recovery(self):
        def fail(source, output, target):
            if target:
                output.write_bytes(bytes(target + 1))
                return CompressionOutcome(target + 1, False, "Missed target")
            output.write_bytes(b"partial")
            raise CompressionError("Encoder failed")

        with patch("toolsku.workers.compression.compress_pdf", side_effect=fail):
            for option in ("1", "recommended"):
                job_id = self.post(PDF, size_option=option).json()["id"]
                self.drain()
                url = f"{PDF}/{job_id}"
                status = self.client.get(url).json()
                self.assertEqual(status["status"], "failed")
                self.assertIs(status["target_met"], False if option == "1" else None)
                self.assertIsNone(status["download_url"])
                self.assertEqual(self.client.get(url + "/download").status_code, 404)
                self.assertFalse(app.state.compression.jobs[job_id].directory.exists())
        with patch("toolsku.workers.compression.compress_pdf", side_effect=successful_encoder):
            job_id = self.post(PDF).json()["id"]
            self.drain()
            self.assertEqual(self.client.get(f"{PDF}/{job_id}/download").content, b"result")

    def test_independent_queues_under_contention(self):
        release = Event()
        started = Event()
        watermark_started = Event()
        resume = asyncio.Event()

        def hold_compression(*args):
            started.set()
            if not release.wait(10):
                raise CompressionError("Timed out waiting for release")
            return successful_encoder(*args)

        async def hold_watermark(job, settings):
            watermark_started.set()
            await asyncio.wait_for(resume.wait(), 10)
            job.output.write_bytes(b"marked")
            return True

        def submit(base):
            if base == WATERMARK:
                return self.post(base, self.samples[IMAGE], kind="text", text="COPY")
            return self.post(base)

        self.enterContext(patch("toolsku.workers.compression.compress_pdf", side_effect=hold_compression))
        self.enterContext(patch("toolsku.workers.compression.compress_image", side_effect=hold_compression))
        self.enterContext(patch("toolsku.workers.watermark.generate", hold_watermark))
        watermarks = app.state.watermarks
        for saturated in (PDF, WATERMARK):
            with self.subTest(saturated=saturated):
                started.clear()
                watermark_started.clear()
                release.clear()
                self.client.portal.call(resume.clear)
                try:
                    for base, ready in ((PDF, started), (WATERMARK, watermark_started)):
                        job_id = submit(base).json()["id"]
                        self.assertTrue(ready.wait(2))
                        url = f"{base}/{job_id}"
                        self.assertEqual(self.client.get(url).json()["status"], "processing")
                        self.assertEqual(self.client.get(url + "/download").status_code, 404)
                    waiting = [PDF, IMAGE] * 3 + [IMAGE] if saturated == PDF else [WATERMARK] * 7
                    for base in waiting:
                        response = submit(base)
                        self.assertEqual(response.status_code, 202)
                        url = f"{base}/{response.json()['id']}"
                        self.assertEqual(self.client.get(url).json()["status"], "queued")
                        self.assertEqual(self.client.get(url + "/download").status_code, 404)
                    with ThreadPoolExecutor(max_workers=4) as pool:
                        results = list(pool.map(submit, [saturated] * 4))
                    self.assertCountEqual([r.status_code for r in results], [202, 503, 503, 503])
                    other = WATERMARK if saturated == PDF else IMAGE
                    self.assertEqual(submit(other).status_code, 202)
                finally:
                    release.set()
                    self.client.portal.call(resume.set)
                    self.drain()
                    self.client.portal.call(asyncio.wait_for, watermarks.queue.join(), 10)

                for jobs, root in [(app.state.compression.jobs, app.state.compression.root),
                                   (watermarks.jobs, watermarks.root)]:
                    self.assertEqual(len([p for p in root.iterdir() if p.is_dir()]), len(jobs))
                    self.assertTrue(all(job.status == "completed" for job in jobs.values()))
        self.assertEqual(len(set(app.state.compression.jobs) | set(watermarks.jobs)), 22)
