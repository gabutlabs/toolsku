"""Compression settings, job state and processing results."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field, ValidationError, ValidationInfo, model_validator
from pydantic_core import PydanticCustomError

MAX_UPLOAD_BYTES = 50_000_000


@dataclass(frozen=True)
class CompressionOutcome:
    output_size: int
    target_met: bool | None
    message: str
    output_format: str = "pdf"


@dataclass
class CompressionJob:
    id: str
    filename: str
    directory: Path
    source_path: Path
    output_path: Path
    original_size: int
    target_mb: int | None
    kind: Literal["pdf", "image"] = "pdf"
    target_kb: int | None = None
    status: str = "queued"
    output_size: int | None = None
    target_met: bool | None = None
    output_format: str = "pdf"
    message: str = "Waiting in the queue."

    @property
    def target_bytes(self) -> int | None:
        if self.target_kb is not None:
            return self.target_kb * 1_000
        if self.target_mb is not None:
            return self.target_mb * 1_000_000
        return None

    def public_data(self) -> dict[str, object]:
        return {
            "id": self.id,
            "status": self.status,
            "filename": self.filename,
            "kind": self.kind,
            "original_size": self.original_size,
            "output_size": self.output_size,
            "target_mb": self.target_mb,
            "target_kb": self.target_kb,
            "target_met": self.target_met,
            "output_format": self.output_format,
            "message": self.message,
            "download_url": (
                f"/api/{'image-jobs' if self.kind == 'image' else 'jobs'}/{self.id}/download"
                if self.status == "completed" and self.output_path.is_file()
                else None
            ),
        }


def _custom_size(value: object, info: ValidationInfo) -> int | None:
    # size_option is validated first. Presets ignore stale custom form values.
    if info.data.get("size_option") != "custom":
        return None
    if not isinstance(value, str) or re.fullmatch(r"[0-9]+", value) is None:
        raise ValueError("Expected whole-number digits.")
    return int(value)


def _pdf_custom_size(value: object, info: ValidationInfo) -> int | None:
    if value is None or value == "":
        return None
    return _custom_size(value, info)


class PDFCompressionRequest(BaseModel):
    size_option: Literal["recommended", "1", "2", "custom"] = "recommended"
    custom_size_mb: Annotated[int | None, Field(ge=1), BeforeValidator(_pdf_custom_size)] = Field(
        default=None, validate_default=True
    )
    custom_size_kb: Annotated[
        int | None, Field(ge=1, le=MAX_UPLOAD_BYTES // 1_000), BeforeValidator(_pdf_custom_size)
    ] = Field(default=None, validate_default=True)

    @model_validator(mode="before")
    @classmethod
    def validate_custom_unit(cls, data: object) -> object:
        if isinstance(data, dict) and data.get("size_option") == "custom":
            has_mb = data.get("custom_size_mb") not in (None, "")
            has_kb = data.get("custom_size_kb") not in (None, "")
            if has_mb and has_kb:
                raise PydanticCustomError("custom_size_conflict", "Choose exactly one custom size in KB or MB.")
            if not has_mb and not has_kb:
                raise PydanticCustomError("invalid_custom_size", "Enter a whole-number target.")
        return data

    @property
    def target_mb(self) -> int | None:
        if self.size_option in {"1", "2"}:
            return int(self.size_option)
        return self.custom_size_mb


class ImageCompressionRequest(BaseModel):
    size_option: Literal["recommended", "custom"] = "recommended"
    custom_size_kb: Annotated[
        int | None, Field(ge=10, le=MAX_UPLOAD_BYTES // 1_000), BeforeValidator(_custom_size)
    ] = Field(default=None, validate_default=True)
    output_format: Literal["source", "jpeg", "png", "webp"] = "source"


def pdf_validation_error(exc: ValidationError) -> tuple[str, str]:
    """Return the original client message and log reason for the first invalid field."""
    error = exc.errors(include_input=False)[0]
    if error["loc"] == ("size_option",):
        return "Choose a valid compression target.", "invalid_size_option"
    if error["type"] == "custom_size_conflict":
        return "Choose exactly one custom size in KB or MB.", "custom_size_conflict"
    if error["loc"] == ("custom_size_kb",):
        if error["type"] in {"greater_than_equal", "less_than_equal"}:
            return "Choose a size limit from 1 to 50,000 KB.", "invalid_custom_size_range"
        return "Enter a whole-number target in KB.", "invalid_custom_size"
    if error["type"] == "greater_than_equal":
        return "The target must be at least 1 MB.", "custom_size_below_minimum"
    return "Enter a whole-number target in megabytes, such as 3.", "invalid_custom_size"


def image_validation_error(exc: ValidationError) -> str:
    error = exc.errors(include_input=False)[0]
    if error["loc"] == ("output_format",):
        return "Choose JPEG, PNG, or WebP as the output format."
    if error["type"] in {"greater_than_equal", "less_than_equal"}:
        return "Choose a size limit from 10 to 50,000 KB."
    return "Enter a whole-number image size limit in KB."
