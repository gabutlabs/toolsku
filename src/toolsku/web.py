from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from toolsku.core.lifespan import lifespan
from toolsku.routers import convert, image, page, pdf, watermark

ASSETS_DIR = Path(__file__).parent / "assets"

app = FastAPI(title="Toolsku File Compression", lifespan=lifespan)
app.include_router(convert.router)
app.include_router(watermark.router)
app.mount("/assets", StaticFiles(directory=ASSETS_DIR), name="assets")
app.include_router(page.router)
app.include_router(pdf.router)
app.include_router(image.router)
