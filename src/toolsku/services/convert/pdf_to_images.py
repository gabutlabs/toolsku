"""Render selected PDF pages with bounded, isolated Ghostscript processes."""

from __future__ import annotations

import math
import os
import resource
import shutil
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from toolsku.core.constants import COMMAND_TIMEOUT_SECONDS, MAX_IMAGE_PIXELS
from toolsku.schemas.convert import ConvertError, MAX_TOTAL_PIXELS, PdfImageSettings

MAX_UPLOAD_BYTES = 50_000_000
MAX_OUTPUT_BYTES = 200_000_000
MAX_TEMP_BYTES = 300_000_000
ZIP_METADATA_RESERVE = 16_384
DPI = {"standard": 150, "high": 300}
DEVICE = {"jpg": "jpeg", "png": "png16m"}


def _page_pixels(page, dpi: int) -> int:
    media, crop = page.mediabox, page.cropbox
    left, bottom = max(float(media.left), float(crop.left)), max(float(media.bottom), float(crop.bottom))
    right, top = min(float(media.right), float(crop.right)), min(float(media.top), float(crop.top))
    width, height = right - left, top - bottom
    user_unit = float(page.get("/UserUnit", 1))
    rotation = int(page.rotation) % 360
    if width <= 0 or height <= 0 or not math.isfinite(width + height + user_unit) or user_unit <= 0:
        raise ConvertError("PDF page bounds are invalid.")
    if rotation not in (0, 90, 180, 270):
        raise ConvertError("PDF page rotation is invalid.")
    scaled_width, scaled_height = width * user_unit * dpi / 72, height * user_unit * dpi / 72
    if not math.isfinite(scaled_width + scaled_height) or scaled_width <= 0 or scaled_height <= 0:
        raise ConvertError("PDF page bounds are invalid.")
    return math.ceil(scaled_width) * math.ceil(scaled_height)


def _selected_pages(source: Path, settings: PdfImageSettings, deadline: float) -> list[int]:
    if not source.is_file() or source.stat().st_size <= 0:
        raise ConvertError("Cannot read the selected PDF.")
    if source.stat().st_size > MAX_UPLOAD_BYTES:
        raise ConvertError("The PDF exceeds the 50 MB limit.")
    try:
        with source.open("rb") as stream:
            if stream.read(5) != b"%PDF-":
                raise ConvertError("Choose a valid PDF.")
            stream.seek(0)
            reader = PdfReader(stream, strict=True)
            if reader.is_encrypted:
                raise ConvertError("Encrypted PDFs are not supported.")
            page_count = len(reader.pages)
            if page_count < 1:
                raise ConvertError("Choose a PDF with at least one page.")
            if not settings.pages and page_count > 100:
                raise ConvertError("Choose up to 100 pages.")
            selected = list(settings.pages) if settings.pages else list(range(1, page_count + 1))
            if len(selected) > 100 or any(number < 1 or number > page_count for number in selected):
                raise ConvertError("Choose up to 100 pages within the PDF.")
            dpi = DPI[settings.quality]
            total = 0
            for number in selected:
                if time.monotonic() >= deadline:
                    raise ConvertError("PDF conversion took too long.")
                pixels = _page_pixels(reader.pages[number - 1], dpi)
                if pixels > MAX_IMAGE_PIXELS:
                    raise ConvertError("A selected page exceeds the 40 megapixel limit at this quality.")
                total += pixels
                if total > MAX_TOTAL_PIXELS:
                    raise ConvertError("Selected pages exceed the 1 billion pixel job limit.")
            if time.monotonic() >= deadline:
                raise ConvertError("PDF conversion took too long.")
            return selected
    except ConvertError:
        raise
    except (PyPdfError, OSError, ValueError, TypeError, OverflowError, KeyError) as exc:
        raise ConvertError("Cannot process this PDF.") from exc


def _render_page(
    gs: str, source: Path, target: Path, page: int, dpi: int, fmt: str, deadline: float, byte_limit: int
) -> None:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise ConvertError("PDF conversion took too long.")
    command = [
        gs, "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-dNOPROMPT", "-dUseCropBox",
        f"-sDEVICE={DEVICE[fmt]}", f"-r{dpi}", f"-dFirstPage={page}", f"-dLastPage={page}",
        f"-sOutputFile={target}", str(source),
    ]
    try:
        result = subprocess.run(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=remaining, check=False,
            preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (byte_limit, byte_limit)),
        )
    except subprocess.TimeoutExpired as exc:
        raise ConvertError("PDF conversion took too long.") from exc
    except OSError as exc:
        raise ConvertError("The PDF renderer could not start.") from exc
    if result.returncode or not target.is_file() or target.stat().st_size <= 0:
        raise ConvertError("The PDF renderer could not produce the selected page.")


def pdf_to_images(source: Path, output_directory: Path, settings: PdfImageSettings) -> Path:
    """Write a generated page image or ZIP; remove owned partials on failure."""
    if not output_directory.is_dir():
        raise ConvertError("Private output directory is unavailable.")
    deadline = time.monotonic() + COMMAND_TIMEOUT_SECONDS
    selected = _selected_pages(source, settings, deadline)
    if time.monotonic() >= deadline:
        raise ConvertError("PDF conversion took too long.")
    gs = shutil.which("gs")
    if gs is None:
        raise ConvertError("The PDF renderer is unavailable.")
    dpi = DPI[settings.quality]
    suffix = "jpg" if settings.format == "jpg" else "png"
    output = output_directory / (f"page-{selected[0]:04d}.{suffix}" if len(selected) == 1 else "pages.zip")
    if output.exists():
        raise ConvertError("Output path already exists.")
    with tempfile.TemporaryDirectory(prefix="toolsku-pdf-render-", dir=output.parent) as temp_name:
        work = Path(temp_name)
        private_source = work / "source.pdf"
        shutil.copyfile(source, private_source)
        if time.monotonic() >= deadline:
            raise ConvertError("PDF conversion took too long.")
        if private_source.stat().st_size > MAX_UPLOAD_BYTES:
            raise ConvertError("The PDF exceeds the 50 MB limit.")
        staging = work / (f"page-{selected[0]:04d}.{suffix}" if len(selected) == 1 else "pages.zip")
        try:
            if len(selected) == 1:
                page_path = work / staging.name
                byte_limit = min(MAX_OUTPUT_BYTES, MAX_TEMP_BYTES - private_source.stat().st_size)
                _render_page(gs, private_source, page_path, selected[0], dpi, settings.format, deadline, byte_limit)
                if page_path.stat().st_size > MAX_OUTPUT_BYTES or page_path.stat().st_size + private_source.stat().st_size > MAX_TEMP_BYTES:
                    raise ConvertError("Converted output exceeds the size limit.")
                os.replace(page_path, staging)
            else:
                with zipfile.ZipFile(staging, "x", compression=zipfile.ZIP_STORED) as archive:
                    for number in selected:
                        if time.monotonic() >= deadline:
                            raise ConvertError("PDF conversion took too long.")
                        reserved = ZIP_METADATA_RESERVE * len(selected)
                        existing = staging.stat().st_size
                        byte_limit = min(
                            MAX_OUTPUT_BYTES - existing - reserved,
                            (MAX_TEMP_BYTES - private_source.stat().st_size - existing - reserved) // 2,
                        )
                        if byte_limit <= 0:
                            raise ConvertError("Converted output exceeds the size limit.")
                        page_path = work / f"render-{number}.{suffix}"
                        _render_page(gs, private_source, page_path, number, dpi, settings.format, deadline, byte_limit)
                        if page_path.stat().st_size + existing + private_source.stat().st_size + reserved > MAX_TEMP_BYTES:
                            raise ConvertError("Temporary conversion files exceed the size limit.")
                        copied = 0
                        with page_path.open("rb") as rendered:
                            with archive.open(f"page-{number:04d}.{suffix}", "w") as entry:
                                while chunk := rendered.read(64 * 1024):
                                    if time.monotonic() >= deadline:
                                        raise ConvertError("PDF conversion took too long.")
                                    if (existing + copied + len(chunk) + reserved > MAX_OUTPUT_BYTES
                                            or existing + copied + page_path.stat().st_size + len(chunk)
                                            + private_source.stat().st_size + reserved > MAX_TEMP_BYTES):
                                        raise ConvertError("Converted output exceeds the size limit.")
                                    entry.write(chunk)
                                    copied += len(chunk)
                        page_path.unlink()
                        if staging.stat().st_size + reserved > MAX_OUTPUT_BYTES or staging.stat().st_size + private_source.stat().st_size + reserved > MAX_TEMP_BYTES:
                            raise ConvertError("Converted output exceeds the size limit.")
            if time.monotonic() >= deadline:
                raise ConvertError("PDF conversion took too long.")
            os.link(staging, output)
            staging.unlink()
        except BaseException:
            staging.unlink(missing_ok=True)
            raise
    return output
