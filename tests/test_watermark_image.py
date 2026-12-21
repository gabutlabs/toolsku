from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from PIL import Image, ImageDraw

from toolsku.schemas.watermark import UploadInfo, WatermarkError, validate_watermark
from toolsku.services.watermark.image import watermark_image
from toolsku.services.watermark.layout import fitted_size, placements


class ImageWatermarkTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root / "image.png"
        self.logo = self.root / "logo.png"
        self.output = self.root / "output.png"
        Image.new("RGBA", (200, 100)).save(self.source)
        Image.new("RGBA", (40, 20), "red").save(self.logo)

    def settings(self, **changes):
        fields = {"file": UploadInfo(self.source.name, self.source.stat().st_size),
                  "opacity": "100", "size": "20"}
        if "text" in changes:
            fields["kind"] = "text"
        else:
            fields.update(kind="logo", logo=UploadInfo("logo.png", self.logo.stat().st_size))
        fields.update(changes)
        return validate_watermark(fields.items())

    def render(self, **changes):
        watermark_image(self.source, self.output, self.settings(**changes), self.logo)
        with Image.open(self.output) as result:
            return result.convert("RGBA")

    def test_nine_positions_for_text_and_logo(self):
        for size in ((200, 100), (100, 200)):
            Image.new("RGBA", size).save(self.source)
            for kind in ({}, {"text": "COPY", "color": "#0088FF"}):
                for row in ("top", "middle", "bottom"):
                    for col in ("left", "center", "right"):
                        pos = "center" if (row, col) == ("middle", "center") else f"{row}-{col}"
                        with self.subTest(size=size, kind=kind, position=pos):
                            result = self.render(position=pos, **kind)
                            bounds = result.getbbox()
                            if bounds is None:
                                self.fail("Expected a visible watermark")
                            x, y, right, bottom = bounds
                            self.assertAlmostEqual(right - x, size[0] * 0.2, delta=1)
                            horizontal = {"left": x, "center": x + right - size[0],
                                          "right": size[0] - right}
                            vertical = {"top": y, "middle": y + bottom - size[1],
                                        "bottom": size[1] - bottom}
                            self.assertAlmostEqual(horizontal[col], 0 if col == "center" else 3, delta=1)
                            self.assertAlmostEqual(vertical[row], 0 if row == "middle" else 3, delta=1)
                            if kind:
                                colors = result.getcolors(maxcolors=20000)
                                if colors is None:
                                    self.fail("Unexpected number of colors in text watermark")
                                for _, pixel in colors:
                                    if not isinstance(pixel, tuple):
                                        self.fail("Expected RGBA pixels")
                                    if pixel[3]:
                                        self.assertEqual(pixel[:3], (0, 136, 255))

    def test_intrinsic_alpha_and_opacity(self):
        Image.new("RGBA", (40, 20), (255, 0, 0, 128)).save(self.logo)
        for opacity, alpha in (("0", 0), ("50", 64), ("100", 128)):
            self.assertEqual(self.render(opacity=opacity).getchannel("A").getpixel((100, 50)), alpha)

    def test_rotation_direction_and_fit(self):
        logo = Image.new("RGBA", (40, 20), "red")
        ImageDraw.Draw(logo).rectangle((0, 0, 19, 19), fill="blue")
        logo.save(self.logo)
        rotated = self.render(rotation="90")
        self.assertEqual(rotated.getpixel((100, 44)), (0, 0, 255, 255))
        self.assertEqual(rotated.getpixel((100, 56)), (255, 0, 0, 255))
        for angle in ("-180", "45", "180"):
            for width in ("5", "100"):
                result = self.render(rotation=angle, size=width, position="bottom-right")
                bounds = result.getbbox()
                if bounds is None:
                    self.fail("Expected a visible watermark")
                x, y, right, bottom = bounds
                self.assertGreaterEqual(min(x, y), 3)
                self.assertAlmostEqual(right, 197, delta=1)
                self.assertAlmostEqual(bottom, 97, delta=1)

    def test_repeat_clips_edges_and_keeps_gap(self):
        tiled = self.render(repeat="true")
        self.assertEqual(tiled.getbbox(), (0, 0, 200, 100))
        self.assertEqual(tiled.getchannel("A").getpixel((122, 50)), 0)
        self.assertEqual(tiled.getchannel("A").getpixel((125, 50)), 255)
        for kind in ({}, {"text": "COPY"}):
            repeated = self.render(repeat="true", rotation="-30", **kind)
            single = self.render(rotation="-30", **kind)
            self.assertGreater(repeated.getchannel("A").histogram()[255],
                               single.getchannel("A").histogram()[255])
            self.assertIsNone(single.crop((0, 0, 50, 100)).getbbox())

    def test_exif_orientation_and_original_formats(self):
        for ext in ("jpg", "jpeg", "png", "webp"):
            self.source = self.root / f"photo.{ext}"
            exif = Image.Exif()
            exif[274] = 6
            Image.new("RGB", (200, 100), "white").save(self.source, exif=exif)
            result = self.render(position="top-left")
            self.assertEqual(result.size, (100, 200))
            pixel = result.getpixel((10, 7))
            if not isinstance(pixel, tuple):
                self.fail("Expected an RGBA pixel")
            self.assertLess(pixel[1], 40)
            with Image.open(self.output) as output:
                self.assertEqual(output.format, "JPEG" if ext == "jpg" else ext.upper())

    def test_rejects_animated_and_mislabeled_images(self):
        frames = [Image.new("RGB", (10, 10), color) for color in ("red", "blue")]
        frames[0].save(self.logo, save_all=True, append_images=frames[1:])
        with self.assertRaises(WatermarkError):
            self.render()
        frames[0].save(self.source, format="JPEG")
        with self.assertRaises(WatermarkError):
            self.render(text="COPY")

    def test_fractional_layout_for_pdf_units(self):
        settings = self.settings(position="bottom-right")
        canvas = (612.5, 792)
        mark = fitted_size(canvas, (2, 1), settings)
        self.assertEqual(mark, (122.5, 61.25))
        x, y = next(placements(canvas, mark, settings))
        self.assertAlmostEqual(x, 471.625)
        self.assertAlmostEqual(y, 712.375)
