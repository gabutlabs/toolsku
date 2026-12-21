from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from toolsku.core.logging import application_logging, logger
from toolsku.workers.compression import compression_service
from toolsku.workers.watermark import watermark_service


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """Start both queues once and stop their workers before closing the logs."""
    with application_logging():
        logger.info("Application starting")
        async with (
            compression_service() as app.state.compression,
            watermark_service() as app.state.watermarks,
        ):
            try:
                yield
            finally:
                logger.info("Application shutting down")
        logger.info("Temporary storage cleaned")
