import io
import json
from typing import Sequence

from PIL import Image
from fastapi.testclient import TestClient

from app.ai.provider import ProviderChatMessage, ProviderCompletion, ProviderToolCall
from app.config import Settings
from app.main import create_app


class CsvChartProvider:
    def __init__(self) -> None:
        self.calls = 0

    async def complete(
        self,
        messages: Sequence[ProviderChatMessage],
        *,
        max_output_tokens: int,
        tools: list[dict[str, object]] | None = None,
    ) -> ProviderCompletion:
        del max_output_tokens
        if self.calls == 0:
            self.calls += 1
            system_prompt = str(messages[0].content)
            inventory = json.loads(system_prompt.split("Attached-file inventory (metadata only): ", 1)[1])
            assert tools is not None
            convert_tool = next(item for item in tools if item["function"]["name"] == "convert_files")
            assert "csv_to_chart" in convert_tool["function"]["parameters"]["properties"]["operation"]["enum"]
            return ProviderCompletion(
                content=None,
                tool_calls=[ProviderToolCall(
                    id="create-city-chart",
                    name="convert_files",
                    arguments=json.dumps({
                        "operation": "csv_to_chart",
                        "file_ids": [inventory[0]["id"]],
                        "column": "city",
                    }),
                )],
            )
        return ProviderCompletion(content="I created a downloadable city chart.", tool_calls=[])


def test_csv_chart_tool_returns_downloadable_png(tmp_path) -> None:
    provider = CsvChartProvider()
    settings = Settings(_env_file=None, upload_storage_dir=tmp_path)
    with TestClient(create_app(settings, provider)) as client:
        contents = (
            b"name,email,city,age\n"
            b"Ayesha,a@example.com,Dhaka,24\n"
            b"Tanvir,t@example.com,Chattogram,27\n"
            b"Sakib,s@example.com,Dhaka,29\n"
            b"Nusrat,,Sylhet,22\n"
            b"Maliha,m@example.com,Dhaka,26\n"
            b"Rafi,r@example.com,Rajshahi,31\n"
            b"Farhan,f@example.com,Khulna,23\n"
            b"Unnamed,u@example.com,,25\n"
        )
        upload = client.post(
            "/api/v1/uploads",
            files={"files": ("users_export.csv", contents, "text/csv")},
        ).json()
        response = client.post("/api/v1/conversations/respond", json={"messages": [{
            "role": "user",
            "content": "Create a downloadable bar chart showing users by city.",
            "upload_id": upload["upload_id"],
            "file_ids": [upload["files"][0]["id"]],
        }]})

        assert response.status_code == 200
        body = response.json()
        assert body["operations"][0]["status"] == "succeeded"
        assert body["files"][0]["filename"] == "users_export-city-chart.png"
        download = client.get(body["files"][0]["download_url"])
        assert download.status_code == 200
        assert download.headers["content-type"].startswith("image/png")
        with Image.open(io.BytesIO(download.content)) as chart:
            assert chart.format == "PNG"
            assert chart.width == 1200


def test_csv_chart_rejects_unknown_column(tmp_path) -> None:
    import pytest
    from app.errors import ApiError
    from app.files.processing import LocalFileProcessor
    from app.uploads.models import StoredUpload, UploadedFileMetadata

    contents = b"name,city\nAda,London\n"
    upload = StoredUpload(
        metadata=UploadedFileMetadata(
            id="csv-chart-test",
            filename="users.csv",
            content_type="text/csv",
            size_bytes=len(contents),
            extension=".csv",
        ),
        contents=contents,
    )
    processor = LocalFileProcessor(Settings(_env_file=None, upload_storage_dir=tmp_path))

    with pytest.raises(ApiError) as error:
        processor.convert("csv_to_chart", [upload], "country")
    assert error.value.code == "invalid_chart_column"
