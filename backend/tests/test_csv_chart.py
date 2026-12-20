import io

from PIL import Image

from app.config import Settings
from app.files.processing import LocalFileProcessor
from app.uploads.models import StoredUpload, UploadedFileMetadata


def test_csv_to_chart_creates_downloadable_png_for_requested_column(tmp_path) -> None:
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
    upload = StoredUpload(
        metadata=UploadedFileMetadata(
            id="csv-chart-test",
            filename="users_export.csv",
            content_type="text/csv",
            size_bytes=len(contents),
            extension=".csv",
        ),
        contents=contents,
    )
    processor = LocalFileProcessor(Settings(_env_file=None, upload_storage_dir=tmp_path))

    filename, content_type, output, notes = processor.convert("csv_to_chart", [upload], "city")

    assert filename == "users_export-city-chart.png"
    assert content_type == "image/png"
    assert output.startswith(b"\x89PNG\r\n\x1a\n")
    assert notes == []
    with Image.open(io.BytesIO(output)) as chart:
        assert chart.format == "PNG"
        assert chart.width == 1200
        assert chart.height >= 440


def test_csv_to_chart_rejects_unknown_column(tmp_path) -> None:
    import pytest
    from app.errors import ApiError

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
