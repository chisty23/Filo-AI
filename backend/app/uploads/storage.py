import tempfile
import uuid
from pathlib import Path

from fastapi import UploadFile

from app.errors import ApiError

CHUNK_SIZE = 64 * 1024


class TemporaryUploadStorage:
    """Stores bytes under generated names in a process-scoped temporary directory."""

    def __init__(self, parent_directory: Path) -> None:
        self.parent_directory = parent_directory
        self._temporary_directory: tempfile.TemporaryDirectory[str] | None = None
        self._root: Path | None = None

    def start(self) -> None:
        resolved_parent = self.parent_directory.resolve()
        backend_root = Path(__file__).resolve().parents[2]
        if resolved_parent == backend_root or backend_root in resolved_parent.parents:
            raise RuntimeError("Upload storage must be outside the backend source directory.")
        resolved_parent.mkdir(parents=True, exist_ok=True)
        self._temporary_directory = tempfile.TemporaryDirectory(
            prefix="filo-uploads-", dir=resolved_parent
        )
        self._root = Path(self._temporary_directory.name)

    def close(self) -> None:
        if self._temporary_directory is not None:
            self._temporary_directory.cleanup()
            self._temporary_directory = None
            self._root = None

    async def store(self, upload: UploadFile, max_bytes: int) -> tuple[str, bytes]:
        if self._root is None:
            raise RuntimeError("Temporary upload storage has not started.")

        storage_key = uuid.uuid4().hex
        path = self._root / storage_key
        size_bytes = 0
        contents = bytearray()
        try:
            with path.open("xb") as destination:
                while chunk := await upload.read(CHUNK_SIZE):
                    size_bytes += len(chunk)
                    if size_bytes > max_bytes:
                        raise ApiError(413, "file_too_large", "A file exceeds the configured size limit.")
                    destination.write(chunk)
                    contents.extend(chunk)
            if not contents:
                raise ApiError(400, "empty_file", "Empty files are not supported.")
            return storage_key, bytes(contents)
        except Exception:
            path.unlink(missing_ok=True)
            raise

    def store_bytes(self, contents: bytes) -> str:
        if self._root is None:
            raise RuntimeError("Temporary upload storage has not started.")
        storage_key = uuid.uuid4().hex
        path = self._root / storage_key
        try:
            with path.open("xb") as destination:
                destination.write(contents)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return storage_key

    def read(self, storage_key: str) -> bytes:
        if self._root is None or not self._is_safe_key(storage_key):
            raise FileNotFoundError
        return (self._root / storage_key).read_bytes()

    def remove(self, storage_key: str) -> None:
        if self._root is None:
            return
        # Keys are generated internally and contain only UUID hex characters.
        if self._is_safe_key(storage_key):
            (self._root / storage_key).unlink(missing_ok=True)

    @staticmethod
    def _is_safe_key(storage_key: str) -> bool:
        return len(storage_key) == 32 and all(char in "0123456789abcdef" for char in storage_key)
