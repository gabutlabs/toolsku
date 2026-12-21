from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PIL import Image
from pydantic import ValidationError

from toolsku.schemas.compression import PDFCompressionRequest, pdf_validation_error
from toolsku.services.compression.image import compress_image, inspect_image
from toolsku.services.compression.pdf import compress_pdf


class CompressionServiceTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))

    def test_pdf_validation_keeps_rejection_reasons(self):
        for option, value, reason in [
            ("unknown", None, "invalid_size_option"),
            ("custom", "1.5", "invalid_custom_size"),
            ("custom", "0", "custom_size_below_minimum"),
        ]:
            with self.subTest(reason=reason):
                with self.assertRaises(ValidationError) as error:
                    PDFCompressionRequest(size_option=option, custom_size_mb=value)
                self.assertEqual(pdf_validation_error(error.exception)[1], reason)

    def test_pdf_at_target_is_checked_and_copied_without_reencoding(self):
        source = self.root / "sample.pdf"
        source.write_bytes(b"%PDF-1.7\n")
        output = self.root / "result.pdf"
        with patch("toolsku.services.compression.pdf.shutil.which", return_value="qpdf"), \
             patch("toolsku.services.compression.pdf._run_command") as run:
            result = compress_pdf(source, output, source.stat().st_size)
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0], ["qpdf", "--check", str(source)])
        self.assertTrue(result.target_met)
        self.assertEqual(output.read_bytes(), source.read_bytes())

    def test_dimensions_from_real_image_headers(self):
        exif = Image.Exif()
        exif[274] = 1  # Orientation metadata forces an extended WebP header.
        for fmt, options in [
            ("jpeg", {}), ("jpeg", {"progressive": True}), ("png", {}),
            ("webp", {}), ("webp", {"lossless": True}), ("webp", {"exif": exif}),
        ]:
            with self.subTest(fmt=fmt, options=options):
                source = self.root / f"sample.{fmt}"
                Image.new("RGB", (640, 480), "blue").save(source, **options)
                self.assertEqual(inspect_image(source), (fmt, 640, 480))

    def test_larger_candidate_without_a_target_keeps_the_original(self):
        source = self.root / "sample.png"
        output = self.root / "result.png"
        Image.new("RGB", (8, 8), "blue").save(source)
        with patch("toolsku.services.compression.image._encode_image_magick") as encode:
            encode.side_effect = lambda *_: output.write_bytes(source.read_bytes() + b"extra")
            result = compress_image(source, output, None)
        self.assertIsNone(result.target_met)
        self.assertEqual(output.read_bytes(), source.read_bytes())

    def test_oversized_candidate_can_only_fall_back_to_the_same_format(self):
        source = self.root / "sample.png"
        Image.new("RGB", (8, 8), "blue").save(source)
        size = source.stat().st_size

        def oversized_candidate(source_path, output_path, output_format, target_bytes):
            output_path.write_bytes(bytes(size + 1))

        with patch("toolsku.services.compression.image._encode_image_magick", oversized_candidate):
            for fmt in ("png", "jpeg"):
                with self.subTest(fmt=fmt):
                    output = self.root / f"result.{fmt}"
                    result = compress_image(source, output, size, fmt)
                    self.assertEqual(result.output_format, fmt)
                    self.assertIs(result.target_met, fmt == "png")
                    self.assertEqual(result.output_size, output.stat().st_size)
                    if fmt == "png":
                        self.assertEqual(output.read_bytes(), source.read_bytes())
