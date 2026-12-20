from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

ScopedFileId = Annotated[str, StringConstraints(min_length=32, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")]


class UploadTransferSource(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["upload"]
    upload_id: ScopedFileId
    file_id: ScopedFileId


class GeneratedTransferSource(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["generated"]
    file_id: ScopedFileId


TransferSourceInput = Annotated[UploadTransferSource | GeneratedTransferSource, Field(discriminator="kind")]


class TransferCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    files: list[TransferSourceInput] = Field(min_length=1, max_length=10)


class TransferFileSummary(BaseModel):
    id: str
    filename: str
    content_type: str
    size_bytes: int
    download_url: str


class TransferCreatedResponse(BaseModel):
    share_url: str
    qr_code_data_url: str
    expires_at: str
    expires_in_seconds: int
    files: list[TransferFileSummary]


class TransferManifestResponse(BaseModel):
    expires_at: str
    expires_in_seconds: int
    files: list[TransferFileSummary]
