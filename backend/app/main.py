import asyncio
from contextlib import asynccontextmanager, suppress
from collections.abc import AsyncIterator

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.auth import require_supabase_user, reset_current_user_id, set_current_user_id
from app.ai.factory import create_provider
from app.ai.provider import ChatProvider
from app.agent.service import AgentWorkflowService
from app.config import Settings, get_settings
from app.conversations.routes import router as conversations_router
from app.conversations.service import ConversationService
from app.errors import register_error_handlers
from app.files.processing import LocalFileProcessor
from app.uploads.routes import router as uploads_router
from app.uploads.output_routes import router as output_router
from app.uploads.middleware import UploadRequestSizeLimitMiddleware
from app.uploads.service import FileIntakeService
from app.uploads.storage import TemporaryUploadStorage
from app.transfers.routes import router as transfers_router
from app.transfers.service import FileTransferService



def create_app(
    settings: Settings | None = None,
    provider_override: ChatProvider | None = None,
) -> FastAPI:
    app_settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        storage = TemporaryUploadStorage(app_settings.upload_storage_dir)
        storage.start()
        application.state.settings = app_settings
        application.state.file_intake = FileIntakeService(app_settings, storage)
        application.state.transfer_service = FileTransferService(app_settings, application.state.file_intake)
        provider = provider_override or create_provider(app_settings)
        application.state.conversation_service = ConversationService(app_settings, provider)
        application.state.agent_service = AgentWorkflowService(
            settings=app_settings,
            provider=provider,
            file_intake=application.state.file_intake,
            processor=LocalFileProcessor(app_settings),
        )
        intake_service: FileIntakeService = application.state.file_intake

        async def cleanup_expired_uploads() -> None:
            while True:
                await asyncio.sleep(60)
                intake_service.cleanup_expired()

        cleanup_task = asyncio.create_task(cleanup_expired_uploads())
        try:
            yield
        finally:
            cleanup_task.cancel()
            with suppress(asyncio.CancelledError):
                await cleanup_task
            storage.close()

    application = FastAPI(
        title="Filo API",
        description="Backend API for Filo, the universal file agent.",
        version="0.1.0",
        lifespan=lifespan,
    )

    application.add_middleware(
        UploadRequestSizeLimitMiddleware,
        max_bytes=(
            app_settings.upload_max_total_size_mb * 1024 * 1024
            + app_settings.upload_max_files * 16 * 1024
            + 64 * 1024
        ),
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )
    register_error_handlers(application)

    @application.middleware("http")
    async def supabase_authentication(request, call_next):
        auth_error = await require_supabase_user(request, app_settings)
        if auth_error is not None:
            return auth_error
        user_id = getattr(request.state, 'filo_user_id', None)
        token = set_current_user_id(user_id)
        try:
            return await call_next(request)
        finally:
            reset_current_user_id(token)

    api_router = APIRouter()

    @api_router.get("/health", tags=["system"])
    async def health_check() -> dict[str, str]:
        """Return a lightweight health response for local and deployment checks."""
        return {"status": "ok"}

    api_router.include_router(uploads_router)
    api_router.include_router(output_router)
    api_router.include_router(transfers_router)
    api_router.include_router(conversations_router)
    application.include_router(api_router, prefix="/api/v1")

    @application.get("/api/health", tags=["system"], include_in_schema=False)
    async def legacy_health_check() -> dict[str, str]:
        return {"status": "ok"}

    return application


app = create_app()
