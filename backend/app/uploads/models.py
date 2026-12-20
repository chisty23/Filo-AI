from dataclasses import dataclass

from pydantic import BaseModel


class UploadedFileMetadata(BaseModel):
    id: str
    filename: str
    content_type: str
    size_bytes: int
    extension: str


class GeneratedFileMetadata(BaseModel):
    id: str
    filename: str
    content_type: str
    size_bytes: int
    download_url: str


@dataclass(frozen=True)
class StoredUpload:
    metadata: UploadedFileMetadata
    contents: bytes


@dataclass(frozen=True)
class TransferSource:
    source_id: str
    filename: str
    content_type: str
    size_bytes: int
    storage_key: str
    expires_in_seconds: int


class UploadBatchResponse(BaseModel):
    upload_id: str
    expires_in_seconds: int
    files: list[UploadedFileMetadata]
