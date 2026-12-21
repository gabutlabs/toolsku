"""Validation shared by watermark submission and document processing."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError, field_validator

from toolsku.utils.image import FORMAT_BY_SUFFIX

MAX_SOURCE_BYTES = 20_000_000
MAX_LOGO_BYTES = 5_000_000
MAX_REQUEST_BYTES = 26_000_000
Position = Literal[
    "top-left", "top-center", "top-right",
    "middle-left", "center", "middle-right",
    "bottom-left", "bottom-center", "bottom-right",
]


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


class WatermarkRequest(BaseModel):
    """Validate form fields in the order used for the first public error."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["text", "logo"]
    text: str | None = Field(default=None, min_length=1, max_length=120)
    color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    repeat: Literal["true", "false"] = "false"
    position: Position | None = None
    size: int = Field(default=30, ge=5, le=100)
    opacity: int = Field(default=40, ge=0, le=100)
    rotation: int = Field(default=0, ge=-180, le=180)
    pages: Annotated[tuple[tuple[int, int], ...], BeforeValidator(_parse_pages)] = ()

    @field_validator("text", mode="before")
    @classmethod
    def single_line(cls, value: str) -> str:
        if value.splitlines() != [value]:
            raise ValueError("Expected a single line.")
        return value.strip()

    @field_validator("size", "opacity", "rotation", mode="before")
    @classmethod
    def whole_number(cls, value: str) -> int:
        # Preserve the multipart syntax. Pydantic would also accept "10.0".
        if not re.fullmatch(r"-?[0-9]{1,3}", value):
            raise ValueError("Expected up to three digits.")
        return int(value)


_FIELD_ERRORS = {
    "kind": "Choose either text or a logo.",
    "text": "Enter one line of 1 to 120 characters.",
    "color": "Choose a color in #RRGGBB format.",
    "repeat": "Repeat must be true or false.",
    "position": "Choose a valid position.",
    "size": "Size must be between 5 and 100.",
    "opacity": "Opacity must be between 0 and 100.",
    "rotation": "Rotation must be between -180 and 180.",
}
_UNEXPECTED = "Unexpected field for these settings."


def _validation_message(exc: ValidationError) -> str:
    """Expose only the established message, never the submitted values."""
    error = exc.errors(include_input=False)[0]
    cause = error.get("ctx", {}).get("error")
    if isinstance(cause, WatermarkError):
        return str(cause)
    return _FIELD_ERRORS.get(str(error["loc"][0]), _UNEXPECTED)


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
        if Path(upload.filename).suffix.lower() not in FORMAT_BY_SUFFIX:
            raise UnsupportedFormat("Choose a supported image format.")

    has_logo = "logo" in uploads
    if has_logo != (fields.get("kind") == "logo"):
        raise WatermarkError(_FIELD_ERRORS["kind"])

    # Inactive controls count as unexpected fields. Report them only after
    # checking the active controls, even if their submitted values are invalid.
    inactive = set()
    if has_logo:
        inactive.update(("text", "color"))
    else:
        fields.setdefault("text", "")
        fields.setdefault("color", "#000000")
    if fields.get("repeat") == "true":
        inactive.add("position")
    else:
        fields.setdefault("position", "center")
    if not is_pdf:
        inactive.add("pages")

    active = {key: value for key, value in fields.items() if key not in inactive}
    try:
        request = WatermarkRequest.model_validate(active)
    except ValidationError as exc:
        raise WatermarkError(_validation_message(exc)) from None
    if inactive.intersection(fields):
        raise WatermarkError(_UNEXPECTED)

    return WatermarkSettings(
        kind=request.kind,
        text=request.text,
        color=request.color,
        size=request.size,
        opacity=request.opacity,
        rotation=request.rotation,
        repeat=request.repeat == "true",
        position=request.position,
        page_ranges=request.pages,
    )
