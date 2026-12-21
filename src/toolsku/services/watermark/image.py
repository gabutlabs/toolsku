"""Render static watermark images in their displayed orientation."""

from math import ceil
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from toolsku.core.constants import MAX_IMAGE_PIXELS
from toolsku.schemas.watermark import UnsupportedFormat, WatermarkError, WatermarkSettings
from toolsku.services.watermark.layout import fitted_size, placements
from toolsku.utils.image import FORMAT_BY_SUFFIX


def _read_image(path: Path) -> Image.Image:
    expected = FORMAT_BY_SUFFIX.get(path.suffix.lower())
    if not expected:
        raise UnsupportedFormat("Unsupported image extension.")
    try:
        with Image.open(path, formats=[expected.upper()]) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise WatermarkError("Choose an image up to 40 megapixels.")
            if getattr(image, "n_frames", 1) != 1:
                raise WatermarkError("Choose a static image.")
            ImageOps.exif_transpose(image, in_place=True)
            return image.convert("RGBA")
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise WatermarkError("Cannot read the selected image.") from exc


def _text_mask(text: str) -> Image.Image:
    # Resample only the mask so edge smoothing cannot shift the chosen color.
    font = ImageFont.load_default(size=128)
    left, top, right, bottom = font.getbbox(text)
    mask = Image.new("L", (ceil(right - left), ceil(bottom - top)))
    ImageDraw.Draw(mask).text((-left, -top), text, font=font, fill=255)
    bounds = mask.getbbox()
    if not bounds:
        raise WatermarkError("Choose visible watermark text.")
    return mask.crop(bounds)


def render_mark(
    canvas_size: tuple[int, int] | None,
    settings: WatermarkSettings,
    logo: Path | None,
) -> Image.Image:
    """Prepare one tile to reuse across all positions."""
    if settings.kind == "logo":
        if logo is None:
            raise WatermarkError("Choose a logo.")
        mark = _read_image(logo)
    else:
        mark = _text_mask(settings.text or "")

    # PDF applies its own scale and rotation in page coordinates.
    if canvas_size is not None:
        width, height = fitted_size(canvas_size, mark.size, settings)
        mark = mark.resize((max(1, round(width)), max(1, round(height))), Image.Resampling.LANCZOS)
        # Pillow uses counterclockwise angles. The API uses clockwise angles.
        mark = mark.rotate(-settings.rotation, Image.Resampling.BICUBIC, expand=True)
        if not settings.repeat:
            inset = round(min(canvas_size) * 0.03)
            mark.thumbnail((canvas_size[0] - 2 * inset, canvas_size[1] - 2 * inset))

    if settings.kind == "text":
        colored = Image.new("RGBA", mark.size, settings.color)
        colored.putalpha(mark)
        mark = colored

    if settings.opacity < 100:
        alpha = mark.getchannel("A").point(lambda a: a * settings.opacity / 100)
        mark.putalpha(alpha)
    return mark


def watermark_image(
    source: Path,
    output: Path,
    settings: WatermarkSettings,
    logo: Path | None = None,
) -> None:
    canvas = _read_image(source)
    mark = render_mark(canvas.size, settings, logo)
    for x, y in placements(canvas.size, mark.size, settings):
        canvas.alpha_composite(mark, (round(x), round(y)))

    image_format = FORMAT_BY_SUFFIX[source.suffix.lower()].upper()
    if image_format == "JPEG":
        canvas = canvas.convert("RGB")
    canvas.save(output, format=image_format, quality=95, lossless=True)
