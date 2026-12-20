import asyncio
import hashlib
import secrets
import time

from fastapi import UploadFile

from app.auth import get_current_user_id
from app.config import Settings
from app.errors import ApiError
from app.uploads.models import (
    GeneratedFileMetadata,
    StoredUpload,
    TransferSource,
    UploadBatchResponse,
    UploadedFileMetadata,
)
from app.uploads.storage import TemporaryUploadStorage
from app.uploads.validation import (
    safe_display_filename,
    validate_content,
    validate_declared_type,
)

BYTES_PER_MEGABYTE = 1024 * 1024


class FileIntakeService:
    def __init__(self, settings: Settings, storage: TemporaryUploadStorage) -> None:
        self.settings = settings
        self.storage = storage
        self._metadata_by_id: dict[str, UploadedFileMetadata] = {}
        self._storage_key_by_id: dict[str, str] = {}
        self._file_ids_by_upload: dict[str, tuple[str, ...]] = {}
        self._created_at_by_id: dict[str, float] = {}
        self._owner_by_file: dict[str, str | None] = {}
        self._owner_by_upload: dict[str, str | None] = {}
        self._generated_by_id: dict[str, GeneratedFileMetadata] = {}
        self._generated_storage_key_by_id: dict[str, str] = {}
        self._generated_created_at_by_id: dict[str, float] = {}
        self._owner_by_generated: dict[str, str | None] = {}
        self._generated_download_tokens: dict[str, str] = {}
        self._active_size_bytes = 0
        self._receive_lock = asyncio.Lock()

    async def receive(self, uploads: list[UploadFile]) -> UploadBatchResponse:
        async with self._receive_lock:
            return await self._receive(uploads, get_current_user_id())

    async def _receive(self, uploads: list[UploadFile], owner_id: str | None) -> UploadBatchResponse:
        self.cleanup_expired()
        if not uploads:
            raise ApiError(400, "no_files", "Select at least one file to upload.")
        if len(uploads) > self.settings.upload_max_files:
            raise ApiError(413, "too_many_files", "The upload contains too many files.")

        max_file_bytes = self.settings.upload_max_file_size_mb * BYTES_PER_MEGABYTE
        max_total_bytes = self.settings.upload_max_total_size_mb * BYTES_PER_MEGABYTE
        max_storage_bytes = self.settings.upload_max_storage_mb * BYTES_PER_MEGABYTE
        upload_id = secrets.token_urlsafe(32)
        batch_metadata: list[UploadedFileMetadata] = []
        stored_pairs: list[tuple[str, str]] = []
        total_size = 0

        try:
            for upload in uploads:
                filename = safe_display_filename(upload.filename)
                extension, canonical_type = validate_declared_type(filename, upload.content_type)
                if upload.size is not None and upload.size > max_file_bytes:
                    raise ApiError(413, "file_too_large", "A file exceeds the configured size limit.")

                storage_key, contents = await self.storage.store(upload, max_file_bytes)
                stored_pairs.append(("", storage_key))
                size_bytes = len(contents)
                total_size += size_bytes
                if total_size > max_total_bytes:
                    raise ApiError(413, "upload_too_large", "The upload exceeds the configured total size limit.")
                validate_content(extension, contents)

                file_id = secrets.token_urlsafe(32)
                metadata = UploadedFileMetadata(
                    id=file_id,
                    filename=filename,
                    content_type=canonical_type,
                    size_bytes=size_bytes,
                    extension=extension,
                )
                stored_pairs[-1] = (file_id, storage_key)
                batch_metadata.append(metadata)

            if self._active_size_bytes + total_size > max_storage_bytes:
                raise ApiError(507, "temporary_storage_full", "Temporary upload storage is full. Try again later.")

            for file_id, storage_key in stored_pairs:
                metadata = next(item for item in batch_metadata if item.id == file_id)
                self._metadata_by_id[file_id] = metadata
                self._storage_key_by_id[file_id] = storage_key
                self._created_at_by_id[file_id] = time.monotonic()
            self._file_ids_by_upload[upload_id] = tuple(item.id for item in batch_metadata)
            self._owner_by_upload[upload_id] = owner_id
            for item in batch_metadata:
                self._owner_by_file[item.id] = owner_id
            self._active_size_bytes += total_size
            return UploadBatchResponse(
                upload_id=upload_id,
                expires_in_seconds=self.settings.upload_ttl_minutes * 60,
                files=batch_metadata,
            )
        except Exception:
            for _, storage_key in stored_pairs:
                self.storage.remove(storage_key)
            raise

    async def read_uploads(self, references: list[tuple[str, str]]) -> list[StoredUpload]:
        if not references or len(references) > self.settings.file_processing_max_files:
            raise ApiError(400, "invalid_file_selection", "Select one or more supported files to continue.")

        async with self._receive_lock:
            self.cleanup_expired()
            selected: list[StoredUpload] = []
            seen_ids: dict[str, str] = {}
            total_size = 0
            for upload_id, file_id in references:
                if file_id in seen_ids:
                    if seen_ids[file_id] != upload_id:
                        raise ApiError(404, "invalid_file_id", "One or more attached files are unavailable. Attach the files again.")
                    continue
                seen_ids[file_id] = upload_id
                scoped_ids = self._file_ids_by_upload.get(upload_id)
                metadata = self._metadata_by_id.get(file_id)
                owner_id = get_current_user_id()
                if owner_id is not None and (self._owner_by_upload.get(upload_id) != owner_id or self._owner_by_file.get(file_id) != owner_id):
                    raise ApiError(404, "invalid_file_id", "One or more attached files are unavailable. Attach the files again.")
                storage_key = self._storage_key_by_id.get(file_id)
                if not scoped_ids or file_id not in scoped_ids or metadata is None or storage_key is None:
                    raise ApiError(404, "invalid_file_id", "One or more attached files are unavailable. Attach the files again.")
                total_size += metadata.size_bytes
                if total_size > self.settings.file_processing_max_total_size_mb * BYTES_PER_MEGABYTE:
                    raise ApiError(413, "processing_input_too_large", "The selected files exceed the processing size limit.")
                try:
                    contents = self.storage.read(storage_key)
                except OSError:
                    raise ApiError(404, "invalid_file_id", "One or more attached files are unavailable. Attach the files again.") from None
                selected.append(StoredUpload(metadata=metadata, contents=contents))
            if not selected:
                raise ApiError(400, "invalid_file_selection", "Select one or more supported files to continue.")
            return selected

    async def store_generated_file(
        self,
        *,
        filename: str,
        content_type: str,
        contents: bytes,
    ) -> GeneratedFileMetadata:
        if not contents:
            raise ApiError(422, "empty_output", "The generated file is empty.")
        output_limit = self.settings.file_processing_max_output_size_mb * BYTES_PER_MEGABYTE
        if len(contents) > output_limit:
            raise ApiError(413, "output_too_large", "The generated file exceeds the output size limit.")

        safe_filename = safe_display_filename(filename)
        async with self._receive_lock:
            self.cleanup_expired()
            storage_limit = self.settings.upload_max_storage_mb * BYTES_PER_MEGABYTE
            if self._active_size_bytes + len(contents) > storage_limit:
                raise ApiError(507, "temporary_storage_full", "Temporary file storage is full. Try again later.")
            file_id = secrets.token_urlsafe(32)
            download_token = secrets.token_urlsafe(32)
            storage_key = self.storage.store_bytes(contents)
            metadata = GeneratedFileMetadata(
                id=file_id,
                filename=safe_filename,
                content_type=content_type,
                size_bytes=len(contents),
                download_url=f"/api/v1/outputs/download/{download_token}",
            )
            self._generated_by_id[file_id] = metadata
            self._owner_by_generated[file_id] = get_current_user_id()
            self._generated_storage_key_by_id[file_id] = storage_key
            self._generated_created_at_by_id[file_id] = time.monotonic()
            self._generated_download_tokens[hashlib.sha256(download_token.encode()).hexdigest()] = file_id
            self._active_size_bytes += len(contents)
            return metadata

    async def read_generated_file(self, download_token: str) -> tuple[GeneratedFileMetadata, bytes]:
        async with self._receive_lock:
            self.cleanup_expired()
            token_hash = hashlib.sha256(download_token.encode()).hexdigest()
            file_id = self._generated_download_tokens.get(token_hash)
            metadata = self._generated_by_id.get(file_id)
            storage_key = self._generated_storage_key_by_id.get(file_id)
            if metadata is None or storage_key is None:
                raise ApiError(404, "generated_file_not_found", "This generated file is unavailable or has expired.")
            try:
                contents = self.storage.read(storage_key)
            except OSError:
                raise ApiError(404, "generated_file_not_found", "This generated file is unavailable or has expired.") from None
            return metadata, contents

    async def resolve_transfer_sources(
        self,
        upload_references: list[tuple[str, str]],
        generated_file_ids: list[str],
    ) -> list[TransferSource]:
        if len(upload_references) + len(generated_file_ids) == 0:
            raise ApiError(400, "empty_transfer", "Choose at least one file to share.")
        if len(upload_references) + len(generated_file_ids) > self.settings.transfer_max_files:
            raise ApiError(413, "too_many_transfer_files", "This transfer contains too many files.")

        async with self._receive_lock:
            self.cleanup_expired()
            sources: list[TransferSource] = []
            seen: set[str] = set()
            now = time.monotonic()
            for upload_id, file_id in upload_references:
                scoped_ids = self._file_ids_by_upload.get(upload_id, ())
                metadata = self._metadata_by_id.get(file_id)
                storage_key = self._storage_key_by_id.get(file_id)
                owner_id = get_current_user_id()
                if (owner_id is not None and (self._owner_by_upload.get(upload_id) != owner_id or self._owner_by_file.get(file_id) != owner_id)) or file_id in seen or file_id not in scoped_ids or metadata is None or storage_key is None:
                    raise ApiError(404, "transfer_source_unavailable", "One or more selected files are unavailable.")
                seen.add(file_id)
                remaining = max(0, self.settings.upload_ttl_minutes * 60 - int(now - self._created_at_by_id[file_id]))
                sources.append(TransferSource(file_id, metadata.filename, metadata.content_type, metadata.size_bytes, storage_key, remaining))
            for file_id in generated_file_ids:
                metadata = self._generated_by_id.get(file_id)
                storage_key = self._generated_storage_key_by_id.get(file_id)
                created_at = self._generated_created_at_by_id.get(file_id)
                owner_id = get_current_user_id()
                if (owner_id is not None and self._owner_by_generated.get(file_id) != owner_id) or file_id in seen or metadata is None or storage_key is None or created_at is None:
                    raise ApiError(404, "transfer_source_unavailable", "One or more selected files are unavailable.")
                seen.add(file_id)
                remaining = max(0, self.settings.upload_ttl_minutes * 60 - int(now - created_at))
                sources.append(TransferSource(file_id, metadata.filename, metadata.content_type, metadata.size_bytes, storage_key, remaining))
            if any(source.expires_in_seconds <= 0 for source in sources):
                raise ApiError(404, "transfer_source_unavailable", "One or more selected files are unavailable.")
            return sources

    def read_transfer_storage(self, storage_key: str) -> bytes:
        try:
            return self.storage.read(storage_key)
        except OSError:
            raise ApiError(404, "transfer_file_unavailable", "A file in this transfer is no longer available.") from None

    def cleanup_expired(self) -> None:
        expires_after = self.settings.upload_ttl_minutes * 60
        now = time.monotonic()
        for file_id, created_at in list(self._created_at_by_id.items()):
            if now - created_at >= expires_after:
                storage_key = self._storage_key_by_id.pop(file_id, None)
                if storage_key:
                    self.storage.remove(storage_key)
                metadata = self._metadata_by_id.pop(file_id, None)
                if metadata:
                    self._active_size_bytes -= metadata.size_bytes
                self._created_at_by_id.pop(file_id, None)
                self._owner_by_file.pop(file_id, None)
        for upload_id, file_ids in list(self._file_ids_by_upload.items()):
            if all(file_id not in self._created_at_by_id for file_id in file_ids):
                self._file_ids_by_upload.pop(upload_id, None)
                self._owner_by_upload.pop(upload_id, None)
        for file_id, created_at in list(self._generated_created_at_by_id.items()):
            if now - created_at >= expires_after:
                storage_key = self._generated_storage_key_by_id.pop(file_id, None)
                if storage_key:
                    self.storage.remove(storage_key)
                metadata = self._generated_by_id.pop(file_id, None)
                self._owner_by_generated.pop(file_id, None)
                if metadata:
                    self._active_size_bytes -= metadata.size_bytes
                for token_hash, generated_id in list(self._generated_download_tokens.items()):
                    if generated_id == file_id:
                        self._generated_download_tokens.pop(token_hash, None)
                self._generated_created_at_by_id.pop(file_id, None)
