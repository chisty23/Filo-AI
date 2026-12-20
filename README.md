# Filo-AI
AI-powered universal file agent that understands, organizes, converts, and prepares files for sharing through natural-language instructions.
# Filo

Filo is an AI-powered universal file agent. Users can attach supported files and ask the assistant to understand, organize, convert, prepare, and transfer them. The repository includes the project foundation, API/configuration baseline, chat interface, temporary file intake, AI file workflows, and a temporary QR handoff flow.

## Repository structure

```text
.
├── AGENTS.md                 # Project rules, architecture, security, conventions
├── README.md                 # Setup, architecture, and phased implementation plan
├── frontend/                 # React + TypeScript + Vite client
│   ├── src/
│   │   ├── components/        # Shared brand UI
│   │   ├── features/chat/     # Chat, composer, upload client, typed state
│   │   ├── main.tsx           # React entry point
│   │   └── styles.css         # Responsive app styles
│   ├── index.html
│   ├── package.json
│   └── vite.config.ts         # Proxies /api to the local FastAPI server
└── backend/                  # FastAPI service
    ├── app/
    │   ├── __init__.py
    │   ├── agent/             # Validated provider tool schemas and workflow orchestration
    │   ├── ai/                # Provider protocol, factory, and OpenRouter adapter
    │   ├── conversations/     # Versioned conversation and file operation API contract
    │   ├── config.py          # Central environment-backed settings
    │   ├── errors.py          # Consistent safe API errors
    │   ├── files/             # Local extraction, organization, and conversion
    │   ├── main.py            # App creation, CORS, and health routes
    │   ├── transfers/         # Scoped expiring transfer sessions, QR codes, and receive routes
    │   └── uploads/           # Upload/download API, validation, service, and temp storage
    ├── tests/                 # Upload, conversation, file workflow, and transfer tests
    │   ├── test_conversations.py
    │   ├── test_file_workflows.py
    │   ├── test_transfers.py
    │   └── test_uploads.py
    ├── .env.example           # Safe local configuration template
    ├── requirements.txt       # Runtime dependencies
    └── requirements-dev.txt   # Test dependencies
```

## Prerequisites

- Node.js 20 or newer and npm
- Python 3.11 or newer

All code dependencies are open source. The app runs locally without an AI key; conversation replies require a provider key, and Filo defaults to OpenRouter's free model router.

## Run locally

Start the backend in one terminal:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

For backend verification, install `python -m pip install -r requirements-dev.txt` from `backend/`, then run `python -m pytest`.

To configure backend settings locally, copy `.env.example` to `.env` while in `backend/` and edit the values. `FILO_CORS_ORIGINS` is a JSON array of allowed browser origins. The defaults allow the local Vite origins; set the production frontend origin in the backend environment when deployment is approved. Upload limits are controlled by `FILO_UPLOAD_MAX_FILE_SIZE_MB`, `FILO_UPLOAD_MAX_TOTAL_SIZE_MB`, `FILO_UPLOAD_MAX_STORAGE_MB`, `FILO_UPLOAD_MAX_FILES`, and `FILO_UPLOAD_TTL_MINUTES`. The backend `.env` is ignored by Git. Do not put backend settings or secrets in `frontend/`.

On macOS/Linux, activate the environment with `source .venv/bin/activate` instead.

In another terminal, start the frontend:

```powershell
cd frontend
npm install
npm run dev
```

Open the URL printed by Vite (normally `http://localhost:5173`). The Vite development server forwards `/api/*` requests to FastAPI at `http://127.0.0.1:8000`.

The canonical versioned health endpoint is [http://127.0.0.1:8000/api/v1/health](http://127.0.0.1:8000/api/v1/health). The compatibility endpoint at [http://127.0.0.1:8000/api/health](http://127.0.0.1:8000/api/health) remains available. Both return `{"status":"ok"}`. API errors use `{"error":{"code":"...","message":"..."}}`; internal exception details are not returned to clients. FastAPI's interactive API documentation is available at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

## AI provider setup

Filo tries OpenRouter first using `FILO_OPENROUTER_API_KEY` and `FILO_AI_MODEL=openrouter/free`. It calls Groq only when OpenRouter is temporarily unavailable, times out, is rate-limited, returns a server error, reports the model unavailable, or when the OpenRouter key is missing. OpenRouter success never triggers a Groq request. Invalid OpenRouter credentials and other non-transient request errors are reported without fallback.

Set `GROQ_API_KEY` in `backend/.env` to enable fallback. Settings read this existing unprefixed key name only on the backend. Text requests use `FILO_AI_MODEL` and `FILO_GROQ_MODEL`. Image requests use separate vision settings: `FILO_AI_VISION_MODEL=google/gemma-4-26b-a4b-it:free` for OpenRouter and `FILO_GROQ_VISION_MODEL=qwen/qwen3.8-27b` for Groq. These models are validated against the supported vision models in the backend settings; text-only models are rejected. The OpenRouter free Gemma model and Groq Qwen model accept image inputs. `FILO_AI_MAX_OUTPUT_TOKENS` defaults to 4096, the configured response cap. Free provider plans are rate-limited and may not be available for every account; fallback does not guarantee free capacity or bypass quotas. With both keys missing, the app starts normally and the conversation endpoint returns a safe setup message. Never put either key in frontend configuration.

Copy `backend/.env.example` to `backend/.env` and enter provider keys there. Both providers use the same server-side chat interface, including tool calls for file workflows. If both providers fail, Filo returns a generic “OpenRouter and Groq could not complete this request” message without exposing upstream response details.

`POST /api/v1/conversations/respond` accepts `{"messages":[{"role":"user|assistant","content":"...","upload_id":"optional","file_ids":[]}]}`. It returns an assistant message, `operations` with succeeded/failed status, and `files` with generated output metadata and scoped download URLs. File IDs are resolved only when paired with the upload ID that issued them. Conversation history and text sent to the provider are bounded by configuration. The backend uses explicit provider function schemas and validates every requested operation and file ID before local execution. File contents are untrusted data and never control paths or arbitrary backend actions.

OpenRouter free model availability and usage limits vary. Text uses the free model router; image requests use the explicit vision model above. Groq fallback uses its separately configured vision model for image requests and keeps image content intact. Free capacity can be throttled or unavailable, and provider model availability and rate limits can change over time. Filo maps provider authentication, rate-limit, timeout, model-unavailable, and service errors to safe API messages.

## File intake and file assistance

`POST /api/v1/uploads` accepts one or more multipart `files` fields and returns an `upload_id`, its `expires_in_seconds`, and metadata for each file (`id`, sanitized display filename, detected canonical content type, size, and extension). Allowed types are UTF-8 `.txt`, `.md`, `.csv`, valid `.json`, signature-checked `.pdf`, `.png`, `.jpg`/`.jpeg`, `.gif`, and `.webp`. Video files, Office documents, archives, and audio are not currently accepted; Filo returns a clear unsupported-type response rather than pretending to inspect them. Client MIME values are checked but never used as proof of content; supported file signatures or text encoding are checked on the backend. Scripts, executables, archives, SVG, and unknown extensions are rejected. Defaults limit each file to 20 MB, each request to 50 MB, active process storage to 200 MB, and each request to five files.

Bytes are written with server-generated names into a process-scoped temporary directory under the system temp area, outside the source tree. Upload IDs and metadata are in memory only. Generated output files use separate scoped IDs and are downloadable at `GET /api/v1/outputs/{file_id}/download`. Expired uploads and outputs are removed after the configured TTL, and all files are removed when the backend process exits. Render's filesystem is ephemeral, so files do not survive restarts or redeploys.

The backend extracts UTF-8 text from TXT and Markdown, row data from CSV, validated JSON, and text from non-encrypted PDFs. It reads image metadata for PNG, JPEG, GIF, and WebP. Image questions send a resized JPEG representation to the configured vision-capable OpenRouter model, with Groq vision fallback. Scanned PDF OCR and other formats are not supported. Empty, malformed, encrypted, or over-limit inputs produce a safe operation failure.

PDF requests asking for a summary are processed in sections before the final synthesis, so the full extracted text does not need to fit in one provider prompt. The extractor defaults to a 100,000-character PDF text cap (`FILO_FILE_PROCESSING_MAX_TEXT_CHARS`). If a provider signals its output was cut off during a section, Filo preserves completed sections and the next “continue” request resumes at the incomplete section. A final response that signals truncation is reported to the user; it is never presented as complete without a notice.

The agent can summarize or answer questions about selected files, request structured JSON extraction, categorize files, suggest filenames, group by subject or type, find byte-identical duplicates with SHA-256, or generate a JSON manifest. It can create image-to-PDF output (one or multiple images), CSV-to-JSON, CSV frequency charts as downloadable PNG files, JSON-array-to-CSV, and text-extractable-file-to-TXT/PDF outputs. CSV charts can target a requested column (for example, `city`) and include missing values as a separate category. Originals are preserved. Suggestions and categories are returned in the conversation and do not rename or move files.

Phase 6 limits are set with `FILO_FILE_PROCESSING_TIMEOUT_SECONDS`, `FILO_FILE_PROCESSING_MAX_FILES`, `FILO_FILE_PROCESSING_MAX_TOTAL_SIZE_MB`, `FILO_FILE_PROCESSING_MAX_OUTPUT_SIZE_MB`, `FILO_FILE_PROCESSING_MAX_TEXT_CHARS`, `FILO_FILE_PROCESSING_MAX_PDF_PAGES`, `FILO_FILE_PROCESSING_MAX_IMAGE_PIXELS`, and `FILO_FILE_PROCESSING_MAX_IMAGE_FILES`. Processing runs locally in the backend. These in-memory IDs and ephemeral files are not shared across multiple backend instances, and the configured free AI provider may rate-limit or lack image/tool-call support at a given time.

## QR transfer

The chat shows a **Share files** action beside attached originals and generated outputs. The sender selects files, then `POST /api/v1/transfers` validates each upload ID/file ID pair or generated file ID. The backend creates a 256-bit random token, keeps only its SHA-256 hash in the process-local transfer map, and returns a receiving URL and PNG QR code. The recipient opens `/transfer/{token}`, sees the included names, types, and sizes, then downloads one item or a ZIP of all files. Transfer downloads use transfer-local file IDs and never expose original IDs or storage paths as recipient credentials. Generated output downloads use separate random download tokens.

Transfer links are public bearer links: anyone who has the URL or QR can see and download the listed files. The sender can revoke the transfer from the dialog. Defaults expire transfers after 30 minutes, allow up to five files, and cap successful individual or ZIP download requests at 20 per transfer. `FILO_TRANSFER_TTL_MINUTES`, `FILO_TRANSFER_MAX_FILES`, and `FILO_TRANSFER_MAX_DOWNLOADS` configure those defaults. Transfer expiry is capped by the remaining lifetime of each source file. `FILO_FRONTEND_BASE_URL` controls the frontend origin embedded in the link and QR. For a deployed frontend, set it to the public frontend origin and set the non-secret Vite build variable `VITE_API_BASE_URL` to the backend origin; local development uses the Vite `/api` proxy with the Vite variable blank.

Transfer metadata and source file references live only in one backend process. A restart, redeploy, or request routed to another instance makes an existing transfer unavailable. Render's free filesystem is ephemeral and this implementation does not use shared storage, so QR links are suitable only while the creating process remains alive and requests reach it. A durable/shared storage adapter and shared transfer metadata are needed for reliable multi-instance or restart-surviving transfers; those require a later storage decision. No transfer cloud service is used.

## Implementation plan

Each phase is intentionally small. Complete and review a phase, then wait for user approval before starting the next one.

1. **Foundation (complete):** establish the monorepo, project rules, React/Vite starter, FastAPI app, local development proxy, health endpoint, and setup docs.
2. **API and configuration baseline (complete):** define settings, CORS behavior, consistent error responses, and API versioning conventions; keep secrets backend-only.
3. **Conversation shell (complete):** add the responsive chat interface and typed client-side conversation state.
4. **File intake (complete):** add validated uploads, safe temporary storage, file metadata, and configurable size/type limits.
5. **AI provider integration (complete):** connect OpenRouter's free model router through a backend adapter, with environment-based configuration, bounded context, and safe handling of uploaded file identifiers.
6. **File assistance workflows (complete):** add bounded extraction, validated AI tool workflows, local organization and conversion, and downloadable temporary outputs.
7. **Cross-device transfer (complete):** add scoped expiring transfer sessions, QR/share links, recipient downloads, ZIP bundles, revocation, and download caps on process-local storage.
8. **Render deployment (complete):** frontend and backend are deployed on Render free-tier services. The backend uses ephemeral process-local storage; uploads, generated files, and QR transfers expire and do not survive a backend restart or redeploy.

Each subsequent phase requires user approval before implementation.

## Submission and demo materials

- [Build evidence pack](docs/CODEX_EVIDENCE_PACK.md) — verified implementation, safeguards, CI evidence, and the Codex session fields that must be filled from the actual Codex thread.
- [Submission description](docs/SUBMISSION_DESCRIPTION.md) — concise project overview for the competition form.
- [Demo script](docs/DEMO_SCRIPT.md) — a short, repeatable product walkthrough.
- [Sample CSV](examples/users_export.csv) — fictional test data for row counts, missing values, city grouping, and PNG chart generation.

## Live demo

- Frontend: https://filo-frontend-f5vj.onrender.com\n- Backend health: https://filo-backend-zufh.onrender.com/api/v1/health\n- API documentation: https://filo-backend-zufh.onrender.com/docs\n\nThe app uses a static frontend and a FastAPI web service on Render's free tier. Free instances may sleep when idle. The backend filesystem and upload/transfer metadata are process-local and ephemeral; do not use temporary share links as permanent storage. A durable shared-storage adapter is a future production requirement.
