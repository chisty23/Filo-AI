import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.uploads.models import GeneratedFileMetadata

_UPLOAD_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{32,128}$")


class ConversationMessageInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=16_000)
    upload_id: str | None = Field(default=None, max_length=128)
    file_ids: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("content")
    @classmethod
    def require_non_whitespace_content(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message content cannot be blank.")
        return value

    @field_validator("upload_id")
    @classmethod
    def validate_upload_id(cls, value: str | None) -> str | None:
        if value is not None and not _UPLOAD_ID_PATTERN.fullmatch(value):
            raise ValueError("Upload identifier is invalid.")
        return value

    @field_validator("file_ids")
    @classmethod
    def validate_file_ids(cls, values: list[str]) -> list[str]:
        if any(not _UPLOAD_ID_PATTERN.fullmatch(value) for value in values):
            raise ValueError("File identifier is invalid.")
        return values

    @model_validator(mode="after")
    def only_users_may_reference_files(self) -> "ConversationMessageInput":
        if self.role == "assistant" and (self.upload_id or self.file_ids):
            raise ValueError("Assistant messages cannot reference uploaded files.")
        if self.file_ids and not self.upload_id:
            raise ValueError("File identifiers require an upload identifier.")
        return self


class ConversationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[ConversationMessageInput] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def require_latest_message_from_user(self) -> "ConversationRequest":
        if self.messages[-1].role != "user":
            raise ValueError("The latest conversation message must be from the user.")
        return self


class AssistantMessage(BaseModel):
    role: Literal["assistant"] = "assistant"
    content: str


class FileOperationResult(BaseModel):
    operation: str
    status: Literal["succeeded", "failed", "partial"]
    message: str
    file_ids: list[str] = Field(default_factory=list)


class ConversationResponse(BaseModel):
    message: AssistantMessage
    provider: str
    model: str
    operations: list[FileOperationResult] = Field(default_factory=list)
    files: list[GeneratedFileMetadata] = Field(default_factory=list)
