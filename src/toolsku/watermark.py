"""Validation shared by watermark submission and document processing."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

MAX_SOURCE_BYTES = 20_000_000
MAX_LOGO_BYTES = 5_000_000
MAX_REQUEST_BYTES = 26_000_000
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
POSITIONS = {
    "top-left", "top-center", "top-right",
    "middle-left", "center", "middle-right",
    "bottom-left", "bottom-center", "bottom-right",
}


class WatermarkError(ValueError):
    """Invalid multipart fields or document settings."""


class UploadTooLarge(WatermarkError):
    """A byte limit was exceeded."""


class UnsupportedFormat(WatermarkError):
    """The file extension is unsupported for this field."""


@dataclass(frozen=True)
class UploadInfo:
    filename: str
    size: int


@dataclass(frozen=True)
class WatermarkSettings:
    kind: str
    text: str | None
    color: str | None
    size: int
    opacity: int
    rotation: int
    repeat: bool
    position: str | None
    page_ranges: tuple[tuple[int, int], ...]  # Empty means all pages.

    def validate_page_count(self, page_count: int) -> None:
        # _parse_pages sorts and merges ranges, so the last endpoint is the highest page.
        # For example, "3-5,1" becomes ((1, 1), (3, 5)), so [-1][1] gives 5.
        if page_count < 1 or (self.page_ranges and self.page_ranges[-1][1] > page_count):
            raise WatermarkError("Page selection exceeds the document length.")


def validate_request_size(size: int) -> None:
    """Check the running byte count, including multipart overhead."""
    if size > MAX_REQUEST_BYTES:
        raise UploadTooLarge("Request exceeds 26 MB.")


def validate_upload_size(field: str, size: int) -> None:
    limit = {"file": MAX_SOURCE_BYTES, "logo": MAX_LOGO_BYTES}[field]
    if size > limit:
        raise UploadTooLarge(f"The {field} exceeds {limit // 1_000_000} MB.")
    if size <= 0:
        raise WatermarkError(f"The {field} is empty.")


def _parse_pages(value: str) -> tuple[tuple[int, int], ...]:
    if value == "all":
        return ()

    # Keep intervals compact even when the last page is far beyond the document.
    intervals = []
    for item in value.split(","):
        # Accept a positive page number or range ("3", "3-5") without leading zeros.
        # Reject "0", "03" and "3-". Range order is checked separately below.
        if not re.fullmatch(r"[1-9][0-9]*(?:-[1-9][0-9]*)?", item):
            raise WatermarkError("Use page numbers or ranges such as 1,3-5.")
        first, _, last = item.partition("-")
        try:
            start, end = int(first), int(last or first)
        except ValueError:
            raise WatermarkError("Page number is too large.") from None
        if start > end:
            raise WatermarkError("Page ranges must be ascending.")
        intervals.append((start, end))

    merged: list[tuple[int, int]] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1] + 1:
            previous, previous_end = merged[-1]
            merged[-1] = previous, max(previous_end, end)
        else:
            merged.append((start, end))
    return tuple(merged)


def _integer(value: str, name: str, low: int, high: int) -> int:
    if re.fullmatch(r"-?[0-9]{1,3}", value) and low <= int(value) <= high:
        return int(value)
    raise WatermarkError(f"{name} must be between {low} and {high}.")


def validate_watermark(
    items: Iterable[tuple[str, str | UploadInfo]],
) -> WatermarkSettings:
    """Accept multipart entries before flattening so duplicate keys stay visible."""
    fields: dict[str, str] = {}
    uploads: dict[str, UploadInfo] = {}
    for key, value in items:
        if key in fields or key in uploads:
            raise WatermarkError("Duplicate field.")
        if key in {"file", "logo"}:
            if not isinstance(value, UploadInfo):
                raise WatermarkError("Expected a file upload.")
            validate_upload_size(key, value.size)
            uploads[key] = value
        elif isinstance(value, str):
            fields[key] = value
        else:
            raise WatermarkError("Unexpected file upload.")

    if "file" not in uploads:
        raise WatermarkError("Choose a source file.")
    is_pdf = Path(uploads["file"].filename).suffix.lower() == ".pdf"
    for key, upload in uploads.items():
        if key == "file" and is_pdf:
            continue
        if Path(upload.filename).suffix.lower() not in IMAGE_EXTENSIONS:
            raise UnsupportedFormat("Choose a supported image format.")

    kind = fields.pop("kind", None)
    text = color = None
    if kind == "text" and "logo" not in uploads:
        raw = fields.pop("text", "")
        text = raw.strip()
        if not 1 <= len(text) <= 120 or raw.splitlines() != [raw]:
            raise WatermarkError("Enter one line of 1 to 120 characters.")
        color = fields.pop("color", "#000000")
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise WatermarkError("Choose a color in #RRGGBB format.")
    elif kind != "logo" or "logo" not in uploads:
        raise WatermarkError("Choose either text or a logo.")

    repeat = fields.pop("repeat", "false")
    if repeat not in {"true", "false"}:
        raise WatermarkError("Repeat must be true or false.")
    position = None
    if repeat == "false":
        position = fields.pop("position", "center")
        if position not in POSITIONS:
            raise WatermarkError("Choose a valid position.")

    settings = WatermarkSettings(
        kind=kind,
        text=text,
        color=color,
        size=_integer(fields.pop("size", "30"), "Size", 5, 100),
        opacity=_integer(fields.pop("opacity", "40"), "Opacity", 0, 100),
        rotation=_integer(fields.pop("rotation", "0"), "Rotation", -180, 180),
        repeat=repeat == "true",
        position=position,
        page_ranges=_parse_pages(fields.pop("pages", "all")) if is_pdf else (),
    )
    if fields:
        raise WatermarkError("Unexpected field for these settings.")
    return settings
