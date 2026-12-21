"""Stamp selected PDF pages without changing their contents into bitmaps."""

from io import BytesIO
from math import isfinite
from pathlib import Path

from pypdf import PageObject, PdfReader, PdfWriter
from pypdf.errors import PyPdfError
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from toolsku.schemas.watermark import WatermarkError, WatermarkSettings
from toolsku.services.watermark.image import render_mark
from toolsku.services.watermark.layout import fitted_size, placements, rotated_size


def _geometry(page: PageObject) -> tuple[tuple[float, float], tuple]:
    """Map the visible bottom-left origin back into the original PDF coordinates."""
    media, crop = page.mediabox, page.cropbox
    left = float(max(media.left, crop.left))
    bottom = float(max(media.bottom, crop.bottom))
    right = float(min(media.right, crop.right))
    top = float(min(media.top, crop.top))
    width, height = right - left, top - bottom
    if not (0 < width and 0 < height and isfinite(width + height)):
        raise WatermarkError("Invalid PDF page bounds.")

    # Undo the viewer's clockwise /Rotate without moving annotations or page boxes.
    match page.rotation % 360:
        case 0:
            return (width, height), (1, 0, 0, 1, left, bottom)
        case 90:
            return (height, width), (0, 1, -1, 0, right, bottom)
        case 180:
            return (width, height), (-1, 0, 0, -1, right, top)
        case 270:
            return (height, width), (0, -1, 1, 0, left, top)
        case _:
            raise WatermarkError("Invalid PDF page rotation.")


def _overlay(
    size: tuple[float, float], image: ImageReader, settings: WatermarkSettings
) -> PageObject:
    stream = BytesIO()
    canvas = Canvas(stream, pagesize=size, pageCompression=1)
    w, h = fitted_size(size, image.getSize(), settings)
    bounds = rotated_size((w, h), settings.rotation)
    # Reuse one image resource across the grid, including its transparency mask.
    canvas.beginForm("mark", 0, 0, w, h)
    canvas.drawImage(image, 0, 0, width=w, height=h, mask="auto")
    canvas.endForm()
    for x, y in placements(size, bounds, settings):
        canvas.saveState()
        canvas.translate(x + bounds[0] / 2, size[1] - y - bounds[1] / 2)
        canvas.rotate(-settings.rotation)
        canvas.translate(-w / 2, -h / 2)
        canvas.doForm("mark")
        canvas.restoreState()
    canvas.showPage()
    canvas.save()
    return PdfReader(stream).pages[0]


def watermark_pdf(
    source: Path,
    output: Path,
    settings: WatermarkSettings,
    logo: Path | None = None,
) -> None:
    try:
        with source.open("rb") as stream:
            if stream.read(5) != b"%PDF-":
                raise WatermarkError("Choose a valid PDF.")
            stream.seek(0)
            reader = PdfReader(stream)
            if reader.is_encrypted:
                raise WatermarkError("Encrypted PDFs are not supported.")
            count = len(reader.pages)
            settings.validate_page_count(count)

            writer = PdfWriter(clone_from=reader)
            image = ImageReader(render_mark(None, settings, logo))
            overlays = {}
            for start, end in settings.page_ranges or ((1, count),):
                for index in range(start - 1, end):
                    page = writer.pages[index]
                    size, transform = _geometry(page)
                    if size not in overlays:
                        overlays[size] = _overlay(size, image, settings)
                    page.merge_transformed_page(overlays[size], transform)
            writer.write(str(output))
    except PyPdfError as exc:
        raise WatermarkError("Cannot process this PDF.") from exc
