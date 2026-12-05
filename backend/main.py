import logging
from contextlib import asynccontextmanager
from secrets import token_urlsafe

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from psycopg import OperationalError
from psycopg_pool import PoolTimeout

from db.import_common import ENV_FILE, ROOT, settings

from .api.auth import auth_router, me_router, persona_router
from .api.evaluation import router as evaluation_router
from .api.history import dataset_router, history_router, view_router
from .api.models import router as model_router
from .api.movies import router as movie_router
from .api.profile import router as profile_router
from .api.recommendations import router as recommendation_router
from .core.authentication import password_hasher
from .core.catalog_cache import create_catalog_cache
from .core.database import Database, create_pool
from .core.model_runtime import prepare_models
from .inference.engine import ModelUnavailable
from .repositories.profile import CatalogRatingMean


API_PREFIX = "/api/v1"
DEFAULT_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"
logger = logging.getLogger("uvicorn.error")


def verify_schema(pool):
    with pool.connection() as conn:
        installed = conn.execute(
            "SELECT to_regclass('lightgnn.app_sessions') IS NOT NULL AS installed"
        ).fetchone()["installed"]
        if not installed:
            raise RuntimeError("Apply db/migrations/001_app_sessions.sql before starting the backend.")


def create_app() -> FastAPI:
    config = settings(ENV_FILE)
    origins = [origin.strip() for origin in config.get("LIGHTGNN_CORS_ORIGINS", DEFAULT_ORIGINS).split(",")]

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        hours = int(config.get("LIGHTGNN_SESSION_HOURS", "24"))
        if not 1 <= hours <= 720:
            raise ValueError("LIGHTGNN_SESSION_HOURS must be between 1 and 720.")
        app.state.session_hours = hours
        pool = create_pool(config)
        cache = create_catalog_cache(config)
        try:
            await run_in_threadpool(pool.open, wait=True, timeout=10)
            await run_in_threadpool(verify_schema, pool)
            app.state.db_pool = pool
            app.state.catalog_cache = cache
            app.state.catalog_rating_mean = CatalogRatingMean()
            app.state.dummy_password_hash = await run_in_threadpool(password_hasher.hash, token_urlsafe(32))
            app.state.model_manager = await run_in_threadpool(prepare_models, pool, config)
            configured = config.get("LIGHTGNN_CURVES_PATH")
            app.state.curves_path = ROOT / configured if configured else app.state.model_manager.root / "pareto_curve_data.json"
            app.state.curves_training_root = None if configured else ROOT
            yield
        finally:
            await run_in_threadpool(cache.close)
            await run_in_threadpool(pool.close)

    app = FastAPI(title="LightGNN Movie API", version="0.3.0", lifespan=lifespan)

    @app.middleware("http")
    async def set_account_cache_policy(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        if path == f"{API_PREFIX}/me" or path.startswith((f"{API_PREFIX}/auth/", f"{API_PREFIX}/me/")):
            response.headers["Cache-Control"] = "no-store"
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin for origin in origins if origin],
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, exc: RequestValidationError):
        errors = [{key: error[key] for key in ("loc", "msg", "type")} for error in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": errors})

    @app.exception_handler(OperationalError)
    @app.exception_handler(PoolTimeout)
    async def database_unavailable(_request: Request, _exc: Exception):
        return JSONResponse(status_code=503, content={"detail": "Database unavailable"})

    @app.exception_handler(ModelUnavailable)
    async def model_unavailable(_request: Request, exc: ModelUnavailable):
        logger.warning("Recommendation request failed: %s", exc)
        return JSONResponse(status_code=503, content={"detail": "Recommendation model unavailable"})

    @app.get("/health", tags=["service"])
    def health(conn: Database) -> dict[str, str]:
        conn.execute("SELECT 1")
        return {"status": "ok"}

    for router in (
        auth_router, me_router, persona_router, movie_router, view_router,
        history_router, dataset_router, model_router, recommendation_router, evaluation_router, profile_router,
    ):
        app.include_router(router, prefix=API_PREFIX)
    return app


app = create_app()
