from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

templates = Jinja2Templates(directory=Path(__file__).resolve().parents[1] / "views")


async def home(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request=request, name="tools.html", context={})


async def watermark(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request, name="watermark.html", headers={"Cache-Control": "no-store"}
    )


async def pdf_compressor(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request=request, name="index.html", context={})


async def image_compressor(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request=request, name="images.html", context={})


async def convert(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request, name="convert.html", headers={"Cache-Control": "no-store"}
    )
