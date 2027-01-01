import asyncio
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import RectangleObject
from reportlab.pdfgen.canvas import Canvas

from toolsku.schemas.convert import (
    ConvertError,
    ConvertUploadTooLarge,
    PdfImageSettings,
    UploadInfo,
    validate_image_pdf_request,
    validate_pdf_request,
    validate_request_size,
)
from toolsku.services.convert.images_to_pdf import images_to_pdf
from toolsku.services.convert.jobs import ConvertJobs
from toolsku.services.convert.pdf_to_images import pdf_to_images
from toolsku.services.convert import pdf_to_images as pdf_renderer
from toolsku.workers.convert import process_queue
from toolsku.workers import convert as convert_worker


class ConvertRequestTests(TestCase):
    def test_pdf_page_selection_deduplicates_sorts_and_caps_before_expansion(self):
        upload = UploadInfo("sample.pdf", 100)
        _, defaults = validate_pdf_request([("files", upload)])
        self.assertEqual((defaults.pages, defaults.format, defaults.quality), ((), "jpg", "standard"))
        _, selected = validate_pdf_request([
            ("files", upload), ("pages", "5,1,3-5,2-3"),
            ("format", "png"), ("quality", "high"),
        ])
        self.assertEqual(selected.pages, (1, 2, 3, 4, 5))
        self.assertEqual((selected.format, selected.quality), ("png", "high"))
        _, boundary = validate_pdf_request([("files", upload), ("pages", "1-100")])
        self.assertEqual(len(boundary.pages), 100)
        for value in (
            "0", "03", "4-2", "1,", "1-1000000000", "9" * 5000,
            "1-" + "9" * 5000, ",".join(["1"] * 2049),
        ):
            with self.subTest(pages=value), self.assertRaises(ConvertError):
                validate_pdf_request([("files", upload), ("pages", value)])

    def test_pdf_rejects_wrong_fields_files_and_duplicate_scalars(self):
        upload = UploadInfo("sample.pdf", 100)
        for items in (
            [], [("files", UploadInfo("photo.png", 100))],
            [("files", upload), ("files", upload)],
            [("files", upload), ("rotations", "[0]")],
            [("files", upload), ("format", "gif")],
            [("files", upload), ("quality", "ultra")],
            [("files", upload), ("quality", "high"), ("quality", "standard")],
        ):
            with self.subTest(items=items), self.assertRaises(ConvertError):
                validate_pdf_request(items)

    def test_limits_and_defaults(self):
        files, settings = validate_image_pdf_request([
            ("files", UploadInfo("one.png", 25_000_000)),
            ("files", UploadInfo("two.webp", 25_000_000)),
        ])
        self.assertEqual(len(files), 2)
        self.assertEqual(settings.rotations, (0, 0))
        validate_request_size(51_000_000)
        with self.assertRaises(ConvertUploadTooLarge):
            validate_request_size(51_000_001)
        with self.assertRaises(ConvertUploadTooLarge):
            validate_image_pdf_request([
                ("files", UploadInfo("a.jpg", 25_000_001)),
                ("files", UploadInfo("b.jpg", 25_000_000)),
            ])

    def test_rotations_are_defaulted_only_when_absent(self):
        one_file = [("files", UploadInfo("one.png", 1))]
        self.assertEqual(validate_image_pdf_request(one_file)[1].rotations, (0,))
        for rotations in ("[]", "[90,180]", "[" * 2000):
            with self.subTest(rotations=rotations[:12]), self.assertRaises(ConvertError):
                validate_image_pdf_request([*one_file, ("rotations", rotations)])

    def test_rejects_invalid_count_fields_and_rotations(self):
        for entries in (
            [], [("files", UploadInfo("a.pdf", 10))],
            [("files", UploadInfo(f"{i}.png", 1)) for i in range(31)],
            [("files", UploadInfo("a.png", 1)), ("page_size", "a4"), ("page_size", "letter")],
            [("files", UploadInfo("a.png", 1)), ("unknown", "x")],
            [("files", UploadInfo("a.png", 1)), ("rotations", "[360]")],
        ):
            with self.subTest(entries=entries), self.assertRaises(ConvertError):
                validate_image_pdf_request(entries)


class ImageToPdfTests(TestCase):
    def test_original_page_orientation_changes_sheet_not_image_rotation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "wide.png"
            Image.new("RGB", (96, 48), "white").save(source)
            upload = ("files", UploadInfo(source.name, source.stat().st_size))
            for orientation, size in (("portrait", (36, 72)), ("landscape", (72, 36)), ("auto", (72, 36))):
                output = root / f"{orientation}.pdf"
                settings = validate_image_pdf_request([upload, ("orientation", orientation)])[1]
                images_to_pdf((source,), output, settings)
                page = PdfReader(output).pages[0]
                self.assertAlmostEqual(float(page.mediabox.width), size[0])
                self.assertAlmostEqual(float(page.mediabox.height), size[1])

    def test_rotation_orientation_margin_and_transparency(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "input.png"
            output = root / "result.pdf"
            image = Image.new("RGBA", (96, 48), (0, 0, 0, 0))
            image.putpixel((0, 0), (255, 0, 0, 255))
            image.save(source)
            _, settings = validate_image_pdf_request([
                ("files", UploadInfo(source.name, source.stat().st_size)),
                ("rotations", "[90]"), ("page_size", "a4"),
                ("orientation", "landscape"), ("margin", "small"),
            ])
            images_to_pdf((source,), output, settings)
            page = PdfReader(output).pages[0]
            self.assertGreater(float(page.mediabox.width), float(page.mediabox.height))
            # 96×48 becomes 48×96 at 96 dpi, centered within a 5 mm inset.
            self.assertAlmostEqual(float(page.mediabox.width), 841.89, delta=0.1)
            self.assertAlmostEqual(float(page.mediabox.height), 595.28, delta=0.1)
            self.assertEqual(len(PdfReader(output).pages), 1)

    @unittest.skipUnless(shutil.which("gs"), "Ghostscript required for pixel comparison")
    def test_clockwise_rotation_and_transparency_in_rendered_pdf(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, output, rendered = (root / name for name in ("input.png", "result.pdf", "render.png"))
            image = Image.new("RGBA", (48, 24), (0, 0, 0, 0))
            for y in range(12):
                for x in range(12):
                    image.putpixel((x, y), (255, 0, 0, 255))
            image.save(source)
            settings = validate_image_pdf_request([
                ("files", UploadInfo(source.name, source.stat().st_size)), ("rotations", "[90]"),
            ])[1]
            images_to_pdf((source,), output, settings)
            subprocess.run([
                "gs", "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-sDEVICE=png16m", "-r96",
                f"-sOutputFile={rendered}", str(output),
            ], check=True, capture_output=True)
            with Image.open(rendered) as result:
                self.assertEqual(result.size, (24, 48))
                self.assertGreater(result.getpixel((18, 5))[0], 200)  # top-left moved to top-right
                self.assertGreater(min(result.getpixel((5, 5))[:3]), 240)  # transparent area is white

    def test_original_size_and_multiple_pages(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            sources = []
            for name, size in (("a.jpg", (96, 48)), ("b.png", (48, 96))):
                path = root / name
                Image.new("RGB", size, "white").save(path)
                sources.append(path)
            output = root / "out.pdf"
            images_to_pdf(tuple(sources), output, validate_image_pdf_request([
                ("files", UploadInfo(path.name, path.stat().st_size)) for path in sources
            ])[1])
            pages = PdfReader(output).pages
            self.assertEqual(len(pages), 2)
            self.assertAlmostEqual(float(pages[0].mediabox.width), 72)
            self.assertAlmostEqual(float(pages[0].mediabox.height), 36)
            self.assertAlmostEqual(float(pages[1].mediabox.width), 36)
            self.assertAlmostEqual(float(pages[1].mediabox.height), 72)


class PdfToImageTests(TestCase):
    def make_pdf(self, path):
        canvas = Canvas(str(path), pagesize=(240, 160))
        canvas.setFillColorRGB(1, 0, 0)
        canvas.rect(20, 30, 40, 50, fill=1)
        canvas.drawString(70, 60, "Page one vector")
        canvas.showPage()
        canvas.setFillColorRGB(0, 0, 1)
        canvas.rect(30, 40, 50, 30, fill=1)
        canvas.drawString(90, 70, "Page two vector")
        canvas.showPage()
        canvas.save()
        writer = PdfWriter(clone_from=PdfReader(path))
        writer.pages[0].cropbox = RectangleObject((10, 20, 210, 140))
        writer.pages[1].rotate(90)
        writer.write(str(path))

    @unittest.skipUnless(shutil.which("gs"), "Ghostscript required for rendered-page comparison")
    def test_direct_image_and_ordered_zip_render_visible_cropped_rotated_pages(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.pdf"
            self.make_pdf(source)
            upload = UploadInfo("private-name.pdf", source.stat().st_size)

            _, single_settings = validate_pdf_request([
                ("files", upload), ("pages", "1"), ("format", "png"), ("quality", "standard"),
            ])
            single = pdf_to_images(source, root, single_settings)
            with Image.open(single) as image:
                self.assertEqual(image.format, "PNG")
                self.assertEqual(image.size, (417, 250))
                self.assertEqual(single.name, "page-0001.png")

            _, zip_settings = validate_pdf_request([
                ("files", upload), ("pages", "2,1,2"), ("format", "jpg"), ("quality", "high"),
            ])
            archive_path = pdf_to_images(source, root, zip_settings)
            with zipfile.ZipFile(archive_path) as archive:
                self.assertEqual(archive.namelist(), ["page-0001.jpg", "page-0002.jpg"])
                with Image.open(archive.open("page-0002.jpg")) as page:
                    self.assertEqual(page.format, "JPEG")
                    self.assertEqual(page.size, (667, 1000))

    def test_bad_pdf_and_invalid_selection_leave_no_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "bad.pdf"
            source.write_bytes(b"not a pdf")
            _, settings = validate_pdf_request([("files", UploadInfo("bad.pdf", source.stat().st_size))])
            with self.assertRaises(ConvertError):
                pdf_to_images(source, root, settings)
            self.assertEqual(list(root.iterdir()), [source])

    def test_out_of_bounds_and_encrypted_pdfs_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.pdf"
            canvas = Canvas(str(source), pagesize=(100, 100))
            canvas.showPage()
            canvas.save()
            _, out_of_bounds = validate_pdf_request([
                ("files", UploadInfo("source.pdf", source.stat().st_size)), ("pages", "2"),
            ])
            with self.assertRaisesRegex(ConvertError, "within the PDF"):
                pdf_to_images(source, root, out_of_bounds)
            writer = PdfWriter(clone_from=PdfReader(source))
            writer.encrypt("synthetic")
            writer.write(str(source))
            _, encrypted = validate_pdf_request([
                ("files", UploadInfo("source.pdf", source.stat().st_size)),
            ])
            with self.assertRaisesRegex(ConvertError, "Encrypted"):
                pdf_to_images(source, root, encrypted)

    def test_page_pixel_limit_accounts_for_crop_rotation_and_user_unit(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "large.pdf"
            canvas = Canvas(str(source), pagesize=(6000, 6000))
            canvas.showPage()
            canvas.save()
            _, settings = validate_pdf_request([
                ("files", UploadInfo("large.pdf", source.stat().st_size)), ("quality", "high"),
            ])
            with self.assertRaisesRegex(ConvertError, "40 megapixel"):
                pdf_to_images(source, root, settings)

    def test_all_pages_over_cap_is_rejected_before_page_list_access(self):
        class Pages:
            def __len__(self):
                return 101

            def __getitem__(self, index):
                raise AssertionError("page list must not be expanded or indexed")

        class Reader:
            is_encrypted = False
            pages = Pages()

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "many.pdf"
            source.write_bytes(b"%PDF-synthetic")
            settings = PdfImageSettings(())
            with patch.object(pdf_renderer, "PdfReader", return_value=Reader()):
                with self.assertRaisesRegex(ConvertError, "up to 100"):
                    pdf_renderer._selected_pages(source, settings, pdf_renderer.time.monotonic() + 5)

    def test_renderer_failure_timeout_and_budget_leave_no_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.pdf"
            self.make_pdf(source)
            settings = PdfImageSettings((1,), "png", "standard")
            output = root / "page-0001.png"
            with patch.object(pdf_renderer.shutil, "which", return_value="/synthetic/gs"), patch.object(
                pdf_renderer, "_render_page", side_effect=ConvertError("synthetic renderer failure")
            ):
                with self.assertRaisesRegex(ConvertError, "synthetic renderer failure"):
                    pdf_to_images(source, root, settings)
            self.assertFalse(output.exists())
            self.assertEqual(list(root.iterdir()), [source])

            output.write_bytes(b"keep existing")
            with patch.object(pdf_renderer.shutil, "which", return_value="/synthetic/gs"):
                with self.assertRaisesRegex(ConvertError, "already exists"):
                    pdf_to_images(source, root, settings)
            self.assertEqual(output.read_bytes(), b"keep existing")

            output.unlink()
            with patch.object(pdf_renderer.subprocess, "run", side_effect=subprocess.TimeoutExpired("gs", 1)):
                with self.assertRaisesRegex(ConvertError, "too long"):
                    pdf_renderer._render_page(
                        "/synthetic/gs", source, root / "partial.png", 1, 150, "png",
                        pdf_renderer.time.monotonic() + 1, 1024,
                    )
            self.assertFalse((root / "partial.png").exists())

    def test_malformed_user_unit_and_geometry_are_safe_errors(self):
        class Box:
            left = 0
            bottom = 0
            right = 100
            top = 100

        class Page:
            mediabox = cropbox = Box()
            rotation = 0

            def get(self, key, default):
                return float("inf") if key == "/UserUnit" else default

        with self.assertRaisesRegex(ConvertError, "bounds are invalid"):
            pdf_renderer._page_pixels(Page(), 150)

    def test_zip_renderer_receives_only_remaining_scratch_and_output_budget(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.pdf"
            self.make_pdf(source)
            settings = PdfImageSettings((1, 2), "png", "standard")
            budgets = []

            def write_page(_gs, _source, target, _page, _dpi, _fmt, _deadline, byte_limit):
                budgets.append(byte_limit)
                target.write_bytes(b"page image")

            with patch.object(pdf_renderer.shutil, "which", return_value="/synthetic/gs"), patch.object(
                pdf_renderer, "_render_page", side_effect=write_page
            ):
                result = pdf_to_images(source, root, settings)
            self.assertEqual(result.name, "pages.zip")
            self.assertTrue(all(0 < budget < pdf_renderer.MAX_OUTPUT_BYTES for budget in budgets))
            with zipfile.ZipFile(result) as archive:
                self.assertEqual(archive.namelist(), ["page-0001.png", "page-0002.png"])

    def test_zip_scratch_budget_counts_render_and_streamed_copy(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.pdf"
            self.make_pdf(source)
            settings = PdfImageSettings((1, 2), "png", "standard")

            def write_page(_gs, _source, target, _page, _dpi, _fmt, _deadline, _byte_limit):
                target.write_bytes(b"x" * 100)

            with patch.object(pdf_renderer, "MAX_TEMP_BYTES", source.stat().st_size + 180), patch.object(
                pdf_renderer, "ZIP_METADATA_RESERVE", 0
            ), patch.object(pdf_renderer.shutil, "which", return_value="/synthetic/gs"), patch.object(
                pdf_renderer, "_render_page", side_effect=write_page
            ):
                with self.assertRaisesRegex(ConvertError, "size limit"):
                    pdf_to_images(source, root, settings)
            self.assertFalse((root / "pages.zip").exists())
            self.assertEqual([path.name for path in root.iterdir()], ["source.pdf"])



class ConvertJobTests(IsolatedAsyncioTestCase):
    async def test_generate_owns_and_kills_process_group_on_timeout_and_cancel(self):
        class Child:
            pid = 12345
            returncode = None

            async def communicate(self, _payload):
                await asyncio.Event().wait()

            async def wait(self):
                self.returncode = -9
                return self.returncode

        for cancel in (False, True):
            child = Child()
            with tempfile.TemporaryDirectory() as temporary:
                source = Path(temporary) / "page-0001.jpg"
                source.touch()
                job = ConvertJobs(Path(temporary)).enqueue(
                    (source,), validate_image_pdf_request([
                        ("files", UploadInfo(source.name, 0 + 1)),
                    ])[1],
                )
                with patch.object(convert_worker.asyncio, "create_subprocess_exec", new_callable=AsyncMock,
                                  return_value=child) as spawn, \
                     patch.object(convert_worker.os, "killpg") as kill_group, \
                     patch.object(convert_worker, "COMMAND_TIMEOUT_SECONDS", 0.01):
                    task = asyncio.create_task(convert_worker.generate(job))
                    if cancel:
                        await asyncio.sleep(0)
                        task.cancel()
                        with self.assertRaises(asyncio.CancelledError):
                            await task
                    else:
                        self.assertFalse(await task)
                    self.assertTrue(spawn.call_args.kwargs["start_new_session"])
                    kill_group.assert_called_once_with(child.pid, convert_worker.signal.SIGKILL)
                    self.assertEqual(child.returncode, -9)

    async def test_timeout_or_cancel_kills_group_even_after_leader_exits(self):
        class ExitedChild:
            pid = 23456
            returncode = None

            async def communicate(self, _payload):
                self.returncode = 0
                await asyncio.Event().wait()

            async def wait(self):
                return self.returncode

        for cancel in (False, True):
            child = ExitedChild()
            with tempfile.TemporaryDirectory() as temporary:
                source = Path(temporary) / "source.pdf"
                source.write_bytes(b"synthetic")
                job = ConvertJobs(Path(temporary)).enqueue((source,), PdfImageSettings((1,)))
                with patch.object(convert_worker.asyncio, "create_subprocess_exec", new_callable=AsyncMock,
                                  return_value=child), patch.object(convert_worker.os, "killpg") as kill_group, \
                     patch.object(convert_worker, "COMMAND_TIMEOUT_SECONDS", 0.01):
                    task = asyncio.create_task(convert_worker.generate(job))
                    await asyncio.sleep(0)
                    if cancel:
                        task.cancel()
                        with self.assertRaises(asyncio.CancelledError):
                            await task
                    else:
                        self.assertFalse(await task)
                    kill_group.assert_called_once_with(child.pid, convert_worker.signal.SIGKILL)

    async def test_pdf_output_discovery_is_exact_for_explicit_pages_and_all_single_page(self):
        class SuccessfulChild:
            pid = 34567
            returncode = 0

            def __init__(self, output):
                self.output = output

            async def communicate(self, _payload):
                self.output.write_bytes(b"rendered")

            async def wait(self):
                return self.returncode

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "input.pdf"
            source.write_bytes(b"source")
            explicit = ConvertJobs(root).enqueue((source,), PdfImageSettings((1,), "png"))
            wrong = explicit.output.parent / "page-0002.png"
            with patch.object(convert_worker.asyncio, "create_subprocess_exec", new_callable=AsyncMock,
                              return_value=SuccessfulChild(wrong)), patch.object(convert_worker.os, "killpg"):
                self.assertFalse(await convert_worker.generate(explicit))
            self.assertNotEqual(explicit.output.name, wrong.name)

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "input.pdf"
            source.write_bytes(b"source")
            all_pages = ConvertJobs(root).enqueue((source,), PdfImageSettings((), "jpg"))
            direct = root / "page-0001.jpg"
            with patch.object(convert_worker.asyncio, "create_subprocess_exec", new_callable=AsyncMock,
                              return_value=SuccessfulChild(direct)):
                self.assertTrue(await convert_worker.generate(all_pages))
            self.assertEqual(all_pages.output.name, "page-0001.jpg")

    async def test_queue_cancellation_cleans_active_job_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            service = ConvertJobs(root)
            with service.reserve() as directory:
                source = directory / "queued.png"
                source.write_bytes(b"synthetic")
                job = service.enqueue((source,), validate_image_pdf_request([
                    ("files", UploadInfo(source.name, source.stat().st_size)),
                ])[1])
            with patch("toolsku.workers.convert.generate", side_effect=asyncio.CancelledError):
                worker = asyncio.create_task(process_queue(service))
                with self.assertRaises(asyncio.CancelledError):
                    await worker
            self.assertEqual(job.status, "failed")
            self.assertFalse(source.parent.exists())

    async def test_source_named_like_pdf_page_is_not_discovered_as_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            service = ConvertJobs(root)
            with service.reserve() as directory:
                source = directory / "page-0001.jpg"
                Image.new("RGB", (8, 6), "red").save(source)
                settings = validate_image_pdf_request([
                    ("files", UploadInfo(source.name, source.stat().st_size)),
                ])[1]
                job = service.enqueue((source,), settings)
            worker = asyncio.create_task(process_queue(service))
            try:
                await asyncio.wait_for(service.queue.join(), 20)
            finally:
                worker.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await worker
            self.assertEqual(job.status, "completed")
            self.assertEqual(job.output.name, "converted.pdf")

    async def test_real_pdf_jobs_produce_single_and_zip_outputs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            service = ConvertJobs(root)
            jobs = []
            for selection in ((1,), (1, 2)):
                with service.reserve() as directory:
                    source = directory / "upload.pdf"
                    canvas = Canvas(str(source), pagesize=(120, 80))
                    canvas.drawString(10, 30, "Synthetic vector page one")
                    canvas.showPage()
                    canvas.drawString(10, 30, "Synthetic vector page two")
                    canvas.showPage()
                    canvas.save()
                    settings = PdfImageSettings(selection, "png", "standard")
                    jobs.append(service.enqueue((source,), settings))
            with service.reserve() as directory:
                bad = directory / "bad.pdf"
                bad.write_bytes(b"not a PDF")
                failed = service.enqueue((bad,), PdfImageSettings(()))

            worker = asyncio.create_task(process_queue(service))
            try:
                await asyncio.wait_for(service.queue.join(), 30)
            finally:
                worker.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await worker

            self.assertEqual([job.status for job in jobs], ["completed", "completed"])
            self.assertEqual(failed.status, "failed")
            self.assertFalse(bad.parent.exists())
            self.assertEqual(jobs[0].output.name, "page-0001.png")
            self.assertEqual(jobs[1].output.name, "pages.zip")
            with zipfile.ZipFile(jobs[1].output) as archive:
                self.assertEqual(archive.namelist(), ["page-0001.png", "page-0002.png"])

    async def test_real_queue_child_success_and_bad_input_cleanup(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            service = ConvertJobs(root)
            with service.reserve() as directory:
                source = directory / "valid.png"
                Image.new("RGB", (16, 8), "blue").save(source)
                success = service.enqueue((source,), validate_image_pdf_request([
                    ("files", UploadInfo(source.name, source.stat().st_size)),
                ])[1])
            with service.reserve() as directory:
                invalid = directory / "invalid.png"
                invalid.write_bytes(b"not an image")
                failure = service.enqueue((invalid,), validate_image_pdf_request([
                    ("files", UploadInfo(invalid.name, invalid.stat().st_size)),
                ])[1])

            worker = asyncio.create_task(process_queue(service))
            try:
                await asyncio.wait_for(service.queue.join(), 20)
            finally:
                worker.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await worker

            self.assertEqual(success.status, "completed")
            self.assertEqual(len(PdfReader(success.output).pages), 1)
            self.assertFalse(source.exists())
            self.assertEqual(failure.status, "failed")
            self.assertFalse(invalid.parent.exists())

    async def test_reserve_enqueue_finish_expiry_and_active_download(self):
        with tempfile.TemporaryDirectory() as temporary:
            service = ConvertJobs(Path(temporary))
            with service.reserve() as directory:
                source = directory / "image.png"
                source.write_bytes(b"image")
                job = service.enqueue((source,), validate_image_pdf_request([
                    ("files", UploadInfo("image.png", 5)),
                ])[1])
            self.assertEqual(job.status, "queued")
            job.output.write_bytes(b"pdf")
            service.finish(job, True)
            self.assertFalse(source.exists())
            self.assertEqual(service.lookup(job.id).status, "completed")
            with service.active_download(job):
                service.expire(job)
                self.assertTrue(job.output.exists())
            self.assertFalse(job.output.parent.exists())

    def test_cancelled_reservation_cleans_files_and_slot(self):
        with tempfile.TemporaryDirectory() as temporary:
            service = ConvertJobs(Path(temporary))
            with self.assertRaises(asyncio.CancelledError), service.reserve() as directory:
                (directory / "partial").touch()
                raise asyncio.CancelledError
            self.assertFalse(directory.exists())
            self.assertEqual(service.uploading, 0)
            with service.reserve():
                pass
