from fastapi import APIRouter

from toolsku.handlers import convert

router = APIRouter(prefix="/api/convert-jobs")
router.add_api_route("", convert.submit, methods=["POST"], status_code=202)
router.add_api_route("/{job_id}", convert.status, methods=["GET"])
router.add_api_route("/{job_id}/download", convert.download, methods=["GET"])
