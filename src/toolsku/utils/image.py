"""Image format identification without decoding the image."""

FORMAT_BY_SUFFIX = {".jpg": "jpeg", ".jpeg": "jpeg", ".png": "png", ".webp": "webp"}


def image_format_from_header(header: bytes) -> str | None:
    """Identify the format from the first 12 bytes, independent of the filename."""
    if header.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    # RIFF also wraps other formats, including WAV and AVI.
    if header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "webp"
    return None
