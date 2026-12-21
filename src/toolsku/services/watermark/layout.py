"""Watermark geometry in display coordinates, measured from the top left."""

from collections.abc import Iterator
from math import ceil, cos, radians, sin

from toolsku.schemas.watermark import WatermarkSettings


def rotated_size(mark: tuple[float, float], rotation: int) -> tuple[float, float]:
    mark_width, mark_height = mark
    angle = radians(rotation)
    c, s = abs(cos(angle)), abs(sin(angle))
    rotated_width = mark_width * c + mark_height * s
    rotated_height = mark_width * s + mark_height * c
    return rotated_width, rotated_height


def fitted_size(
    canvas: tuple[float, float],
    mark: tuple[float, float],
    settings: WatermarkSettings,
) -> tuple[float, float]:
    """Return the unrotated size that fits the requested bounds after rotation."""
    width, height = canvas
    mark_width, mark_height = mark
    rotated_width, rotated_height = rotated_size(mark, settings.rotation)
    margin = 0 if settings.repeat else 0.03 * min(canvas)
    scale = min(
        min(width * settings.size / 100, width - 2 * margin) / rotated_width,
        (height - 2 * margin) / rotated_height,
    )
    return mark_width * scale, mark_height * scale


def placements(
    canvas: tuple[float, float],
    rotated_mark: tuple[float, float],
    settings: WatermarkSettings,
) -> Iterator[tuple[float, float]]:
    """Yield top-left corners for a single mark or a centered grid."""
    width, height = canvas
    w, h = rotated_mark
    x, y = (width - w) / 2, (height - h) / 2
    if not settings.repeat:
        margin = 0.03 * min(canvas)
        position = settings.position or "center"
        if position.endswith("left"):
            x = margin
        elif position.endswith("right"):
            x = width - w - margin
        if position.startswith("top"):
            y = margin
        elif position.startswith("bottom"):
            y = height - h - margin
        yield x, y
        return

    gap = 0.05 * min(canvas)
    dx, dy = w + gap, h + gap
    columns = ceil((x + w) / dx) - 1
    rows = ceil((y + h) / dy) - 1
    for row in range(-rows, rows + 1):
        for column in range(-columns, columns + 1):
            yield x + column * dx, y + row * dy
