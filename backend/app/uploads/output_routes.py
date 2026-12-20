from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import Response

from app.uploads.service import FileIntakeService

router = APIRouter(prefix="/outputs", tags=["generated files"])


@router.get("/download/{download_token}")
async def download_generated_file(download_token: str, request: Request) -> Response:
    service: FileIntakeService = request.app.state.file_intake
    metadata, contents = await service.read_generated_file(download_token)
    return Response(
        content=contents,
        media_type=metadata.content_type,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(metadata.filename)}",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
