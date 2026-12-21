from fastapi import APIRouter

from toolsku.handlers import pdf

router = APIRouter(prefix="/api/jobs")
router.add_api_route("", pdf.create_job, methods=["POST"], status_code=202)
router.add_api_route("/{job_id}", pdf.get_job, methods=["GET"])
router.add_api_route("/{job_id}/download", pdf.download_job, methods=["GET"])
