import base64
import io
import time
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app.config import Settings
from app.main import create_app


def _client(tmp_path: Path, **overrides: object) -> TestClient:
    settings = Settings(_env_file=None, upload_storage_dir=tmp_path, **overrides)
    return TestClient(create_app(settings))


def _upload(client: TestClient, filename: str, content: bytes = b"transfer bytes") -> dict[str, object]:
    response = client.post("/api/v1/uploads", files={"files": (filename, content, "text/plain")})
    assert response.status_code == 201
    return response.json()


def _create(client: TestClient, upload: dict[str, object], file_index: int = 0) -> dict[str, object]:
    file = upload["files"][file_index]  # type: ignore[index]
    response = client.post("/api/v1/transfers", json={"files": [{
        "kind": "upload",
        "upload_id": upload["upload_id"],
        "file_id": file["id"],
    }]})
    assert response.status_code == 201
    return response.json()


def test_transfer_creation_generates_qr_and_scoped_link(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        upload = _upload(client, "notes.txt")
        transfer = _create(client, upload)
        token = str(transfer["share_url"]).rsplit("/", 1)[1]
        manifest = client.get(f"/api/v1/transfers/{token}")

    qr_data_url = str(transfer["qr_code_data_url"])
    png = base64.b64decode(qr_data_url.removeprefix("data:image/png;base64,"))
    image = Image.open(io.BytesIO(png))
    assert png.startswith(b"\x89PNG\r\n\x1a\n") and image.width > 100
    assert transfer["share_url"].startswith("http://localhost:5173/transfer/")
    assert transfer["expires_in_seconds"] == 1800
    assert manifest.status_code == 200
    assert manifest.json()["files"][0]["filename"] == "notes.txt"
    assert upload["files"][0]["id"] not in manifest.text  # type: ignore[index]


def test_individual_download_and_file_scope(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        upload = _upload(client, "notes.txt")
        transfer = _create(client, upload)
        file_url = transfer["files"][0]["download_url"]
        downloaded = client.get(file_url)
        outside_scope = client.get(str(file_url).rsplit("/", 1)[0] + "/" + "A" * 16)

    assert downloaded.status_code == 200
    assert downloaded.content == b"transfer bytes"
    assert outside_scope.status_code == 404


def test_multi_file_zip_download(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        first = _upload(client, "same.txt", b"first")
        second = _upload(client, "same.txt", b"second")
        response = client.post("/api/v1/transfers", json={"files": [
            {"kind": "upload", "upload_id": first["upload_id"], "file_id": first["files"][0]["id"]},  # type: ignore[index]
            {"kind": "upload", "upload_id": second["upload_id"], "file_id": second["files"][0]["id"]},  # type: ignore[index]
        ]})
        token = response.json()["share_url"].rsplit("/", 1)[1]
        archive_response = client.get(f"/api/v1/transfers/{token}/download.zip")

    assert response.status_code == 201
    assert archive_response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(archive_response.content)) as archive:
        assert archive.namelist() == ["same.txt", "same (2).txt"]
        assert archive.read("same.txt") == b"first"
        assert archive.read("same (2).txt") == b"second"


def test_invalid_source_ids_and_ordinary_file_ids_cannot_download(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        upload = _upload(client, "notes.txt")
        invalid = client.post("/api/v1/transfers", json={"files": [{
            "kind": "upload", "upload_id": upload["upload_id"], "file_id": "X" * 43,
        }]})
        file_id = upload["files"][0]["id"]  # type: ignore[index]
        ordinary_download = client.get(f"/api/v1/outputs/{file_id}/download")
    assert invalid.status_code == 404
    assert ordinary_download.status_code == 404


def test_revoked_transfer_is_unavailable(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        transfer = _create(client, _upload(client, "notes.txt"))
        token = transfer["share_url"].rsplit("/", 1)[1]
        revoked = client.delete(f"/api/v1/transfers/{token}")
        recipient = client.get(f"/api/v1/transfers/{token}")
    assert revoked.status_code == 204
    assert recipient.status_code == 404


def test_expired_transfer_is_unavailable(tmp_path: Path) -> None:
    with _client(tmp_path, transfer_ttl_minutes=1) as client:
        transfer = _create(client, _upload(client, "notes.txt"))
        token = transfer["share_url"].rsplit("/", 1)[1]
        service = client.app.state.transfer_service
        record = service._sessions_by_token_hash[service._token_hash(token)]
        record.expires_monotonic = time.monotonic() - 1
        response = client.get(f"/api/v1/transfers/{token}")
    assert response.status_code == 404


def test_transfer_download_limit_is_enforced(tmp_path: Path) -> None:
    with _client(tmp_path, transfer_max_downloads=1) as client:
        transfer = _create(client, _upload(client, "notes.txt"))
        token = transfer["share_url"].rsplit("/", 1)[1]
        url = transfer["files"][0]["download_url"]
        first = client.get(url)
        second = client.get(url)
    assert first.status_code == 200
    assert second.status_code == 429
    assert second.json()["error"]["code"] == "transfer_download_limit"


def test_generated_file_can_be_transferred_without_public_file_id_download(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        upload = _upload(client, "notes.txt")
        generated = client.app.state.file_intake
        # Create an output through the same process-owned storage used by AI workflows.
        import asyncio

        output = asyncio.run(generated.store_generated_file(filename="prepared.txt", content_type="text/plain", contents=b"prepared"))
        response = client.post("/api/v1/transfers", json={"files": [{"kind": "generated", "file_id": output.id}]})
        token = response.json()["share_url"].rsplit("/", 1)[1]
        download = client.get(response.json()["files"][0]["download_url"])
        direct_by_id = client.get(f"/api/v1/outputs/{output.id}/download")

    assert response.status_code == 201
    assert download.status_code == 200 and download.content == b"prepared"
    assert direct_by_id.status_code == 404

