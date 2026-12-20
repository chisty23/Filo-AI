# Filo — Submission Description

## Short description

Filo is a web-based AI file agent that turns natural-language instructions into useful file work: understanding documents, analyzing structured data, comparing datasets, organizing uploads, converting formats, and preparing files for sharing.

## The problem

People receive files in different formats and repeatedly switch between apps to inspect, summarize, rename, group, convert, and share them. A normal chat answer may explain what to do, but it often leaves the user to perform the file operations manually.

## The solution

Filo combines a conversational interface with validated file-processing tools. Users upload supported files and describe the outcome they want. The agent selects relevant files, calls backend tools, and returns answers or new downloadable files.

Examples:
- Compare two CSV exports by a shared unique key and generate a row-level change report.
- Summarize a long text-based PDF.
- Inspect a CSV and report exact row counts, columns, and missing values.
- Create a downloadable PNG bar chart from a selected CSV column.
- Find duplicate files and organize a copy of a mixed upload into a ZIP.
- Convert images into a PDF or CSV data into JSON.
- Create a temporary QR/link handoff for selected files.

## What makes it different

Filo is designed around completing file tasks, not only answering questions about file contents. Its AI agent can invoke explicit tools, while deterministic backend code handles operations that should not be guessed, such as CSV statistics, record-level comparisons, file grouping, conversions, and duplicate hashing. Generated outputs are returned as downloadable artifacts, and generated images can be previewed in the conversation.

The CSV comparison demo is end-to-end: the sample files are loaded and uploaded through the normal workflow, the backend computes the differences, and Filo returns a downloadable result. The UI does not hardcode the expected answer.

## Technology

- Frontend: React, TypeScript, Vite.
- Backend: Python, FastAPI, Pydantic.
- AI: backend-side model integration with tool/function calling.
- File processing: Pillow, pypdf, ReportLab, Python standard library.
- Deployment: Render static site and web service.

## How to try it

1. Open the live frontend: https://filo-frontend-f5vj.onrender.com
2. Select **Run live sample comparison** under **Compare two spreadsheets** to run the prepared end-to-end CSV workflow.
3. Download the generated comparison CSV and inspect its added, removed, changed, and unchanged records.
4. Upload the included [sample CSV](../examples/users_export.csv), ask for row counts and missing values, then ask Filo to create a downloadable chart.
5. Try the other workflows in [the demo script](DEMO_SCRIPT.md).

## Current limitations

The current upload allowlist supports TXT, Markdown, CSV, JSON, PDF, PNG, JPEG, GIF, and WebP. Video, audio, Office documents, archives, and scanned-PDF OCR are not supported. Uploads, generated files, and QR transfer sessions use temporary process-local storage and may stop working after a backend restart or redeploy. Browser chat history is stored locally in that browser; it is not cross-device or server-side conversation memory. The live demo may sleep when the free hosting service is idle.
