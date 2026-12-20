import json
import re
from pathlib import PurePosixPath

from app.errors import ApiError

SUPPORTED_MIME_TYPES: dict[str, tuple[str, ...]] = {
    ".txt": ("text/plain",),
    ".md": ("text/markdown", "text/plain"),
    ".csv": ("text/csv", "application/csv", "text/plain"),
    ".json": ("application/json", "text/json"),
    ".pdf": ("application/pdf",),
    ".png": ("image/png",),
    ".jpg": ("image/jpeg",),
    ".jpeg": ("image/jpeg",),
    ".gif": ("image/gif",),
    ".webp": ("image/webp",),
}
GENERIC_MIME_TYPE = "application/octet-stream"
MAX_FILENAME_LENGTH = 255
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def safe_display_filename(filename: str | None) -> str:
    if not filename or _CONTROL_CHARS.search(filename):
        raise ApiError(400, "invalid_filename", "The filename is invalid.")
    if "/" in filename or "\\" in filename:
        raise ApiError(400, "invalid_filename", "Path separators are not allowed in filenames.")
    normalized = PurePosixPath(filename).name.strip()
    if normalized in {"", ".", ".."} or len(normalized) > MAX_FILENAME_LENGTH:
        raise ApiError(400, "invalid_filename", "The filename is invalid.")
    return normalized


def validate_declared_type(filename: str, content_type: str | None) -> tuple[str, str]:
    extension = PurePosixPath(filename).suffix.lower()
    allowed_types = SUPPORTED_MIME_TYPES.get(extension)
    if not allowed_types:
        raise ApiError(415, "unsupported_file_type", "This file extension is not supported.")

    declared_type = (content_type or "").split(";", maxsplit=1)[0].strip().lower()
    if declared_type and declared_type != GENERIC_MIME_TYPE and declared_type not in allowed_types:
        raise ApiError(415, "content_type_mismatch", "The file content type does not match its extension.")
    return extension, allowed_types[0]


def validate_content(extension: str, contents: bytes) -> None:
    if not contents:
        raise ApiError(400, "empty_file", "Empty files are not supported.")

    is_valid = False
    if extension in {".txt", ".md", ".csv", ".json"}:
        try:
            decoded = contents.decode("utf-8-sig")
            is_valid = b"\x00" not in contents
            if extension == ".json" and is_valid:
                json.loads(decoded)
        except (UnicodeDecodeError, json.JSONDecodeError):
            is_valid = False
    elif extension == ".pdf":
        is_valid = contents.startswith(b"%PDF-")
    elif extension == ".png":
        is_valid = contents.startswith(b"\x89PNG\r\n\x1a\n")
    elif extension in {".jpg", ".jpeg"}:
        is_valid = contents.startswith(b"\xff\xd8\xff")
    elif extension == ".gif":
        is_valid = contents.startswith((b"GIF87a", b"GIF89a"))
    elif extension == ".webp":
        is_valid = len(contents) >= 12 and contents[:4] == b"RIFF" and contents[8:12] == b"WEBP"

    if not is_valid:
        if extension == ".json":
            raise ApiError(400, "invalid_file_content", "The JSON file contents are invalid.") from None
        raise ApiError(415, "content_type_mismatch", "The file contents do not match the supported type.")
