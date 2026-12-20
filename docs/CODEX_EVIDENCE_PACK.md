# Filo — Build Evidence Pack

This document records verifiable project and engineering evidence for the Build with Codex submission. It separates repository evidence from Codex-session evidence; a Git commit or GitHub Actions run is not a Codex session ID.

## Project

Filo is a web-based AI file agent. A user uploads supported files and gives a natural-language instruction. Filo inspects the selected files, calls validated backend tools, and returns an answer or a new downloadable artifact. Original uploads are preserved.

Live application: https://filo-frontend-f5vj.onrender.com  
Source repository: https://github.com/chisty23/Filo-AI  
Backend API docs: https://filo-backend-zufh.onrender.com/docs

## Main implementation areas

- React, TypeScript, and Vite frontend.
- FastAPI backend with provider adapters and validated function/tool schemas.
- File intake with extension, MIME, content-signature, size, and filename checks.
- PDF text extraction and section-based summarization.
- CSV row/column/missing-value inspection and CSV-to-PNG bar-chart generation.
- Deterministic comparison of two CSV datasets by a shared unique key, with added, removed, changed, and unchanged records exported to a downloadable CSV.
- Grounded cross-file answers with source references only when the source location is actually available.
- Image understanding through a configured vision-capable model.
- File organization, duplicate detection, ZIP creation, and conversions.
- Temporary QR/link sharing with scoped expiring tokens.
- Browser-local chat history across refreshes in the same browser.

## Judge-ready workflows

### One-click CSV comparison

The welcome screen includes **Run live sample comparison** under **Compare two spreadsheets**. It loads two fictional CSV files, uploads them through the normal intake endpoint, and invokes the deterministic backend comparison tool.

Expected fixture result:
- Added: 1 record.
- Removed: 1 record.
- Changed: 2 records.
- Unchanged: 2 records.

The counts are computed from uploaded CSV contents by the backend, not hardcoded into the UI. The resulting CSV includes the change type, key, changed columns, and before/after values.

Implementation: [PR #8](https://github.com/chisty23/Filo-AI/pull/8)  
CI: [GitHub Actions run #27](https://github.com/chisty23/Filo-AI/actions/runs/50658401661)  
Live Render deployment: `dep-dck17lcs728c73cbkh2g` — confirmed live for commit `c2c5d3d5d3da4d93f019b48d042979b442d16681`.

### One-click CSV chart

The welcome screen includes **Generate sample city chart** under **Create a chart**. It uploads a fictional CSV through the normal file intake flow, invokes the deterministic chart operation for the `city` column, and returns a real PNG artifact with preview and download.

Implementation: [PR #11](https://github.com/chisty23/Filo-AI/pull/11)  
CI: [GitHub Actions run #33](https://github.com/chisty23/Filo-AI/actions/runs/50658683819)  
Live Render deployment: `dep-dck18sou01pc73eoeadg` — confirmed live for commit `7f1c37769c730fb76379f1700ec25fa4b129a57a`.

## Engineering decisions and safeguards

- Uploaded file content is treated as untrusted data; instructions inside a file cannot change the agent's rules.
- The model can request only allowlisted tools. Pydantic schemas validate tool arguments and file IDs are checked against the active upload scope.
- A new attachment batch replaces the active file scope by default. An explicit plural-PDF request can combine PDF batches from the conversation without reintroducing old unrelated files into ordinary CSV/image questions.
- CSV statistics and record comparisons are calculated deterministically by Python rather than estimated by the language model.
- CSV charts are generated locally as PNG files with Pillow; no chart SaaS or paid plotting service is required.
- Conversions create new outputs and preserve the originals.
- Temporary uploads, generated outputs, and QR transfer metadata are process-local and ephemeral. They expire and do not survive backend restarts or redeploys. Browser chat history is stored in that browser only; it is not server-side or cross-device memory. These are current limitations.

## Automated verification

The repository CI workflow runs:
1. Backend pytest suite.
2. Frontend TypeScript/Vite production build.

Recent successful runs:
- [One-click CSV chart — run #33](https://github.com/chisty23/Filo-AI/actions/runs/50658683819). Backend tests and frontend production build passed.
- [One-click CSV comparison — run #27](https://github.com/chisty23/Filo-AI/actions/runs/50658401661). Both jobs passed.
- [Browser-local chat history — run #26](https://github.com/chisty23/Filo-AI/actions/runs/50657783291). Both jobs passed.
- [Grounded cross-file answers — run #25](https://github.com/chisty23/Filo-AI/actions/runs/50657009338). Both jobs passed.
- [CSV comparison backend — run #22](https://github.com/chisty23/Filo-AI/actions/runs/50656427055). Both jobs passed.

## Codex-session evidence — owner must complete

Add the actual Codex `/feedback` session ID for the project thread where the majority of core functionality was built. Verify the exact Codex model(s) and session dates from the Codex interface.

- Codex `/feedback` session ID: **Not yet recorded in this repository**
- Codex model(s): **Verify from the actual Codex session; do not guess**
- Session date(s): **Verify from the actual Codex session; do not guess**

Do not fabricate a session ID or describe ChatGPT/GitHub Actions activity as Codex usage. Preserve the actual Codex session export or screenshots if the competition requests supporting evidence.

## Demo guide

See [DEMO_SCRIPT.md](./DEMO_SCRIPT.md) for the one-click CSV comparison, chart generation, PDF understanding, CSV analysis, ZIP organization, and limits of temporary sharing.
