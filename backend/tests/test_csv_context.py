import json
from pathlib import Path
from typing import Sequence

from fastapi.testclient import TestClient

from app.ai.provider import ProviderChatMessage, ProviderCompletion, ProviderToolCall
from app.config import Settings
from app.main import create_app


def _png_bytes() -> bytes:
    # A valid tiny PNG, so the upload path validates it as an image.
    import io
    from PIL import Image

    output = io.BytesIO()
    Image.new("RGB", (2, 2), "blue").save(output, format="PNG")
    return output.getvalue()


def _pdf_bytes() -> bytes:
    import io
    from reportlab.pdfgen import canvas

    output = io.BytesIO()
    page = canvas.Canvas(output)
    page.drawString(40, 750, "Old PDF context must not leak into the CSV request.")
    page.save()
    return output.getvalue()


class CsvInspectionProvider:
    def __init__(self) -> None:
        self.calls: list[list[ProviderChatMessage]] = []
        self.inventory: list[dict[str, object]] = []
        self.inspection_result: dict[str, object] | None = None

    async def complete(
        self,
        messages: Sequence[ProviderChatMessage],
        *,
        max_output_tokens: int,
        tools: list[dict[str, object]] | None = None,
    ) -> ProviderCompletion:
        del max_output_tokens, tools
        current = list(messages)
        self.calls.append(current)
        if len(self.calls) == 1:
            system_prompt = str(current[0].content)
            marker = "Attached-file inventory (metadata only): "
            self.inventory = json.loads(system_prompt.split(marker, 1)[1])
            return ProviderCompletion(
                content=None,
                tool_calls=[
                    ProviderToolCall(
                        id="inspect-current-csv",
                        name="inspect_files",
                        arguments=json.dumps({
                            "operation": "answer",
                            "file_ids": [item["id"] for item in self.inventory],
                            "question": "Count users, list columns, and count missing values.",
                        }),
                    )
                ],
            )
        tool_message = next(message for message in reversed(current) if message.role == "tool")
        self.inspection_result = json.loads(str(tool_message.content))
        return ProviderCompletion(content="CSV inspection completed.", tool_calls=[])


def test_latest_csv_attachment_replaces_previous_image_and_pdf_context(tmp_path: Path) -> None:
    provider = CsvInspectionProvider()
    settings = Settings(_env_file=None, upload_storage_dir=tmp_path)
    client = TestClient(create_app(settings, provider))

    with client:
        image_upload = client.post(
            "/api/v1/uploads",
            files={"files": ("profile.png", _png_bytes(), "image/png")},
        ).json()
        pdf_upload = client.post(
            "/api/v1/uploads",
            files={"files": ("old-notes.pdf", _pdf_bytes(), "application/pdf")},
        ).json()
        csv_upload = client.post(
            "/api/v1/uploads",
            files={"files": (
                "users_export.csv",
                b"name,email,city\\nAda,ada@example.com,London\\nGrace,,New York\\nLinus,linus@example.com,\\nKen,,Seattle\\n",
                "text/csv",
            )},
        ).json()

        response = client.post(
            "/api/v1/conversations/respond",
            json={"messages": [
                {
                    "role": "user",
                    "content": "Describe this image.",
                    "upload_id": image_upload["upload_id"],
                    "file_ids": [image_upload["files"][0]["id"]],
                },
                {"role": "assistant", "content": "Image description."},
                {
                    "role": "user",
                    "content": "Summarize this PDF.",
                    "upload_id": pdf_upload["upload_id"],
                    "file_ids": [pdf_upload["files"][0]["id"]],
                },
                {"role": "assistant", "content": "PDF summary."},
                {
                    "role": "user",
                    "content": "How many users are in this CSV? List the columns and calculate missing values in each column.",
                    "upload_id": csv_upload["upload_id"],
                    "file_ids": [csv_upload["files"][0]["id"]],
                },
            ]},
        )

    assert response.status_code == 200
    assert [item["filename"] for item in provider.inventory] == ["users_export.csv"]
    assert "profile.png" not in str(provider.calls[0])
    assert "old-notes.pdf" not in str(provider.calls[0])
    assert provider.inspection_result is not None
    metadata = provider.inspection_result["data"]["files"][0]["metadata"]
    assert metadata["row_count"] == 4
    assert metadata["columns"] == ["name", "email", "city"]
    assert metadata["missing_values"] == {"name": 0, "email": 2, "city": 1}
