# Filo demo script (about 2 minutes)

Use the fictional sample datasets included with the app. Do not upload real personal or confidential files.

## 1. Start with the one-click live comparison

Open the live app and select **Run live sample comparison** under **Compare two spreadsheets**. Filo loads two small sample CSV files, uploads them through the normal file intake flow, and runs the real deterministic comparison operation.

The expected result is:
- Added: 1 record (`1006`)
- Removed: 1 record (`1003`)
- Changed: 2 records (`1002` and `1005`)
- Unchanged: 2 records (`1001` and `1004`)

Download the generated comparison CSV. The output includes the change type, record key, changed columns, and before/after values. The counts are computed by the backend from the sample files; they are not hardcoded in the interface.

## 2. Show document understanding

Upload a text-based PDF and ask:

> Summarize this PDF in five bullet points and mention any important limitations in the source.

For scanned/image-only PDFs, explain that OCR is not currently supported.

## 3. Show structured CSV analysis and a real output

Upload `examples/users_export.csv` and ask:

> How many data rows are there? List the columns and count missing values in each column.

Then ask:

> Create a downloadable bar chart showing the number of users in each city. Use the city column.

Filo should return a PNG chart download. It can also convert CSV to JSON.

## 4. Show a file workflow

Upload several small files and ask:

> Create a ZIP copy grouped into folders by file type. Keep my original files unchanged.

Download the generated ZIP and inspect its folder structure.

## 5. Explain sharing honestly

If demonstrating QR transfer, use only test files and explain that links are temporary and process-local. They can stop working after a backend restart or redeploy.

## Submission notes

- Show the live app, not only screenshots.
- Lead with the one-click CSV comparison because it demonstrates an end-to-end workflow without requiring judges to prepare files.
- Demonstrate the CSV PNG download and the ZIP output.
- Do not claim video, Office-document, OCR, persistent cloud storage, or multi-device durability support; those are not in the current implementation.
- Keep the demo files small and non-sensitive.
- If a free AI provider is rate-limited, retry later or use a configured fallback. Do not imply that free model availability is guaranteed.
