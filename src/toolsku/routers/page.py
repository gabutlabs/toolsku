from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from toolsku.handlers import page

router = APIRouter()
router.add_api_route("/", page.home, methods=["GET"], response_class=HTMLResponse)
router.add_api_route("/watermark", page.watermark, methods=["GET"], response_class=HTMLResponse)
router.add_api_route("/pdf", page.pdf_compressor, methods=["GET"], response_class=HTMLResponse)
router.add_api_route("/images", page.image_compressor, methods=["GET"], response_class=HTMLResponse)
router.add_api_route("/convert", page.convert, methods=["GET"], response_class=HTMLResponse)
