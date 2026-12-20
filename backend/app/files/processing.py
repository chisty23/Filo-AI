import csv
import hashlib
import io
import json
import time
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from app.config import Settings
from app.errors import ApiError
from app.uploads.models import StoredUpload

BYTES_PER_MEGABYTE = 1024 * 1024
MAX_CSV_ROWS = 100_000


@dataclass(frozen=True)
class ExtractedFile:
    upload: StoredUpload
    sha256: str
    text: str | None
    details: dict[str, Any]
    truncated: bool = False

    def model_context(self) -> dict[str, Any]:
        return {
            "id": self.upload.metadata.id,
            "filename": self.upload.metadata.filename,
            "content_type": self.upload.metadata.content_type,
            "size_bytes": self.upload.metadata.size_bytes,
            "sha256": self.sha256,
            "metadata": self.details,
            "text": self.text,
            "text_truncated": self.truncated,
        }


class LocalFileProcessor:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def inspect(self, files: list[StoredUpload]) -> list[ExtractedFile]:
        started_at = time.monotonic()
        inspected = []
        for upload in files:
            if time.monotonic() - started_at > self.settings.file_processing_timeout_seconds:
                raise ApiError(504, "file_processing_timeout", "File inspection exceeded its time limit.")
            inspected.append(self.inspect_file(upload))
        return inspected

    def inspect_file(self, upload: StoredUpload) -> ExtractedFile:
        extension = upload.metadata.extension.lower()
        file_hash = hashlib.sha256(upload.contents).hexdigest()
        details: dict[str, Any] = {"extension": extension}
        text: str | None = None
        truncated = False

        try:
            if extension in {".txt", ".md"}:
                text = self._decode_text(upload.contents)
            elif extension == ".csv":
                text = self._decode_text(upload.contents)
                details.update(self._inspect_csv(text))
            elif extension == ".json":
                value = json.loads(self._decode_text(upload.contents))
                details["json_type"] = _json_type(value)
                text = json.dumps(value, ensure_ascii=False, indent=2)
            elif extension == ".pdf":
                text, page_count, truncated = self._extract_pdf(upload.contents)
                details["page_count"] = page_count
            elif extension in {".png", ".jpg", ".jpeg", ".gif", ".webp"}:
                details.update(self._inspect_image(upload.contents))
            else:
                raise ApiError(415, "unsupported_file_type", "This file type cannot be inspected.")
        except ApiError:
            raise
        except (UnicodeDecodeError, json.JSONDecodeError, csv.Error, ValueError, PdfReadError, OSError, UnidentifiedImageError):
            raise ApiError(422, "file_unreadable", "The file could not be read safely. It may be corrupted or unsupported.") from None

        if text is not None and len(text) > self.settings.file_processing_max_text_chars:
            text = text[: self.settings.file_processing_max_text_chars]
            truncated = True
        if text is not None and not text.strip():
            raise ApiError(422, "empty_extracted_text", "The file does not contain readable text.")

        return ExtractedFile(upload=upload, sha256=file_hash, text=text, details=details, truncated=truncated)

    def convert(self, operation: str, files: list[StoredUpload], column: str | None = None) -> tuple[str, str, bytes, list[str]]:
        started_at = time.monotonic()
        if operation == "images_to_pdf":
            result = self._images_to_pdf(files)
        elif operation == "csv_to_json":
            self._require_count(files, 1)
            result = self._csv_to_json(files[0])
        elif operation == "csv_to_chart":
            self._require_count(files, 1)
            result = self._csv_to_chart(files[0], column)
        elif operation == "csv_compare":
            self._require_count(files, 2)
            result = self._csv_compare(files[0], files[1], column)
        elif operation == "json_to_csv":
            self._require_count(files, 1)
            result = self._json_to_csv(files[0])
        elif operation == "text_to_txt":
            self._require_count(files, 1)
            extracted = self.inspect_file(files[0])
            if extracted.text is None:
                raise ApiError(415, "unsupported_conversion", "This file has no extractable text.")
            result = (f"{_stem(files[0])}.txt", "text/plain", extracted.text.encode("utf-8"), [])
        elif operation == "text_to_pdf":
            self._require_count(files, 1)
            extracted = self.inspect_file(files[0])
            if extracted.text is None:
                raise ApiError(415, "unsupported_conversion", "This file has no extractable text.")
            result = self._text_to_pdf(files[0], extracted.text, extracted.truncated)
        else:
            raise ApiError(422, "unsupported_operation", "This conversion is not supported.")

        if time.monotonic() - started_at > self.settings.file_processing_timeout_seconds:
            raise ApiError(504, "file_processing_timeout", "File conversion exceeded its time limit.")
        if len(result[2]) > self.settings.file_processing_max_output_size_mb * BYTES_PER_MEGABYTE:
            raise ApiError(413, "output_too_large", "The generated file exceeds the output size limit.")
        return result

    def organize(self, operation: str, files: list[ExtractedFile]) -> dict[str, Any]:
        manifest = [
            {
                "id": item.upload.metadata.id,
                "filename": item.upload.metadata.filename,
                "extension": item.upload.metadata.extension,
                "content_type": item.upload.metadata.content_type,
                "size_bytes": item.upload.metadata.size_bytes,
                "sha256": item.sha256,
                "metadata": item.details,
            }
            for item in files
        ]
        if operation == "manifest":
            return {"operation": operation, "files": manifest}
        if operation == "group_by_type":
            groups: dict[str, list[str]] = defaultdict(list)
            for item in files:
                groups[item.upload.metadata.extension.lstrip(".").upper()].append(item.upload.metadata.filename)
            return {"operation": operation, "groups": dict(groups)}
        if operation == "find_duplicates":
            by_hash: dict[str, list[str]] = defaultdict(list)
            for item in files:
                by_hash[item.sha256].append(item.upload.metadata.filename)
            duplicates = [names for names in by_hash.values() if len(names) > 1]
            return {"operation": operation, "duplicate_groups": duplicates, "files": manifest}
        return {"operation": operation, "files": [item.model_context() for item in files]}

    def group_by_type_archive(self, files: list[StoredUpload]) -> tuple[str, str, bytes]:
        """Create a bounded ZIP copy with safe, virtual folders grouped by extension."""
        started_at = time.monotonic()
        self._require_archive_limits(files)
        output = io.BytesIO()
        used_paths: set[str] = set()
        try:
            with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
                for upload in files:
                    if time.monotonic() - started_at > self.settings.file_processing_timeout_seconds:
                        raise ApiError(504, "file_processing_timeout", "File organization exceeded its time limit.")
                    extension = upload.metadata.extension.lstrip(".").upper()
                    folder = extension if extension and all(char.isalnum() or char in "_-" for char in extension) else "OTHER"
                    # Defense in depth: archive names are always relative basenames, even if
                    # metadata ever comes from a source other than the validated upload API.
                    basename = PurePosixPath(upload.metadata.filename.replace("\\", "/")).name
                    basename = basename.strip().strip(".") or "file"
                    archive_path = _unique_archive_path(f"{folder}/{basename}", used_paths)
                    archive.writestr(archive_path, upload.contents)
                    if time.monotonic() - started_at > self.settings.file_processing_timeout_seconds:
                        raise ApiError(504, "file_processing_timeout", "File organization exceeded its time limit.")
            result = output.getvalue()
        except zipfile.BadZipFile:
            raise ApiError(422, "archive_failed", "The ZIP archive could not be created safely.") from None
        if len(result) > self.settings.file_processing_max_output_size_mb * BYTES_PER_MEGABYTE:
            raise ApiError(413, "output_too_large", "The generated file exceeds the output size limit.")
        return "filo-organized-files.zip", "application/zip", result

    def _require_archive_limits(self, files: list[StoredUpload]) -> None:
        if not files or len(files) > self.settings.file_processing_max_files:
            raise ApiError(413, "too_many_files", "The selected files exceed the file processing count limit.")
        if sum(upload.metadata.size_bytes for upload in files) > self.settings.file_processing_max_total_size_mb * BYTES_PER_MEGABYTE:
            raise ApiError(413, "processing_input_too_large", "The selected files exceed the file processing size limit.")

    def image_data_url(self, upload: StoredUpload) -> str:
        if upload.metadata.extension.lower() not in {".png", ".jpg", ".jpeg", ".gif", ".webp"}:
            raise ApiError(415, "unsupported_file_type", "Only image files can be sent for visual analysis.")
        image = self._open_image(upload.contents)
        if image.width * image.height > self.settings.file_processing_max_image_pixels:
            raise ApiError(413, "image_too_large", "The image exceeds the visual analysis pixel limit.")
        image.seek(0)
        image = ImageOps.exif_transpose(image).convert("RGB")
        image.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
        output = io.BytesIO()
        image.save(output, format="JPEG", quality=82, optimize=True)
        import base64

        return f"data:image/jpeg;base64,{base64.b64encode(output.getvalue()).decode('ascii')}"

    def _extract_pdf(self, contents: bytes) -> tuple[str, int, bool]:
        reader = PdfReader(io.BytesIO(contents), strict=False)
        if reader.is_encrypted:
            raise ApiError(422, "encrypted_pdf", "Password-protected PDFs are not supported.")
        page_count = len(reader.pages)
        if page_count > self.settings.file_processing_max_pdf_pages:
            raise ApiError(413, "pdf_too_many_pages", "The PDF exceeds the page processing limit.")
        text_parts = []
        remaining_chars = self.settings.file_processing_max_text_chars
        truncated = False
        for page_number, page in enumerate(reader.pages, start=1):
            page_text = page.extract_text() or ""
            if len(page_text) > remaining_chars:
                truncated = True
            page_text = page_text[:remaining_chars]
            if page_text.strip():
                text_parts.append(f"[Page {page_number}]\n{page_text}")
            remaining_chars -= len(page_text)
            if remaining_chars <= 0:
                break
        return "\n\n".join(text_parts), page_count, truncated

    def _inspect_image(self, contents: bytes) -> dict[str, Any]:
        image = self._open_image(contents)
        width, height = image.size
        if width * height > self.settings.file_processing_max_image_pixels:
            raise ApiError(413, "image_too_large", "The image exceeds the pixel processing limit.")
        return {"width": width, "height": height, "frames": getattr(image, "n_frames", 1), "format": image.format}

    def _open_image(self, contents: bytes) -> Image.Image:
        image = Image.open(io.BytesIO(contents))
        if image.width * image.height > self.settings.file_processing_max_image_pixels:
            image.close()
            raise ApiError(413, "image_too_large", "The image exceeds the pixel processing limit.")
        image.verify()
        image = Image.open(io.BytesIO(contents))
        return image

    def _images_to_pdf(self, files: list[StoredUpload]) -> tuple[str, str, bytes, list[str]]:
        if not files or any(file.metadata.extension.lower() not in {".png", ".jpg", ".jpeg", ".gif", ".webp"} for file in files):
            raise ApiError(415, "unsupported_conversion", "Select only supported image files for PDF conversion.")
        images: list[Image.Image] = []
        notes: list[str] = []
        try:
            total_pixels = 0
            for upload in files:
                image = self._open_image(upload.contents)
                total_pixels += image.width * image.height
                if total_pixels > self.settings.file_processing_max_image_pixels * 2:
                    image.close()
                    raise ApiError(413, "image_batch_too_large", "The combined images exceed the conversion pixel limit.")
                if getattr(image, "n_frames", 1) > 1:
                    notes.append(f"{upload.metadata.filename}: only the first frame was included.")
                image.seek(0)
                image = ImageOps.exif_transpose(image)
                if image.mode not in {"RGB", "L"}:
                    image = image.convert("RGB")
                images.append(image.copy())
            output = io.BytesIO()
            images[0].save(output, format="PDF", save_all=True, append_images=images[1:], resolution=150)
            return "images.pdf", "application/pdf", output.getvalue(), notes
        finally:
            for image in images:
                image.close()

    def _csv_to_json(self, upload: StoredUpload) -> tuple[str, str, bytes, list[str]]:
        if upload.metadata.extension.lower() != ".csv":
            raise ApiError(415, "unsupported_conversion", "CSV to JSON conversion requires a CSV file.")
        text = self._decode_text(upload.contents)
        reader = csv.DictReader(io.StringIO(text, newline=""))
        if not reader.fieldnames or any(not name.strip() for name in reader.fieldnames):
            raise ApiError(422, "invalid_csv", "The CSV must contain non-empty column headings.")
        if len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ApiError(422, "invalid_csv", "The CSV contains duplicate column headings.")
        rows = []
        for index, row in enumerate(reader, start=1):
            if index > MAX_CSV_ROWS:
                raise ApiError(413, "too_many_rows", "The CSV exceeds the row processing limit.")
            if None in row:
                raise ApiError(422, "invalid_csv", "The CSV has rows with a different number of columns.")
            rows.append(row)
        return f"{_stem(upload)}.json", "application/json", json.dumps(rows, ensure_ascii=False, indent=2).encode("utf-8"), []

    def _csv_to_chart(self, upload: StoredUpload, column: str | None = None) -> tuple[str, str, bytes, list[str]]:
        """Create a PNG bar chart showing the frequency of values in one CSV column."""
        if upload.metadata.extension.lower() != ".csv":
            raise ApiError(415, "unsupported_conversion", "CSV chart generation requires a CSV file.")

        text = self._decode_text(upload.contents)
        self._inspect_csv(text)
        reader = csv.DictReader(io.StringIO(text, newline=""))
        fieldnames = reader.fieldnames or []
        if not fieldnames:
            raise ApiError(422, "invalid_csv", "The CSV must contain column headings.")
        rows = list(reader)

        selected_column = column.strip() if isinstance(column, str) else ""
        if not selected_column:
            selected_column = next(
                (name for name in fieldnames if any(
                    value and not _is_numeric(value.strip()) for value in (row.get(name, "") for row in rows)
                )),
                fieldnames[0],
            )
        if selected_column not in fieldnames:
            raise ApiError(422, "invalid_chart_column", "The requested chart column was not found in the CSV.")

        counts = Counter((row.get(selected_column) or "").strip() or "(Missing)" for row in rows)
        if not counts:
            raise ApiError(422, "empty_csv", "The CSV has no data rows to chart.")
        ranked = counts.most_common(12)
        if len(counts) > 12:
            ranked = counts.most_common(11)
            ranked.append(("Other", sum(count for _, count in counts.most_common()[11:])))
        labels = [label[:38] for label, _ in ranked]
        values = [count for _, count in ranked]

        width, row_height = 1200, 46
        height = max(440, 210 + len(labels) * row_height)
        image = Image.new("RGB", (width, height), "#fbfcfa")
        draw = ImageDraw.Draw(image)
        font = ImageFont.load_default()
        title_font = _load_chart_title_font()
        draw.text((64, 42), f"{selected_column} distribution", fill="#20251f", font=title_font)
        draw.text((66, 92), f"{sum(values)} rows · {len(counts)} distinct values", fill="#6b7168", font=font)

        chart_left, chart_right, chart_top = 300, width - 100, 165
        chart_bottom = chart_top + len(labels) * row_height
        max_value = max(values) or 1
        for tick in range(5):
            x = chart_left + int((chart_right - chart_left) * tick / 4)
            draw.line((x, chart_top - 12, x, chart_bottom), fill="#e4e9e1", width=2)
            draw.text((x - 4, chart_bottom + 12), str(round(max_value * tick / 4)), fill="#737970", font=font)
        for index, (label, value) in enumerate(zip(labels, values)):
            y = chart_top + index * row_height
            draw.text((64, y + 10), label, fill="#3f473d", font=font)
            bar_width = max(3, int((chart_right - chart_left) * value / max_value))
            draw.rounded_rectangle((chart_left, y + 4, chart_left + bar_width, y + 31), radius=8, fill="#5b7657")
            draw.text((min(chart_left + bar_width + 12, chart_right + 12), y + 10), str(value), fill="#30382e", font=font)

        output = io.BytesIO()
        image.save(output, format="PNG", optimize=True)
        return f"{_stem(upload)}-{_stem_column(selected_column)}-chart.png", "image/png", output.getvalue(), []

    def _csv_compare(self, before_upload: StoredUpload, after_upload: StoredUpload, key_column: str | None = None) -> tuple[str, str, bytes, list[str]]:
        """Compare two CSV snapshots by a unique, non-empty key and export exact changes."""
        if any(item.metadata.extension.lower() != ".csv" for item in (before_upload, after_upload)):
            raise ApiError(415, "unsupported_conversion", "CSV comparison requires exactly two CSV files.")

        def read_rows(upload: StoredUpload) -> tuple[list[str], dict[str, dict[str, str]]]:
            text = self._decode_text(upload.contents)
            self._inspect_csv(text)
            reader = csv.DictReader(io.StringIO(text, newline=""))
            fields = list(reader.fieldnames or [])
            if not key_column or key_column not in fields:
                raise ApiError(422, "invalid_comparison_key", "Choose a key column present in both CSV files.")
            rows: dict[str, dict[str, str]] = {}
            for row_number, row in enumerate(reader, start=2):
                key = (row.get(key_column or "") or "").strip()
                if not key:
                    raise ApiError(422, "missing_comparison_key", f"The key column is missing or empty in {upload.metadata.filename} (row {row_number}).")
                if key in rows:
                    raise ApiError(422, "duplicate_comparison_key", f"The key column contains a duplicate value in {upload.metadata.filename}.")
                rows[key] = {name: (row.get(name) or "").strip() for name in fields}
            return fields, rows

        before_fields, before_rows = read_rows(before_upload)
        after_fields, after_rows = read_rows(after_upload)
        if key_column not in before_fields or key_column not in after_fields:
            raise ApiError(422, "invalid_comparison_key", "Choose a key column present in both CSV files.")
        columns = list(dict.fromkeys([*before_fields, *after_fields]))
        added = sorted(after_rows.keys() - before_rows.keys())
        removed = sorted(before_rows.keys() - after_rows.keys())
        shared = sorted(before_rows.keys() & after_rows.keys())
        changed = [(key, [name for name in columns if name != key_column and before_rows[key].get(name, "") != after_rows[key].get(name, "")]) for key in shared]
        changed = [(key, fields) for key, fields in changed if fields]
        output = io.StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=["change_type", key_column, "changed_columns", "before", "after"])
        writer.writeheader()
        for key in added:
            writer.writerow({"change_type": "added", key_column: _csv_cell(key), "changed_columns": "", "before": "", "after": _csv_cell(after_rows[key])})
        for key in removed:
            writer.writerow({"change_type": "removed", key_column: _csv_cell(key), "changed_columns": "", "before": _csv_cell(before_rows[key]), "after": ""})
        for key, differing in changed:
            writer.writerow({"change_type": "changed", key_column: _csv_cell(key), "changed_columns": _csv_cell(", ".join(differing)), "before": _csv_cell({name: before_rows[key].get(name, "") for name in differing}), "after": _csv_cell({name: after_rows[key].get(name, "") for name in differing})})
        notes = [
            f"Compared {len(before_rows)} records in {before_upload.metadata.filename} with {len(after_rows)} records in {after_upload.metadata.filename} using key column '{key_column}'.",
            f"Added: {len(added)}. Removed: {len(removed)}. Changed: {len(changed)}. Unchanged: {len(shared) - len(changed)}.",
            "Rows with missing or duplicate keys are rejected; original files are unchanged.",
        ]
        filename = f"{_stem(before_upload)}-vs-{_stem(after_upload)}-comparison.csv"
        return filename, "text/csv; charset=utf-8", output.getvalue().encode("utf-8"), notes
    def _json_to_csv(self, upload: StoredUpload) -> tuple[str, str, bytes, list[str]]:
        if upload.metadata.extension.lower() != ".json":
            raise ApiError(415, "unsupported_conversion", "JSON to CSV conversion requires a JSON file.")
        try:
            rows = json.loads(self._decode_text(upload.contents))
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ApiError(422, "invalid_json", "The JSON file is invalid.") from None
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ApiError(422, "invalid_json_shape", "JSON to CSV conversion requires a list of objects.")
        if len(rows) > MAX_CSV_ROWS:
            raise ApiError(413, "too_many_rows", "The JSON exceeds the row processing limit.")
        if any(not isinstance(key, str) for row in rows for key in row):
            raise ApiError(422, "invalid_json_shape", "Each JSON row must use string keys.")
        fieldnames = list(dict.fromkeys(key for row in rows for key in row))
        output = io.StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="raise")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: _csv_cell(row.get(key, "")) for key in fieldnames})
        return f"{_stem(upload)}.csv", "text/csv", output.getvalue().encode("utf-8"), []

    def _text_to_pdf(self, upload: StoredUpload, text: str, truncated: bool) -> tuple[str, str, bytes, list[str]]:
        output = io.BytesIO()
        document = SimpleDocTemplate(output, pagesize=letter, title=f"{_stem(upload)} prepared by Filo")
        style = getSampleStyleSheet()["BodyText"]
        style.fontName = "Helvetica"
        style.fontSize = 9
        style.leading = 12
        paragraphs = [Paragraph(escape(line) or "&nbsp;", style) for line in text.splitlines()]
        document.build(paragraphs or [Paragraph("&nbsp;", style)])
        notes = ["Source text was limited to the configured extraction character cap."] if truncated else []
        return f"{_stem(upload)}.pdf", "application/pdf", output.getvalue(), notes

    @staticmethod
    def _decode_text(contents: bytes) -> str:
        return contents.decode("utf-8-sig")

    @staticmethod
    def _inspect_csv(text: str) -> dict[str, Any]:
        reader = csv.DictReader(io.StringIO(text, newline=""))
        fieldnames = reader.fieldnames
        if not fieldnames or any(not name or not name.strip() for name in fieldnames):
            raise ApiError(422, "invalid_csv", "The CSV must contain non-empty column headings.")
        if len(set(fieldnames)) != len(fieldnames):
            raise ApiError(422, "invalid_csv", "The CSV contains duplicate column headings.")

        missing_values = {name: 0 for name in fieldnames}
        row_count = 0
        for row_count, row in enumerate(reader, start=1):
            if row_count > MAX_CSV_ROWS:
                raise ApiError(413, "too_many_rows", "The CSV exceeds the row processing limit.")
            if None in row:
                raise ApiError(422, "invalid_csv", "The CSV has rows with a different number of columns.")
            for name in fieldnames:
                value = row.get(name)
                if value is None or not value.strip():
                    missing_values[name] += 1

        return {
            "row_count": row_count,
            "columns": fieldnames,
            "missing_values": missing_values,
        }

    @staticmethod
    def _require_count(files: list[StoredUpload], required: int) -> None:
        if len(files) != required:
            raise ApiError(422, "invalid_file_count", "This conversion requires exactly one input file.")


def _is_numeric(value: str) -> bool:
    try:
        float(value)
        return True
    except (TypeError, ValueError):
        return False


def _stem_column(value: str) -> str:
    safe = "".join(character.lower() if character.isalnum() else "-" for character in value)
    return "-".join(part for part in safe.split("-") if part)[:40] or "column"


def _load_chart_title_font() -> ImageFont.ImageFont:
    try:
        return ImageFont.truetype("DejaVuSans.ttf", 30)
    except OSError:
        return ImageFont.load_default()


def _stem(upload: StoredUpload) -> str:
    stem = PurePosixPath(upload.metadata.filename).stem
    safe = "".join(character for character in stem if character.isalnum() or character in {"-", "_", " "}).strip()
    return safe[:80] or "filo_output"


def _unique_archive_path(path: str, used_paths: set[str]) -> str:
    folder, _, filename = path.partition("/")
    stem = PurePosixPath(filename).stem
    suffix = PurePosixPath(filename).suffix
    candidate = path
    number = 2
    while candidate.casefold() in used_paths:
        candidate = f"{folder}/{stem} ({number}){suffix}"
        number += 1
    used_paths.add(candidate.casefold())
    return candidate


def _json_type(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, list):
        return "array"
    if isinstance(value, (int, float)):
        return "number"
    return "string"


def _csv_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value)
    if text.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + text
    return text
