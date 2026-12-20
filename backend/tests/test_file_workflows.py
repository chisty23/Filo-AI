import io
import json
from pathlib import Path
from typing import Sequence

from PIL import Image
from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from app.ai.provider import ProviderChatMessage, ProviderCompletion, ProviderToolCall
from app.config import Settings
from app.main import create_app


def _pdf_bytes(text: str) -> bytes:
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer, pagesize=letter)
    page.drawString(60, 740, text)
    page.save()
    return buffer.getvalue()


def _png_bytes(color: str = "red") -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (24, 18), color).save(buffer, format="PNG")
    return buffer.getvalue()


class WorkflowProvider:
    def __init__(self, operation: str = "csv_to_json", tool_name: str = "convert_files") -> None:
        self.operation = operation
        self.tool_name = tool_name
        self.calls = 0
        self.tool_result_text = ""

    async def complete(
        self,
        messages: Sequence[ProviderChatMessage],
        *,
        max_output_tokens: int,
        tools: list[dict[str, object]] | None = None,
    ) -> ProviderCompletion:
        self.calls += 1
        if self.calls == 1:
            ids = json.loads(str(messages[0].content).split("Attached-file inventory (metadata only): ", 1)[1])
            return ProviderCompletion(
                content=None,
                tool_calls=[ProviderToolCall(
                    id="call-1",
                    name=self.tool_name,
                    arguments=json.dumps({"operation": self.operation, "file_ids": [item["id"] for item in ids]}),
                )],
            )
        self.tool_result_text += str(messages[-1].content)
        return ProviderCompletion(content="The conversion is complete.", tool_calls=[])


def _client(tmp_path: Path, provider: WorkflowProvider | None = None) -> TestClient:
    settings = Settings(_env_file=None, upload_storage_dir=tmp_path)
    return TestClient(create_app(settings, provider or WorkflowProvider()))


def test_extracts_text_csv_json_pdf_and_image_metadata(tmp_path: Path) -> None:
    provider = WorkflowProvider("summarize", "inspect_files")
    with _client(tmp_path, provider) as client:
        for filename, data, mime in [
            ("note.md", b"hello markdown", "text/markdown"),
            ("rows.csv", b"name,age\nAda,36\n", "text/csv"),
            ("data.json", b"{\"ok\":true}", "application/json"),
            ("report.pdf", _pdf_bytes("PDF extraction works"), "application/pdf"),
            ("photo.png", _png_bytes(), "image/png"),
        ]:
            provider.calls = 0
            upload = client.post("/api/v1/uploads", files={"files": (filename, data, mime)}).json()
            result = client.post("/api/v1/conversations/respond", json={"messages": [
                {"role": "user", "content": "Summarize this file", "upload_id": upload["upload_id"], "file_ids": [upload["files"][0]["id"]]},
            ]})
            assert result.status_code == 200
            assert result.json()["operations"][0]["status"] == "succeeded"
    assert "PDF extraction works" in provider.tool_result_text


def test_successful_csv_conversion_returns_downloadable_output(tmp_path: Path) -> None:
    provider = WorkflowProvider()
    with _client(tmp_path, provider) as client:
        upload = client.post("/api/v1/uploads", files={"files": ("people.csv", b"name,age\nAda,36\n", "text/csv")}).json()
        response = client.post("/api/v1/conversations/respond", json={"messages": [
            {"role": "user", "content": "Convert this CSV to JSON", "upload_id": upload["upload_id"], "file_ids": [upload["files"][0]["id"]]},
        ]})
        assert response.status_code == 200
        body = response.json()
        assert body["operations"][0]["status"] == "succeeded"
        assert provider.calls == 2
        downloaded = client.get(body["files"][0]["download_url"])

    assert downloaded.status_code == 200
    assert json.loads(downloaded.content) == [{"name": "Ada", "age": "36"}]


def test_invalid_file_id_is_rejected(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        response = client.post("/api/v1/conversations/respond", json={"messages": [
            {"role": "user", "content": "Read this", "upload_id": "a" * 43, "file_ids": ["b" * 43]},
        ]})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "invalid_file_id"


def test_unsupported_and_corrupted_files_fail_safely(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        bad_pdf = client.post("/api/v1/uploads", files={"files": ("bad.pdf", b"%PDF-1.7 broken", "application/pdf")}).json()
        response = client.post("/api/v1/conversations/respond", json={"messages": [
            {"role": "user", "content": "Summarize", "upload_id": bad_pdf["upload_id"], "file_ids": [bad_pdf["files"][0]["id"]]},
        ]})
    assert response.status_code == 200
    assert response.json()["operations"][0]["status"] == "failed"
    assert "filo-uploads-" not in response.text


def test_image_to_pdf_conversion_and_invalid_conversion(tmp_path: Path) -> None:
    provider = WorkflowProvider("images_to_pdf")
    with _client(tmp_path, provider) as client:
        upload = client.post("/api/v1/uploads", files={"files": ("photo.png", _png_bytes(), "image/png")}).json()
        response = client.post("/api/v1/conversations/respond", json={"messages": [
            {"role": "user", "content": "Make a PDF", "upload_id": upload["upload_id"], "file_ids": [upload["files"][0]["id"]]},
        ]})
        assert response.json()["operations"][0]["status"] == "succeeded"
        output = client.get(response.json()["files"][0]["download_url"])
    assert output.status_code == 200 and output.content.startswith(b"%PDF")


def test_json_to_csv_and_text_to_pdf_conversions(tmp_path: Path) -> None:
    with _client(tmp_path, WorkflowProvider("json_to_csv")) as client:
        upload = client.post("/api/v1/uploads", files={"files": ("people.json", b"[{\"name\":\"Ada\",\"age\":36}]", "application/json")}).json()
        response = client.post("/api/v1/conversations/respond", json={"messages": [
            {"role": "user", "content": "Convert to CSV", "upload_id": upload["upload_id"], "file_ids": [upload["files"][0]["id"]]},
        ]})
        csv_output = client.get(response.json()["files"][0]["download_url"])
    assert csv_output.status_code == 200
    assert csv_output.text == "name,age\r\nAda,36\r\n"

    with _client(tmp_path, WorkflowProvider("text_to_pdf")) as client:
        upload = client.post("/api/v1/uploads", files={"files": ("note.txt", b"Prepared text", "text/plain")}).json()
        response = client.post("/api/v1/conversations/respond", json={"messages": [
            {"role": "user", "content": "Make PDF", "upload_id": upload["upload_id"], "file_ids": [upload["files"][0]["id"]]},
        ]})
        pdf_output = client.get(response.json()["files"][0]["download_url"])
    assert pdf_output.status_code == 200 and pdf_output.content.startswith(b"%PDF")


def test_empty_readable_text_fails_as_operation(tmp_path: Path) -> None:
    provider = WorkflowProvider("summarize", "inspect_files")
    with _client(tmp_path, provider) as client:
        upload = client.post("/api/v1/uploads", files={"files": ("blank.txt", b"  \n", "text/plain")}).json()
        response = client.post("/api/v1/conversations/respond", json={"messages": [
            {"role": "user", "content": "Summarize", "upload_id": upload["upload_id"], "file_ids": [upload["files"][0]["id"]]},
        ]})
    assert response.status_code == 200
    assert response.json()["operations"][0]["status"] == "failed"


def test_duplicate_detection_uses_file_hashes_and_returns_manifest(tmp_path: Path) -> None:
    provider = WorkflowProvider("find_duplicates", "organize_files")
    with _client(tmp_path, provider) as client:
        upload = client.post("/api/v1/uploads", files=[
            ("files", ("first.txt", b"same bytes", "text/plain")),
            ("files", ("second.txt", b"same bytes", "text/plain")),
        ]).json()
        response = client.post("/api/v1/conversations/respond", json={"messages": [
            {"role": "user", "content": "Find duplicates", "upload_id": upload["upload_id"], "file_ids": [item["id"] for item in upload["files"]]},
        ]})
        assert response.status_code == 200
        result = response.json()
        assert result["operations"][0]["status"] == "succeeded"
        manifest = client.get(result["files"][0]["download_url"])
    assert manifest.status_code == 200
    assert json.loads(manifest.content)["duplicate_groups"] == [["first.txt", "second.txt"]]


def test_invalid_tool_arguments_are_reported_as_failed_operation(tmp_path: Path) -> None:
    class InvalidToolProvider(WorkflowProvider):
        async def complete(self, messages: Sequence[ProviderChatMessage], *, max_output_tokens: int, tools: list[dict[str, object]] | None = None) -> ProviderCompletion:
            if self.calls == 0:
                self.calls += 1
                return ProviderCompletion(content=None, tool_calls=[ProviderToolCall(id="bad", name="convert_files", arguments='{"operation":"delete","file_ids":["bad"]}')])
            self.calls += 1
            return ProviderCompletion(content="", tool_calls=[])

    with _client(tmp_path, InvalidToolProvider()) as client:
        upload = client.post("/api/v1/uploads", files={"files": ("x.txt", b"keep", "text/plain")}).json()
        response = client.post("/api/v1/conversations/respond", json={"messages": [
            {"role": "user", "content": "Do something", "upload_id": upload["upload_id"], "file_ids": [upload["files"][0]["id"]]},
        ]})
    assert response.status_code == 200
    assert response.json()["operations"][0]["status"] == "failed"
    assert response.json()["files"] == []

