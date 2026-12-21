from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import BinaryIO

from toolsku.core.constants import COMMAND_TIMEOUT_SECONDS, MAX_IMAGE_PIXELS
from toolsku.schemas.compression import CompressionOutcome
from toolsku.services.compression import CompressionError
from toolsku.utils.image import image_format_from_header


class ImageTooLargeError(CompressionError):
    """An image exceeds the decoded-pixel limit."""


def inspect_image(source_path: Path) -> tuple[str, int, int]:
    """Read the format, width and height from the file header before decoding pixels."""
    with source_path.open("rb") as source:
        # The first 12 bytes cover all supported signatures. Each reader then
        # seeks to the position where its format stores the image dimensions.
        image_format = image_format_from_header(source.read(12))
        if image_format == "jpeg":
            dimensions = _jpeg_dimensions(source)
        elif image_format == "png":
            dimensions = _png_dimensions(source)
        elif image_format == "webp":
            dimensions = _webp_dimensions(source)
        else:
            raise CompressionError("Choose a static JPG, PNG, or WebP image.")

    if dimensions is None:
        raise CompressionError("This image is damaged or has an unsupported format.")
    width, height = dimensions
    if width < 1 or height < 1:
        raise CompressionError("This image is damaged or has an unsupported format.")
    if width * height > MAX_IMAGE_PIXELS:
        raise ImageTooLargeError("This image is too large to process. Choose one up to 40 megapixels.")
    return image_format, width, height


def _jpeg_dimensions(source: BinaryIO) -> tuple[int, int] | None:
    """Scan JPEG segments for a Start of Frame marker and return (width, height)."""
    # Skip FF D8 (Start of Image). Metadata can move the frame header, so
    # we look for its marker code, e.g. C0 for baseline or C2 for progressive.
    source.seek(2)
    start_of_frame = {
        0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
        0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF,
    }
    while marker := source.read(1):
        # FF introduces a marker. Skip any extra FF padding before its code.
        if marker != b"\xff":
            continue
        while (marker := source.read(1)) == b"\xff":
            pass
        if not marker:
            return None
        marker_code = marker[0]
        # A stuffed zero and standalone markers have no segment length to read.
        if marker_code in {0x00, 0xD8, 0xD9, 0x01, *range(0xD0, 0xD8)}:
            continue
        length_bytes = source.read(2)
        if len(length_bytes) != 2:
            return None
        segment_length = int.from_bytes(length_bytes, "big")
        if segment_length < 2:
            return None
        if marker_code in start_of_frame:
            # The first five bytes are precision, height (2 bytes), then width (2).
            # Example: 08 01 E0 02 80 means 8-bit samples, 480 high and 640 wide.
            frame = source.read(5)
            if len(frame) != 5:
                return None
            height = int.from_bytes(frame[1:3], "big")
            width = int.from_bytes(frame[3:5], "big")
            return width, height
        # The length includes its own two bytes, which we already read.
        source.seek(segment_length - 2, 1)
    return None


def _png_dimensions(source: BinaryIO) -> tuple[int, int] | None:
    """Read the width and height from the PNG image header (IHDR)."""
    # Skip the 8-byte signature, 4-byte chunk length and 4-byte name "IHDR".
    source.seek(16)
    dimensions = source.read(8)
    if len(dimensions) != 8:
        return None
    # Big-endian puts the most significant byte first. For a 640 × 480 PNG,
    # the next eight bytes are 00 00 02 80 (width) and 00 00 01 E0 (height).
    width = int.from_bytes(dimensions[:4], "big")
    height = int.from_bytes(dimensions[4:], "big")
    return width, height


def _webp_dimensions(source: BinaryIO) -> tuple[int, int] | None:
    """Find the dimensions in a static WebP file and reject animation markers."""
    # Skip "RIFF", the file size field and "WEBP" (4 bytes each).
    source.seek(12)
    while chunk_header := source.read(8):
        if len(chunk_header) != 8:
            return None
        # Each chunk starts with a 4-byte name and a 4-byte payload length.
        # Little-endian puts the least significant byte first (0A 00 00 00 = 10).
        chunk_type = chunk_header[:4]
        chunk_size = int.from_bytes(chunk_header[4:], "little")
        data_start = source.tell()
        if chunk_type == b"ANIM" or chunk_type == b"ANMF":
            raise CompressionError("Animated WebP files aren’t supported yet.")
        if chunk_type == b"VP8X":
            # Extended header: 1 flag byte, 3 reserved bytes, then two 3-byte
            # dimensions stored minus one. For example, 7F 02 00 means 639 + 1.
            data = source.read(10)
            if len(data) != 10:
                return None
            if data[0] & 0x02:  # Bit 1 signals animation.
                raise CompressionError("Animated WebP files aren’t supported yet.")
            width = 1 + int.from_bytes(data[4:7], "little")
            height = 1 + int.from_bytes(data[7:10], "little")
            return width, height
        if chunk_type == b"VP8 ":
            # Lossy frame: skip the 3-byte tag and verify the 9D 01 2A start code.
            data = source.read(10)
            if len(data) != 10 or data[3:6] != b"\x9d\x01\x2a":
                return None
            # Keep the low 14 bits of each dimension. The top two encode scaling.
            width = int.from_bytes(data[6:8], "little") & 0x3FFF
            height = int.from_bytes(data[8:10], "little") & 0x3FFF
            return width, height
        if chunk_type == b"VP8L":
            # Lossless frames start with 2F, followed by packed 14-bit dimensions.
            data = source.read(5)
            if len(data) != 5 or data[0] != 0x2F:
                return None
            # Width uses 8 + 6 bits. Height starts in the remaining 2 bits of
            # data[2] and uses another 8 + 4 bits. Both values store size minus one.
            width = 1 + data[1] + ((data[2] & 0x3F) << 8)
            height = 1 + (data[2] >> 6) + (data[3] << 2) + ((data[4] & 0x0F) << 10)
            return width, height
        # Skip unrelated chunks, including one padding byte for odd payload sizes.
        source.seek(data_start + chunk_size + (chunk_size & 1))
    return None


def compress_image(
    source_path: Path,
    output_path: Path,
    target_bytes: int | None,
    output_format: str = "source",
) -> CompressionOutcome:
    """Encode the requested format and report whether it met the optional byte limit."""
    source_format, _, _ = inspect_image(source_path)
    if output_format == "source":
        output_format = source_format
    if output_format not in {"jpeg", "png", "webp"}:
        raise CompressionError("Choose JPEG, PNG, or WebP as the output format.")

    original_size = source_path.stat().st_size
    if output_format == "webp":
        _encode_webp(source_path, output_path, source_format, target_bytes)
    else:
        _encode_image_magick(source_path, output_path, output_format, target_bytes)

    output_size = output_path.stat().st_size
    target_met = output_size <= target_bytes if target_bytes is not None else None
    if target_bytes is not None and target_met is False:
        # The original can satisfy the limit only if no format conversion was requested.
        if source_format == output_format and original_size <= target_bytes:
            shutil.copyfile(source_path, output_path)
            return CompressionOutcome(
                output_size=original_size,
                target_met=True,
                message="This image already meets the size limit, so we kept the original.",
                output_format=output_format,
            )
        return CompressionOutcome(
            output_size=output_size,
            target_met=False,
            message="We couldn’t reach the selected size limit. Try a larger limit.",
            output_format=output_format,
        )
    if output_size >= original_size and source_format == output_format:
        shutil.copyfile(source_path, output_path)
        return CompressionOutcome(
            output_size=original_size,
            target_met=original_size <= target_bytes if target_bytes is not None else None,
            message=(
                "This image already meets the size limit, so we kept the original."
                if target_bytes is not None
                else "This image was already optimized, so we kept the original."
            ),
            output_format=output_format,
        )
    return CompressionOutcome(
        output_size=output_size,
        target_met=target_met,
        message=(
            f"Your image is ready in {output_format.upper()} format."
            if output_size >= original_size
            else "Your image is compressed and ready to download."
        ),
        output_format=output_format,
    )


def _encode_webp(
    source_path: Path,
    output_path: Path,
    source_format: str,
    target_bytes: int | None,
) -> None:
    """Encode WebP with cwebp, aiming for target_bytes when provided."""
    cwebp = shutil.which("cwebp")
    if cwebp is None:
        raise CompressionError("cwebp is missing from this server. Install the WebP tools and try again.")

    command = [cwebp, "-quiet", "-low_memory", "-mt", "-metadata", "exif,icc"]
    if target_bytes is None:
        # Without a size target, preserve PNG pixels and use quality 80 for other inputs.
        if source_format == "png":
            command.extend(["-lossless", "-z", "6"])
        else:
            command.extend(["-q", "80"])
    else:
        command.extend(["-size", str(target_bytes), "-pass", "10"])
    command.extend([str(source_path), "-o", str(output_path)])
    _run_image_command(command)
    if not output_path.is_file():
        raise CompressionError("This image couldn’t be read. Choose a static JPG, PNG, or WebP image.")


def _encode_image_magick(
    source_path: Path,
    output_path: Path,
    output_format: str,
    target_bytes: int | None,
) -> None:
    """Encode PNG once or try lower JPEG qualities until the target is met."""
    magick = shutil.which("magick")
    convert = shutil.which("convert")
    executable = magick or convert
    if executable is None:
        raise CompressionError(
            "ImageMagick is missing from this server. Install it to export JPEG or PNG."
        )
    command_prefix = [executable]
    extension = ".jpg" if output_format == "jpeg" else ".png"
    qualities = (
        (82, 68, 54, 40, 26, 12)
        if output_format == "jpeg" and target_bytes is not None
        else (82,)
    )
    best_size: int | None = None
    best_path: Path | None = None

    for quality in qualities:
        candidate_path = output_path.parent / f"candidate-{output_format}-{quality}{extension}"
        command = [*command_prefix, str(source_path), "-auto-orient"]
        if output_format == "jpeg":
            command.extend(["-background", "white", "-alpha", "remove", "-alpha", "off", "-quality", str(quality)])
        else:
            command.extend([
                "-define", "png:compression-level=9",
                "-define", "png:compression-filter=5",
            ])
        command.append(str(candidate_path))
        _run_image_command(command)
        if not candidate_path.is_file():
            raise CompressionError("This image couldn’t be read. Choose a static JPG, PNG, or WebP image.")
        candidate_size = candidate_path.stat().st_size
        if best_size is None or candidate_size < best_size:
            best_size = candidate_size
            best_path = candidate_path
        if target_bytes is not None and candidate_size <= target_bytes:
            best_path = candidate_path
            best_size = candidate_size
            break

    if best_path is None or best_size is None:
        raise CompressionError("This image couldn’t be read. Choose a static JPG, PNG, or WebP image.")
    shutil.copyfile(best_path, output_path)


def _run_image_command(command: list[str]) -> None:
    """Run an encoder with a timeout and translate failures into user-facing errors."""
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=COMMAND_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise CompressionError("Image compression took too long. Try a smaller image.") from exc
    except OSError as exc:
        raise CompressionError("The image compression tool could not start. Check the server installation.") from exc

    if result.returncode != 0:
        raise CompressionError("This image couldn’t be read. Choose a static JPG, PNG, or WebP image.")
