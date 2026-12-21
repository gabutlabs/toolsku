"""Run one untrusted document conversion in a disposable subprocess."""

import json
import os
import resource
import sys
from pathlib import Path
from threading import Thread
from time import sleep

from toolsku.compression import COMMAND_TIMEOUT_SECONDS
from toolsku.watermark import WatermarkSettings

MEMORY_BYTES = 1024**3
OUTPUT_BYTES = 200_000_000


def _watch_memory() -> None:
    # macOS does not enforce RLIMIT_AS. Its peak RSS is reported in bytes.
    while resource.getrusage(resource.RUSAGE_SELF).ru_maxrss <= MEMORY_BYTES:
        sleep(0.1)
    os._exit(1)


def main() -> None:
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CPU, (COMMAND_TIMEOUT_SECONDS, COMMAND_TIMEOUT_SECONDS))
    resource.setrlimit(resource.RLIMIT_FSIZE, (OUTPUT_BYTES, OUTPUT_BYTES))
    if sys.platform == "darwin":
        Thread(target=_watch_memory, daemon=True).start()
    else:
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_BYTES, MEMORY_BYTES))

    source, output, *logos = map(Path, sys.argv[1:])
    settings = WatermarkSettings(**json.load(sys.stdin))
    if source.suffix == ".pdf":
        from toolsku.watermark_pdf import watermark_pdf as render
    else:
        from toolsku.watermark_image import watermark_image as render

    render(source, output, settings, logos[0] if logos else None)


if __name__ == "__main__":
    main()
