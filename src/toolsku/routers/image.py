from fastapi import APIRouter

from toolsku.handlers import image

router = APIRouter(prefix="/api/image-jobs")
router.add_api_route("", image.create_image_job, methods=["POST"], status_code=202)
router.add_api_route("/{job_id}", image.get_image_job, methods=["GET"])
router.add_api_route("/{job_id}/download", image.download_image_job, methods=["GET"])
