"""Convert validated static images to a centered, one-image-per-page PDF."""

from math import isfinite
from pathlib import Path

from PIL import Image, ImageOps
from reportlab.lib.pagesizes import A4, letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from toolsku.core.constants import MAX_IMAGE_PIXELS
from toolsku.schemas.convert import ConvertError, ImagePdfSettings, MAX_TOTAL_PIXELS
from toolsku.services.compression.image import inspect_image
from toolsku.utils.image import FORMAT_BY_SUFFIX

POINTS_PER_PIXEL = 72 / 96
MARGINS = {"none": 0, "small": 5 * 72 / 25.4, "large": 10 * 72 / 25.4}
PAPER = {"a4": A4, "letter": letter}


def images_to_pdf(sources: tuple[Path, ...], output: Path, settings: ImagePdfSettings) -> None:
    if not sources or len(sources) != len(settings.rotations):
        raise ConvertError("Provide one rotation for each image.")
    dimensions = []
    for path in sources:
        image_format, width, height = inspect_image(path)
        if image_format != FORMAT_BY_SUFFIX.get(path.suffix.lower()):
            raise ConvertError("File contents do not match the image extension.")
        dimensions.append((width, height))
    if sum(width * height for width, height in dimensions) > MAX_TOTAL_PIXELS:
        raise ConvertError("The images exceed the 1 billion pixel job limit.")

    pdf = Canvas(str(output), pagesize=A4, pageCompression=1)
    for source, rotation in zip(sources, settings.rotations):
        try:
            with Image.open(source) as opened:
                width, height = opened.size
                if width < 1 or height < 1 or width * height > MAX_IMAGE_PIXELS:
                    raise ConvertError("Choose images up to 40 megapixels each.")
                if getattr(opened, "n_frames", 1) != 1:
                    raise ConvertError("Choose static images only.")
                image = ImageOps.exif_transpose(opened).convert("RGBA")
                if rotation:
                    image = image.rotate(-rotation, expand=True)
                white = Image.new("RGB", image.size, "white")
                white.paste(image, mask=image.getchannel("A"))
        except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
            raise ConvertError("Cannot read one of the selected images.") from exc

        width, height = image.size
        margin = MARGINS[settings.margin]
        if settings.page_size == "original":
            page_width, page_height = width * POINTS_PER_PIXEL + 2 * margin, height * POINTS_PER_PIXEL + 2 * margin
            if settings.orientation != "auto" and (settings.orientation == "landscape") != (page_width > page_height):
                page_width, page_height = page_height, page_width
        else:
            page_width, page_height = PAPER[settings.page_size]
            if settings.orientation == "auto":
                if (page_width > page_height) != (width > height):
                    page_width, page_height = page_height, page_width
            elif (settings.orientation == "landscape") != (page_width > page_height):
                page_width, page_height = page_height, page_width
        available_width, available_height = page_width - 2 * margin, page_height - 2 * margin
        scale = min(available_width / width, available_height / height)
        if not isfinite(scale) or scale <= 0:
            raise ConvertError("The selected margins do not fit the page.")
        draw_width, draw_height = width * scale, height * scale
        pdf.setPageSize((page_width, page_height))
        reader = ImageReader(white)
        pdf.drawImage(
            reader, (page_width - draw_width) / 2, (page_height - draw_height) / 2,
            width=draw_width, height=draw_height,
        )
        pdf.showPage()
        del reader, white, image
    pdf.save()
