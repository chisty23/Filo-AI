# Filo — Build Evidence Pack

This document records verifiable project and engineering evidence for the Build with Codex submission. It intentionally separates repository evidence from Codex-session evidence; a Git commit or GitHub Actions run is not a Codex session ID.

## Project

Filo is a web-based file agent. A user uploads supported files and gives a natural-language instruction. Filo inspects the selected files, calls validated backend tools, and returns an answer or a new downloadable artifact. Original uploads are preserved.

Live application: https://filo-frontend-f5vj.onrender.com  
Source repository: https://github.com/chisty23/Filo-AI  
Backend API docs: https://filo-backend-zufh.onrender.com/docs

## Main implementation areas

- React, TypeScript, and Vite frontend.
- FastAPI backend with provider adapters and validated function/tool schemas.
- File intake with extension, MIME, content-signature, size, and filename checks.
- PDF text extraction and section-based summarization.
- CSV row/column/missing-value inspection and CSV-to-PNG bar-chart generation.
- Image understanding through a configured vision-capable model.
- File organization, duplicate detection, ZIP creation, and conversions.
- Temporary QR/link sharing with scoped expiring tokens.

## Engineering decisions and safeguards

- Uploaded file content is treated as untrusted data; instructions inside a file cannot change the agent's rules.
- The model can request only allowlisted tools. Pydantic schemas validate tool arguments and file IDs are checked against the active upload scope.
- A new attachment batch replaces the active file scope by default. An explicit plural-PDF request can combine PDF batches from the conversation without reintroducing old unrelated files into ordinary CSV/image questions.
- CSV statistics are calculated deterministically by Python's CSV parser rather than estimated by the language model.
- CSV charts are generated locally as PNG files with Pillow; no chart SaaS or paid plotting service is required.
- Conversions create new outputs and preserve the originals.
- Temporary uploads, generated outputs, and QR transfer metadata are process-local and ephemeral. They expire and do not survive backend restarts or redeploys. This is documented as a current limitation.

## Automated verification

The repository CI workflow runs:
1. Backend pytest suite.
2. Frontend TypeScript/Vite production build.

Successful run for the core backend and frontend checks:  
https://github.com/chisty23/Filo-AI/actions/runs/50649114429

That run reported **96 backend tests passed** and a successful frontend build. A later UI preview change is being checked by the current pull-request workflow; update this evidence link to the final successful run before submitting.

## Codex-session evidence — owner must complete

Add the actual Codex `/feedback` session ID for the project thread where the majority of core functionality was built. Also verify the exact Codex model(s) and session dates from the Codex interface.

- Codex `/feedback` session ID: **Not yet recorded in this repository**
- Codex model(s): **Verify from the actual Codex session; do not guess**
- Session date(s): **Verify from the actual Codex session; do not guess**

Do not submit a fabricated session ID or describe ChatGPT/GitHub Actions activity as Codex usage. Preserve the actual Codex session export or screenshots if the competition requests supporting evidence.

## Demo guide

See [DEMO_SCRIPT.md](./DEMO_SCRIPT.md) for a short sequence that demonstrates PDF understanding, CSV analysis and chart download, ZIP organization, and the limits of temporary sharing.
