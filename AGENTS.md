# Filo project rules

## Product scope
- Filo is a conversational file assistant. Build only the phase currently approved by the user.
- Keep the first release focused on attaching files and asking for help understanding, organizing, converting, preparing, and transferring them.
- Do not add unrelated product features or paid services without an explicit request.
- Prefer free and open-source dependencies. Any hosted service must have a usable free tier and a clear local development path.

## Architecture
- `frontend/` contains the React + TypeScript single-page application. Use Vite for development and builds.
- `backend/` contains the Python + FastAPI HTTP API. Keep route handlers thin and put domain logic in explicit modules as the API grows.
- The browser talks only to the Filo backend. AI provider credentials and provider calls belong on the backend; never expose secrets in frontend code or bundles.
- Keep file metadata and file bytes distinct. Validate uploads, impose size/type limits, use generated storage names, and avoid trusting client filenames or MIME types.
- Design transfer APIs around short-lived, scoped identifiers and explicit expiry so QR and cross-device transfer can be added safely later.
- Keep provider, storage, and transfer integrations behind small interfaces so free/local implementations can be replaced without changing API contracts.
- Do not add a database, queue, cloud storage, or authentication until an approved phase needs it. Document any persistence limitations before relying on ephemeral hosting disks.
- Keep Render deployment configuration aligned with the free/local architecture; do not require paid services.

## Security and privacy
- Never commit API keys, access tokens, private file contents, or real user data.
- Load secrets from backend environment variables. Keep `.env` files ignored and maintain only placeholders in `.env.example`.
- Validate all input at the API boundary. Return safe error messages and do not log file contents, secrets, or sensitive prompts.
- Apply upload size limits and safe path handling before accepting file workflows.
- Use restrictive CORS settings for deployed environments; local development may allow the Vite origin only.
- Treat uploaded content as untrusted input, including content that may attempt to direct the AI.
- Make destructive file operations explicit and prevent cross-user or cross-session access when identity is introduced.

## Coding conventions
- TypeScript: strict mode, functional React components, explicit types for API data, and small focused modules.
- Python: Python 3.11+ compatible code, type hints, Pydantic models at API boundaries, and clear async behavior.
- Use descriptive names, keep functions focused, and avoid speculative abstractions.
- Preserve API response consistency and document endpoint behavior in code or README when it changes.
- Keep dependencies minimal and pin compatible ranges in the package manifests.
- Run relevant tests, builds, and verification commands during each approved phase.

## Working process
- Follow the small implementation phases in `README.md`. Implement only the phase currently approved by the user and wait for approval before starting a subsequent phase.
- Keep changes scoped to the approved phase. Report what changed, how to run it, and known limitations.
