import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pymongo.errors import PyMongoError

from app.api.delivery import router as delivery_router
from app.api.ingest import router as ingest_router
from app.api.project_views import router as project_views_router
from app.api.routes import demo_router, router
from app.core.config import AISettings, Settings
from app.core.database import create_mongo_client
from app.services.ai import open_ai_clients
from app.services.delivery import delivery_enabled, run_delivery_worker
from app.services.topology import ProjectDirectory

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI):
    settings = application.state.settings
    async with open_ai_clients(AISettings.from_environment()) as (llm, embeddings):
        application.state.llm_gateway = llm
        application.state.embedding_client = embeddings
        application.state.database = None
        if not settings.mongodb_uri:
            yield
            return

        try:
            client = create_mongo_client(settings.mongodb_uri, min_pool_size=2)
        except (PyMongoError, ValueError, OSError):
            raise RuntimeError("Revisa la URI de MongoDB y la configuración TLS.") from None
        async with client:
            database = client[settings.mongodb_db_name]
            application.state.database = database
            warmup = await asyncio.gather(
                application.state.project_directory.prime(database), database.command("ping"),
                return_exceptions=True,
            )
            for result in warmup:
                if isinstance(result, PyMongoError):
                    logger.warning("No se pudo completar la preparación de Atlas al iniciar.")
                elif isinstance(result, BaseException):
                    raise result
            worker = asyncio.create_task(run_delivery_worker(database, settings)) if delivery_enabled(settings) else None
            try:
                yield
            finally:
                if worker is not None:
                    worker.cancel()
                    with suppress(asyncio.CancelledError):
                        await worker


def create_app() -> FastAPI:
    settings = Settings.from_environment()
    if "*" in settings.cors_allowed_origins:
        raise RuntimeError("CORS_ALLOWED_ORIGINS requiere orígenes explícitos.")
    application = FastAPI(
        title="SyncPulse AI",
        version="0.1.0",
        lifespan=lifespan,
        openapi_url="/openapi.json" if settings.enable_api_docs else None,
        docs_url="/docs" if settings.enable_api_docs else None,
        redoc_url=None,
    )
    application.state.settings = settings
    application.state.project_directory = ProjectDirectory()
    if settings.cors_allowed_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_allowed_origins),
            allow_methods=["GET", "POST", "PUT", "PATCH"],
            allow_headers=["Authorization", "Content-Type"],
        )
    application.include_router(router, prefix="/api/v1")
    application.include_router(delivery_router, prefix="/api/v1")
    application.include_router(ingest_router, prefix="/api/v1")
    application.include_router(project_views_router, prefix="/api/v1")
    if settings.enable_demo_auth:
        application.include_router(demo_router, prefix="/api/v1")
    return application


app = create_app()
