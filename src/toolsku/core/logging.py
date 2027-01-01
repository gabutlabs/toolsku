import logging
from collections.abc import Generator
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

LOGS_DIR = Path.cwd() / "logs"
logger = logging.getLogger("toolsku.web")
logger.setLevel(logging.INFO)
logger.propagate = False


class DailyFileHandler(logging.Handler):
    def __init__(self, directory: Path) -> None:
        super().__init__()
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)
        self.day = date.today()
        self._remove_old_logs()
        self.file_handler = self._open_file()

    def _open_file(self) -> logging.FileHandler:
        handler = logging.FileHandler(
            self.directory / f"toolsku-{self.day.isoformat()}.log",
            encoding="utf-8",
        )
        handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
        )
        return handler

    def _remove_old_logs(self) -> None:
        cutoff = self.day - timedelta(days=7)
        prefix = "toolsku-"
        for path in self.directory.glob("toolsku-*.log"):
            try:
                log_day = date.fromisoformat(path.stem[len(prefix) :])
            except ValueError:
                continue
            if log_day < cutoff:
                path.unlink(missing_ok=True)

    def emit(self, record: logging.LogRecord) -> None:
        today = date.today()
        if today != self.day:
            self.file_handler.close()
            self.day = today
            self._remove_old_logs()
            self.file_handler = self._open_file()
        self.file_handler.emit(record)

    def close(self) -> None:
        self.file_handler.close()
        super().close()


def _exclude_private_urls(record: logging.LogRecord) -> bool:
    return not any(path in record.getMessage() for path in ("/api/watermark-jobs", "/api/convert-jobs"))


@contextmanager
def application_logging() -> Generator[None]:
    """Keep the daily log and private URL filter active for the app lifespan."""
    handler = DailyFileHandler(LOGS_DIR)
    access = logging.getLogger("uvicorn.access")
    logger.addHandler(handler)
    access.addFilter(_exclude_private_urls)
    try:
        yield
    finally:
        access.removeFilter(_exclude_private_urls)
        logger.removeHandler(handler)
        handler.close()
