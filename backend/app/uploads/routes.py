from fastapi import APIRouter, File, Request, UploadFile

from app.uploads.models import UploadBatchResponse
from app.uploads.service import FileIntakeService

router = APIRouter(prefix="/uploads", tags=["uploads"])


@router.post("", response_model=UploadBatchResponse, status_code=201)
async def upload_files(
    request: Request,
    files: list[UploadFile] = File(...),
) -> UploadBatchResponse:
    service: FileIntakeService = request.app.state.file_intake
    return await service.receive(files)
