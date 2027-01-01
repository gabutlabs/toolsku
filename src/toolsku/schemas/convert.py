"""Request limits and image-to-PDF options for file conversion."""

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from toolsku.utils.image import FORMAT_BY_SUFFIX

MAX_FILES = 30
MAX_UPLOAD_BYTES = 50_000_000
MAX_REQUEST_BYTES = 51_000_000
MAX_TOTAL_PIXELS = 1_000_000_000
MAX_PAGE_EXPRESSION_CHARS = 4096
MAX_PAGE_NUMBER_DIGITS = 10


class ConvertError(ValueError):
    """Invalid conversion input or options."""


class ConvertUploadTooLarge(ConvertError):
    """A conversion upload limit was exceeded."""


@dataclass(frozen=True)
class UploadInfo:
    filename: str
    size: int


@dataclass(frozen=True)
class ImagePdfSettings:
    rotations: tuple[int, ...]
    page_size: str = "original"
    orientation: str = "auto"
    margin: str = "none"


@dataclass(frozen=True)
class PdfImageSettings:
    pages: tuple[int, ...]
    format: str = "jpg"
    quality: str = "standard"


def _parse_pdf_pages(value: str) -> tuple[int, ...]:
    if value == "all":
        return ()
    if len(value) > MAX_PAGE_EXPRESSION_CHARS:
        raise ConvertError("Page selection is too long.")
    intervals: list[tuple[int, int]] = []
    for item in value.split(","):
        if not re.fullmatch(r"[1-9][0-9]*(?:-[1-9][0-9]*)?", item):
            raise ConvertError("Use positive page numbers or ranges such as 1,3-5.")
        start_text, separator, end_text = item.partition("-")
        if len(start_text) > MAX_PAGE_NUMBER_DIGITS or (separator and len(end_text) > MAX_PAGE_NUMBER_DIGITS):
            raise ConvertError("Page number is too large.")
        start, end = int(start_text), int(end_text if separator else start_text)
        if start > end:
            raise ConvertError("Page ranges must be ascending.")
        intervals.append((start, end))

    pages: list[int] = []
    for start, end in sorted(intervals):
        if pages and start <= pages[-1] + 1:
            start = pages[-1] + 1
        count = end - start + 1
        if len(pages) + count > 100:
            raise ConvertError("Choose up to 100 pages.")
        pages.extend(range(start, end + 1))
    return tuple(pages)


def validate_pdf_request(
    items: Iterable[tuple[str, str | UploadInfo]],
) -> tuple[UploadInfo, PdfImageSettings]:
    file: UploadInfo | None = None
    fields: dict[str, str] = {}
    for key, value in items:
        if key == "files":
            if file is not None:
                raise ConvertError("Choose one PDF file.")
            if not isinstance(value, UploadInfo) or Path(value.filename).suffix.lower() != ".pdf":
                raise ConvertError("Choose one PDF file.")
            if value.size <= 0:
                raise ConvertError("Selected file cannot be empty.")
            file = value
        elif isinstance(value, str):
            if key in fields:
                raise ConvertError("Duplicate field.")
            fields[key] = value
        else:
            raise ConvertError("Unexpected file upload.")
    if file is None:
        raise ConvertError("Choose one PDF file.")
    if file.size > MAX_UPLOAD_BYTES:
        raise ConvertUploadTooLarge("The PDF exceeds the 50 MB limit.")
    if set(fields) - {"pages", "format", "quality"}:
        raise ConvertError("Unexpected field for PDF conversion.")
    pages = _parse_pdf_pages(fields.get("pages", "all"))
    output_format = fields.get("format", "jpg")
    quality = fields.get("quality", "standard")
    if output_format not in {"jpg", "png"}:
        raise ConvertError("Choose JPG or PNG output.")
    if quality not in {"standard", "high"}:
        raise ConvertError("Choose Standard or High quality.")
    return file, PdfImageSettings(pages, output_format, quality)


def validate_request_size(size: int) -> None:
    if size > MAX_REQUEST_BYTES:
        raise ConvertUploadTooLarge("Request exceeds the 51 MB limit.")


def validate_image_pdf_request(
    items: Iterable[tuple[str, str | UploadInfo]],
) -> tuple[tuple[UploadInfo, ...], ImagePdfSettings]:
    files: list[UploadInfo] = []
    fields: dict[str, str] = {}
    for key, value in items:
        if key == "files":
            if not isinstance(value, UploadInfo):
                raise ConvertError("Expected an image file upload.")
            suffix = Path(value.filename).suffix.lower()
            if suffix not in FORMAT_BY_SUFFIX:
                raise ConvertError("Choose JPG, PNG or WebP images.")
            if value.size <= 0:
                raise ConvertError("Selected files cannot be empty.")
            files.append(value)
        elif isinstance(value, str):
            if key in fields:
                raise ConvertError("Duplicate field.")
            fields[key] = value
        else:
            raise ConvertError("Unexpected file upload.")

    if not files or len(files) > MAX_FILES:
        raise ConvertError("Choose between 1 and 30 images.")
    if sum(file.size for file in files) > MAX_UPLOAD_BYTES:
        raise ConvertUploadTooLarge("Combined images exceed the 50 MB limit.")
    if set(fields) - {"rotations", "page_size", "orientation", "margin"}:
        raise ConvertError("Unexpected field for image conversion.")

    try:
        rotations = json.loads(fields.get("rotations", "[]"))
    except (TypeError, json.JSONDecodeError, RecursionError):
        raise ConvertError("Rotations must be a JSON array.") from None
    if not isinstance(rotations, list) or any(type(value) is not int or value not in (0, 90, 180, 270) for value in rotations):
        raise ConvertError("Rotations must be 0, 90, 180 or 270 degrees.")
    if "rotations" in fields and len(rotations) != len(files):
        raise ConvertError("Provide one rotation for each image.")
    rotations = tuple(rotations) if "rotations" in fields else (0,) * len(files)

    page_size = fields.get("page_size", "original")
    orientation = fields.get("orientation", "auto")
    margin = fields.get("margin", "none")
    if page_size not in {"original", "a4", "letter"}:
        raise ConvertError("Choose Original, A4 or Letter page size.")
    if orientation not in {"auto", "portrait", "landscape"}:
        raise ConvertError("Choose Auto, Portrait or Landscape orientation.")
    if margin not in {"none", "small", "large"}:
        raise ConvertError("Choose None, Small or Large margins.")
    return tuple(files), ImagePdfSettings(rotations, page_size, orientation, margin)
