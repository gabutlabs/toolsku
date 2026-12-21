import shutil
import subprocess
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from PIL import Image, ImageChops
from pypdf import PdfReader, PdfWriter
from pypdf.generic import RectangleObject
from reportlab.pdfgen.canvas import Canvas

from toolsku.schemas.watermark import UploadInfo, WatermarkError, validate_watermark
from toolsku.services.watermark.pdf import watermark_pdf


def raster(path: Path, number: int) -> Image.Image:
    data = subprocess.check_output([
        "gs", "-q", "-dSAFER", "-dNOPLATFONTS", "-dBATCH", "-dNOPAUSE", "-dUseCropBox",
        "-sDEVICE=png16m", "-r72", f"-dFirstPage={number}", f"-dLastPage={number}",
        "-sOutputFile=-", str(path),
    ])
    return Image.open(BytesIO(data)).convert("RGB")


class PdfWatermarkTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.source = Path(directory.name) / "sample.pdf"
        self.output = self.source.with_name("marked.pdf")
        self.logo = self.source.with_name("logo.png")
        Image.new("RGBA", (40, 20), "red").save(self.logo)
        self.make_pdf(5)

    def make_pdf(self, count):
        stream = BytesIO()
        canvas = Canvas(stream, pagesize=(240, 160))
        for number in range(1, count + 1):
            canvas.drawString(30, 50, f"Original {number}")
            canvas.showPage()
        canvas.save()
        writer = PdfWriter(clone_from=PdfReader(stream))
        for index, page in enumerate(writer.pages):
            page.cropbox = RectangleObject((20, 30, 220, 130))
            page.rotate(90 * (index % 4))
        writer.pages[-1].mediabox = RectangleObject((0, 0, 140, 160))
        writer.pages[-1].cropbox = RectangleObject((20, 30, 130, 130))
        writer.write(str(self.source))

    def stamp(self, **changes):
        fields = {"file": UploadInfo(self.source.name, self.source.stat().st_size),
                  "opacity": "100", "size": "20"}
        if "text" in changes:
            fields["kind"] = "text"
        else:
            fields.update(kind="logo", logo=UploadInfo(self.logo.name, self.logo.stat().st_size))
        settings = validate_watermark((fields | changes).items())
        watermark_pdf(self.source, self.output, settings, self.logo)
        return PdfReader(self.output)

    def test_crop_beyond_media_uses_the_intersection(self):
        writer = PdfWriter(clone_from=PdfReader(self.source))
        writer.pages[0].cropbox = RectangleObject((-20, 30, 200, 130))
        writer.write(str(self.source))
        page = self.stamp(position="top-left").pages[0]
        self.assertEqual(page.cropbox, [-20, 30, 200, 130])
        contents = page.get_contents()
        if contents is None:
            self.fail("Expected a PDF content stream")
        transforms = [args for args, op in contents.operations if op == b"cm"]
        self.assertIn([1, 0, 0, 1, 0, 30], transforms)

    def test_page_selection_and_selectable_text(self):
        original = PdfReader(self.source)
        result = self.stamp(pages="1,3-5,4", text="COPY")
        self.assertEqual(len(result.pages), 5)
        for index, page in enumerate(result.pages):
            before = original.pages[index]
            self.assertEqual(page.extract_text().strip(), f"Original {index + 1}")
            self.assertEqual(page.mediabox, before.mediabox)
            self.assertEqual(page.cropbox, before.cropbox)
            self.assertEqual(page.rotation, before.rotation)
            if index == 1:
                actual, expected = page.get_contents(), before.get_contents()
                if actual is None or expected is None:
                    self.fail("Missing content on an unselected page")
                self.assertEqual(actual.get_data(), expected.get_data())
            else:
                resources = page["/Resources"]
                if not isinstance(resources, dict):
                    self.fail("Expected a PDF resource dictionary")
                self.assertEqual(len(resources["/XObject"]), 1)

    def test_invalid_documents_and_page_bounds(self):
        with self.assertRaises(WatermarkError):
            self.stamp(pages="6")
        writer = PdfWriter(clone_from=PdfReader(self.source))
        writer.encrypt("fixture")
        writer.write(str(self.source))
        with self.assertRaisesRegex(WatermarkError, "Encrypted"):
            self.stamp()
        for data in (b"wrong format", b"%PDF-1.7\ntruncated"):
            self.source.write_bytes(data)
            with self.assertRaises(WatermarkError):
                self.stamp()
        self.assertFalse(self.output.exists())

    def test_large_document_reuses_overlay(self):
        self.make_pdf(300)
        result = self.stamp(pages="1,5,101,201,299", repeat="true", rotation="-30")
        self.assertEqual(len(result.pages), 300)
        refs = set()
        for number, page in enumerate(result.pages, 1):
            resources = page["/Resources"]
            if not isinstance(resources, dict):
                self.fail("Expected a PDF resource dictionary")
            objects = resources.get("/XObject", {})
            if number in (1, 5, 101, 201, 299):
                self.assertEqual(len(objects), 1)
                refs.add(next(iter(objects.values())).idnum)
            else:
                self.assertFalse(objects)
        self.assertEqual(len(refs), 1)

    @skipUnless(shutil.which("gs"), "Ghostscript required for pixel comparisons")
    def test_all_positions_and_page_rotations(self):
        for row in ("top", "middle", "bottom"):
            for col in ("left", "center", "right"):
                position = "center" if (row, col) == ("middle", "center") else f"{row}-{col}"
                self.stamp(position=position)
                for number in range(1, 6):
                    with self.subTest(position=position, page=number):
                        page = raster(self.output, number)
                        red, green, _ = page.split()
                        bounds = ImageChops.subtract(red, green).getbbox()
                        if bounds is None:
                            self.fail("Expected a visible watermark")
                        x, y, right, bottom = bounds
                        width = page.width * 0.2
                        height = width / 2
                        expected_x = {"left": 3, "center": (page.width - width) / 2,
                                      "right": page.width - width - 3}[col]
                        expected_y = {"top": 3, "middle": (page.height - height) / 2,
                                      "bottom": page.height - height - 3}[row]
                        self.assertAlmostEqual(x, expected_x, delta=1)
                        self.assertAlmostEqual(y, expected_y, delta=1)
                        self.assertAlmostEqual(right - x, width, delta=1)
                        self.assertAlmostEqual(bottom - y, height, delta=1)

    @skipUnless(shutil.which("gs"), "Ghostscript required for pixel comparisons")
    def test_opacity_color_rotation_and_repeat(self):
        self.stamp(opacity="0")
        self.assertEqual(raster(self.output, 1).tobytes(), raster(self.source, 1).tobytes())
        Image.new("RGBA", (40, 20), (255, 0, 0, 128)).save(self.logo)
        self.stamp(opacity="50", rotation="90")
        page = raster(self.output, 1)
        for point in ((100, 50), (100, 20)):
            pixel = page.getpixel(point)
            if not isinstance(pixel, tuple):
                self.fail("Expected an RGB pixel")
            self.assertAlmostEqual(pixel[1], 191, delta=2)
        self.assertEqual(page.getpixel((125, 50)), (255, 255, 255))
        for angle, size in (("-180", "5"), ("45", "100"), ("180", "100")):
            self.stamp(text="COPY", color="#0000ff", rotation=angle, size=size)
            red, _, blue = raster(self.output, 1).split()
            bounds = ImageChops.subtract(blue, red).getbbox()
            if bounds is None:
                self.fail("Expected a visible watermark")
            x, y, right, bottom = bounds
            self.assertGreaterEqual(min(x, y), 2)
            self.assertLessEqual(right - x, 2 * int(size) + 2)
            self.assertLessEqual(bottom, 98)
        self.stamp(repeat="true", rotation="-30")
        red, green, _ = raster(self.output, 1).split()
        bounds = ImageChops.subtract(red, green).getbbox()
        if bounds is None:
            self.fail("Expected a visible watermark")
        x, y, right, bottom = bounds
        self.assertLess(x, 20)
        self.assertGreater(right, 180)
