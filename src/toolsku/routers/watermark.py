from fastapi import APIRouter

from toolsku.handlers import watermark

router = APIRouter(prefix="/api/watermark-jobs")
router.add_api_route("", watermark.submit, methods=["POST"], status_code=202)
router.add_api_route("/{job_id}", watermark.status, methods=["GET"])
router.add_api_route("/{job_id}/download", watermark.download, methods=["GET"])
