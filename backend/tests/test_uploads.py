from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def make_client(tmp_path: Path, **overrides: object) -> TestClient:
    settings = Settings(_env_file=None, upload_storage_dir=tmp_path, **overrides)
    return TestClient(create_app(settings))


def test_uploads_multiple_supported_files_and_returns_metadata(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        response = client.post(
            "/api/v1/uploads",
            files=[
                ("files", ("notes.txt", b"hello filo", "text/plain")),
                ("files", ("report.pdf", b"%PDF-1.7 sample", "application/pdf")),
            ],
        )

    assert response.status_code == 201
    payload = response.json()
    assert payload["upload_id"]
    assert payload["expires_in_seconds"] == 3600
    assert len(payload["files"]) == 2
    assert payload["files"][0] == {
        "id": payload["files"][0]["id"],
        "filename": "notes.txt",
        "content_type": "text/plain",
        "size_bytes": 10,
        "extension": ".txt",
    }
    assert payload["files"][0]["id"] != payload["files"][1]["id"]
    assert "filo-uploads-" not in response.text


def test_oversized_file_is_rejected(tmp_path: Path) -> None:
    with make_client(tmp_path, upload_max_file_size_mb=1) as client:
        response = client.post(
            "/api/v1/uploads",
            files={"files": ("large.txt", b"x" * (1024 * 1024 + 1), "text/plain")},
        )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"


def test_unsupported_extension_is_rejected(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        response = client.post(
            "/api/v1/uploads",
            files={"files": ("payload.exe", b"MZ", "application/octet-stream")},
        )

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "unsupported_file_type"


def test_content_mismatch_is_rejected_and_staged_bytes_are_removed(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        response = client.post(
            "/api/v1/uploads",
            files={"files": ("image.png", b"not a png", "image/png")},
        )

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "content_type_mismatch"
    assert list(tmp_path.glob("filo-uploads-*")) == []


def test_invalid_request_and_path_traversal_are_rejected(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        missing_file = client.post("/api/v1/uploads")
        traversal = client.post(
            "/api/v1/uploads",
            files={"files": ("../notes.txt", b"safe text", "text/plain")},
        )

    assert missing_file.status_code == 422
    assert missing_file.json()["error"]["code"] == "validation_error"
    assert traversal.status_code == 400
    assert traversal.json()["error"]["code"] == "invalid_filename"


def test_upload_count_limit_is_enforced(tmp_path: Path) -> None:
    with make_client(tmp_path, upload_max_files=1) as client:
        response = client.post(
            "/api/v1/uploads",
            files=[
                ("files", ("one.txt", b"one", "text/plain")),
                ("files", ("two.txt", b"two", "text/plain")),
            ],
        )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "too_many_files"


def test_aggregate_request_limit_is_enforced(tmp_path: Path) -> None:
    with make_client(
        tmp_path,
        upload_max_file_size_mb=1,
        upload_max_total_size_mb=1,
    ) as client:
        response = client.post(
            "/api/v1/uploads",
            files=[
                ("files", ("one.txt", b"a" * (600 * 1024), "text/plain")),
                ("files", ("two.txt", b"b" * (600 * 1024), "text/plain")),
            ],
        )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "upload_too_large"


def test_temporary_storage_limit_is_enforced(tmp_path: Path) -> None:
    with make_client(tmp_path, upload_max_storage_mb=1) as client:
        first = client.post(
            "/api/v1/uploads",
            files={"files": ("first.txt", b"a" * (1024 * 1024), "text/plain")},
        )
        second = client.post(
            "/api/v1/uploads",
            files={"files": ("second.txt", b"b", "text/plain")},
        )

    assert first.status_code == 201
    assert second.status_code == 507
    assert second.json()["error"]["code"] == "temporary_storage_full"
