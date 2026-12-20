# Filo demo script (about 2 minutes)

Use the fictional sample dataset at `examples/users_export.csv`. Do not upload real personal or confidential files.

## 1. Start with a mixed file batch

Upload a PDF, a PNG image, and a CSV. Ask:

> Give me a short inventory of these files. Tell me what you can inspect from each one.

This demonstrates that the latest attachment batch is used and that the agent distinguishes file types.

## 2. Show document understanding

Upload a text-based PDF and ask:

> Summarize this PDF in five bullet points and mention any important limitations in the source.

For scanned/image-only PDFs, explain that OCR is not currently supported.

## 3. Show structured CSV analysis and a real output

Upload `users_export.csv` and ask:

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
- Demonstrate the CSV PNG download and the ZIP output.
- Do not claim video, Office-document, OCR, persistent cloud storage, or multi-device durability support; those are not in the current implementation.
- Keep the demo files small and non-sensitive.
- If a free AI provider is rate-limited, retry later or use a configured fallback. Do not imply that free model availability is guaranteed.
