from unittest import TestCase

from toolsku.schemas.watermark import (
    UnsupportedFormat,
    UploadInfo,
    UploadTooLarge,
    WatermarkError,
    validate_request_size,
    validate_watermark,
)

PDF = UploadInfo("sample.pdf", 20_000_000)
LOGO = UploadInfo("logo.png", 5_000_000)
TEXT = {"file": PDF, "kind": "text", "text": "COPY"}


def parse(**changes):
    return validate_watermark((TEXT | changes).items())


class WatermarkTests(TestCase):
    def test_upload_limits(self):
        validate_request_size(26_000_000)
        with self.assertRaises(UploadTooLarge):
            validate_request_size(26_000_001)
        for field, upload in (("file", PDF), ("logo", LOGO)):
            for size, error in ((0, WatermarkError), (upload.size + 1, UploadTooLarge)):
                with self.subTest(field=field, size=size), self.assertRaises(error):
                    fields = {"file": PDF, "kind": "logo", "logo": LOGO}
                    fields[field] = UploadInfo(upload.filename, size)
                    validate_watermark(fields.items())

    def test_multipart_fields(self):
        for extra in (("file", PDF), ("text", "other"), ("other", LOGO)):
            with self.assertRaises(WatermarkError):
                validate_watermark([*TEXT.items(), extra])
        for items in ([], [("file", "path")], [("file", PDF)], [("kind", "logo")]):
            with self.assertRaises(WatermarkError):
                validate_watermark(items)
        with self.assertRaises(UnsupportedFormat):
            parse(file=UploadInfo("image.svg", 1))
        with self.assertRaises(UnsupportedFormat):
            validate_watermark([("file", PDF), ("kind", "logo"), ("logo", UploadInfo("logo.pdf", 1))])

    def test_logo_payload(self):
        for suffix in ("webp", "PNG", "jpg", "jpeg"):
            settings = validate_watermark([
                ("file", UploadInfo("photo." + suffix, 1)), ("kind", "logo"),
                ("logo", LOGO), ("repeat", "true"), ("rotation", "-30"),
            ])
            self.assertTrue(settings.repeat)
            self.assertIsNone(settings.position)
            self.assertIsNone(settings.text)
            self.assertIsNone(settings.color)
            self.assertEqual(settings.rotation, -30)

    def test_text_defaults_and_boundaries(self):
        settings = parse(text=" COPY ")
        self.assertEqual(settings.text, "COPY")
        self.assertEqual(settings.color, "#000000")
        self.assertEqual(settings.position, "center")
        self.assertFalse(settings.repeat)
        self.assertEqual((settings.size, settings.opacity, settings.rotation), (30, 40, 0))
        for values in ((5, 0, -180), (100, 100, 180)):
            size, opacity, rotation = map(str, values)
            result = parse(size=size, opacity=opacity, rotation=rotation, text="x" * 120)
            self.assertEqual((result.size, result.opacity, result.rotation), values)

    def test_invalid_settings(self):
        for key, values in {
            "text": [" ", "a\nb", "a\r", "x" * 121],
            "kind": ["logo", "other"], "logo": [LOGO], "color": ["#123", "red"],
            "size": ["4", "101", "30.5"], "opacity": ["-1", "101", "1e1"],
            "rotation": ["-181", "181"], "repeat": ["yes"],
            "position": ["left"], "extra": ["value"],
        }.items():
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises(WatermarkError):
                    parse(**{key: value})
        with self.assertRaises(WatermarkError):
            parse(repeat="true", position="center")
        with self.assertRaises(WatermarkError):
            parse(kind="logo", logo=LOGO)

    def test_pdf_payload_and_page_bounds(self):
        self.assertEqual(parse().page_ranges, ())
        self.assertEqual(parse(pages="all").page_ranges, ())
        result = parse(pages="1,3-5", position="top-right", color="#224488")
        self.assertEqual(result.page_ranges, ((1, 1), (3, 5)))
        result.validate_page_count(5)
        self.assertEqual(parse(pages="3-5,1-3,2,5").page_ranges, ((1, 5),))
        for pages in ("6", "1-1000000000"):
            with self.assertRaises(WatermarkError):
                parse(pages=pages).validate_page_count(5)

    def test_invalid_pages(self):
        for value in ("", "0", "-1", "2-1", "1,", "1--3", "all,1", "1.2"):
            with self.subTest(value=value), self.assertRaises(WatermarkError):
                parse(pages=value)
        with self.assertRaises(WatermarkError):
            parse(file=LOGO, pages="all")
