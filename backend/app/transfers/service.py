import base64
import hashlib
import io
import secrets
import time
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import qrcode

from app.config import Settings
from app.errors import ApiError
from app.transfers.models import TransferCreatedResponse, TransferFileSummary, TransferManifestResponse
from app.uploads.models import TransferSource
from app.uploads.service import FileIntakeService


@dataclass
class TransferEntry:
    id: str
    filename: str
    content_type: str
    size_bytes: int
    storage_key: str


@dataclass
class TransferSession:
    expires_monotonic: float
    expires_at: datetime
    files: list[TransferEntry]
    download_count: int = 0
    revoked: bool = False


class FileTransferService:
    """Ephemeral transfer records with token-scoped file access."""

    def __init__(self, settings: Settings, file_intake: FileIntakeService) -> None:
        self.settings = settings
        self.file_intake = file_intake
        self._sessions_by_token_hash: dict[str, TransferSession] = {}

    async def create(self, upload_references: list[tuple[str, str]], generated_file_ids: list[str]) -> TransferCreatedResponse:
        sources = await self.file_intake.resolve_transfer_sources(upload_references, generated_file_ids)
        total_size = sum(source.size_bytes for source in sources)
        if total_size > self.settings.upload_max_total_size_mb * 1024 * 1024:
            raise ApiError(413, "transfer_too_large", "The selected files exceed the transfer size limit.")
        lifetime = min(self.settings.transfer_ttl_minutes * 60, *(source.expires_in_seconds for source in sources))
        now = time.monotonic()
        expires_at = datetime.now(UTC) + timedelta(seconds=lifetime)
        entries = [
            TransferEntry(secrets.token_urlsafe(12), source.filename, source.content_type, source.size_bytes, source.storage_key)
            for source in sources
        ]
        token = secrets.token_urlsafe(32)
        self._sessions_by_token_hash[self._token_hash(token)] = TransferSession(now + lifetime, expires_at, entries)
        share_url = f"{self.settings.frontend_base_url}/transfer/{token}"
        return TransferCreatedResponse(
            share_url=share_url,
            qr_code_data_url=self._qr_data_url(share_url),
            expires_at=expires_at.isoformat(),
            expires_in_seconds=lifetime,
            files=[self._file_summary(token, entry) for entry in entries],
        )

    def list_files(self, token: str) -> TransferManifestResponse:
        session = self._get_session(token)
        remaining = max(0, int(session.expires_monotonic - time.monotonic()))
        return TransferManifestResponse(
            expires_at=session.expires_at.isoformat(),
            expires_in_seconds=remaining,
            files=[self._file_summary(token, entry) for entry in session.files],
        )

    def read_file(self, token: str, transfer_file_id: str) -> tuple[TransferEntry, bytes]:
        session = self._get_session(token)
        if session.download_count >= self.settings.transfer_max_downloads:
            raise ApiError(429, "transfer_download_limit", "This transfer has reached its download limit.")
        entry = next((item for item in session.files if secrets.compare_digest(item.id, transfer_file_id)), None)
        if entry is None:
            raise ApiError(404, "transfer_file_not_found", "This file is not part of the transfer.")
        contents = self.file_intake.read_transfer_storage(entry.storage_key)
        session.download_count += 1
        return entry, contents

    def read_zip(self, token: str) -> tuple[str, bytes]:
        session = self._get_session(token)
        if session.download_count >= self.settings.transfer_max_downloads:
            raise ApiError(429, "transfer_download_limit", "This transfer has reached its download limit.")
        total_size = sum(entry.size_bytes for entry in session.files)
        if total_size > self.settings.file_processing_max_total_size_mb * 1024 * 1024:
            raise ApiError(413, "transfer_bundle_too_large", "The combined files are too large to bundle.")
        output = io.BytesIO()
        used_names: set[str] = set()
        try:
            with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
                for entry in session.files:
                    contents = self.file_intake.read_transfer_storage(entry.storage_key)
                    name = _unique_archive_name(entry.filename, used_names)
                    archive.writestr(name, contents)
        except (OSError, zipfile.BadZipFile):
            raise ApiError(500, "transfer_bundle_failed", "The files could not be bundled right now.") from None
        session.download_count += 1
        return "filo-transfer.zip", output.getvalue()

    def revoke(self, token: str) -> None:
        session = self._get_session(token)
        session.revoked = True

    def _get_session(self, token: str) -> TransferSession:
        if len(token) > 128 or not token:
            raise ApiError(404, "transfer_not_found", "This transfer is unavailable or has expired.")
        now = time.monotonic()
        for token_hash, candidate in list(self._sessions_by_token_hash.items()):
            if now >= candidate.expires_monotonic or candidate.revoked:
                self._sessions_by_token_hash.pop(token_hash, None)
        session = self._sessions_by_token_hash.get(self._token_hash(token))
        if session is None:
            self._sessions_by_token_hash.pop(self._token_hash(token), None)
            raise ApiError(404, "transfer_not_found", "This transfer is unavailable or has expired.")
        return session

    @staticmethod
    def _token_hash(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @staticmethod
    def _qr_data_url(share_url: str) -> str:
        image = qrcode.make(share_url, box_size=6, border=4)
        output = io.BytesIO()
        image.save(output, format="PNG")
        encoded = base64.b64encode(output.getvalue()).decode("ascii")
        return f"data:image/png;base64,{encoded}"

    @staticmethod
    def _file_summary(token: str, entry: TransferEntry) -> TransferFileSummary:
        return TransferFileSummary(
            id=entry.id,
            filename=entry.filename,
            content_type=entry.content_type,
            size_bytes=entry.size_bytes,
            download_url=f"/api/v1/transfers/{token}/files/{entry.id}",
        )


def _unique_archive_name(filename: str, used_names: set[str]) -> str:
    safe = filename.replace("/", "_").replace("\\", "_") or "file"
    stem, dot, extension = safe.rpartition(".")
    stem, extension = (stem, f".{extension}") if dot else (safe, "")
    candidate = safe
    index = 2
    while candidate.casefold() in used_names:
        candidate = f"{stem} ({index}){extension}"
        index += 1
    used_names.add(candidate.casefold())
    return candidate
