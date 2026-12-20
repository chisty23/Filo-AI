from urllib.parse import quote

from fastapi import APIRouter, Request, Response

from app.errors import ApiError
from app.transfers.models import TransferCreateRequest, TransferCreatedResponse, TransferManifestResponse
from app.transfers.service import FileTransferService

router = APIRouter(prefix="/transfers", tags=["transfers"])


@router.post("", response_model=TransferCreatedResponse, status_code=201)
async def create_transfer(body: TransferCreateRequest, request: Request) -> TransferCreatedResponse:
    service: FileTransferService = request.app.state.transfer_service
    upload_references: list[tuple[str, str]] = []
    generated_ids: list[str] = []
    for source in body.files:
        if source.kind == "upload":
            upload_references.append((source.upload_id, source.file_id))
        else:
            generated_ids.append(source.file_id)
    return await service.create(upload_references, generated_ids)


@router.get("/{token}", response_model=TransferManifestResponse)
async def get_transfer(token: str, request: Request) -> TransferManifestResponse:
    service: FileTransferService = request.app.state.transfer_service
    return service.list_files(token)


@router.get("/{token}/files/{transfer_file_id}")
async def download_transfer_file(token: str, transfer_file_id: str, request: Request) -> Response:
    service: FileTransferService = request.app.state.transfer_service
    entry, contents = service.read_file(token, transfer_file_id)
    return Response(
        content=contents,
        media_type=entry.content_type,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(entry.filename)}",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/{token}/download.zip")
async def download_transfer_zip(token: str, request: Request) -> Response:
    service: FileTransferService = request.app.state.transfer_service
    filename, contents = service.read_zip(token)
    return Response(
        content=contents,
        media_type="application/zip",
        headers={
            "Content-Disposition": f"attachment; filename={filename}",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/{token}", status_code=204)
async def revoke_transfer(token: str, request: Request) -> Response:
    service: FileTransferService = request.app.state.transfer_service
    service.revoke(token)
    return Response(status_code=204)
