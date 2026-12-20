import httpx
from contextvars import ContextVar, Token
from fastapi import Request
from fastapi.responses import JSONResponse

from app.config import Settings


PROTECTED_PATHS = {"/api/v1/uploads", "/api/v1/conversations/respond", "/api/v1/transfers"}


async def require_supabase_user(request: Request, settings: Settings) -> JSONResponse | None:
    """Validate a Supabase access token before accepting uploads or AI requests."""
    if request.method == "OPTIONS" or request.url.path not in PROTECTED_PATHS or (request.url.path == "/api/v1/transfers" and request.method != "POST"):
        return None
    if not settings.supabase_url or not settings.supabase_publishable_key:
        return JSONResponse(
            status_code=503,
            content={"error": {"code": "auth_not_configured", "message": "Secure sign-in is temporarily unavailable."}},
        )
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return JSONResponse(
            status_code=401,
            content={"error": {"code": "authentication_required", "message": "Please refresh Filo to start a secure session."}},
        )
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            response = await client.get(
                f"{settings.supabase_url.rstrip('/')}/auth/v1/user",
                headers={"apikey": settings.supabase_publishable_key, "Authorization": f"Bearer {token}"},
            )
        if response.status_code != 200:
            return JSONResponse(
                status_code=401,
                content={"error": {"code": "invalid_session", "message": "Your session has expired. Refresh Filo and try again."}},
            )
        user = response.json()
        if not isinstance(user, dict) or not isinstance(user.get("id"), str):
            raise ValueError("Supabase user response did not contain an ID")
        request.state.filo_user_id = user["id"]
        return None
    except (httpx.HTTPError, ValueError):
        return JSONResponse(
            status_code=503,
            content={"error": {"code": "auth_unavailable", "message": "Filo could not verify your session. Please try again."}},
        )


_current_user_id: ContextVar[str | None] = ContextVar("filo_current_user_id", default=None)

def set_current_user_id(user_id: str | None) -> Token:
    return _current_user_id.set(user_id)

def reset_current_user_id(token: Token) -> None:
    _current_user_id.reset(token)

def get_current_user_id() -> str | None:
    return _current_user_id.get()
