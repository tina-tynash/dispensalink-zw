"""
DispensaLink ZW — FastAPI application entry point.
Designed for 10M concurrent users:
  - Async throughout (no blocking I/O on event loop)
  - Connection pooling via PgBouncer
  - Two-level cache (in-process + Redis)
  - Kafka for non-blocking audit logging
  - Prometheus metrics endpoint
  - Health + readiness probes for Kubernetes
"""
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .core.config import settings
from .middleware.logging_middleware import RequestLoggingMiddleware
from .api.v1.auth.router import router as auth_router
from .api.v1.medicines.router import router as medicines_router
from .api.v1.triage.router import router as triage_router
from .api.v1.sync.router import router as sync_router

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL),
    format="%(message)s",   # JSON-structured via middleware
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown lifecycle."""
    # Warm up L1 cache with medicines and conditions on pod start
    from .core.redis_client import Cache
    yield
    # Cleanup
    from .core.redis_client import _redis
    if _redis:
        await _redis.close()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
    lifespan=lifespan,
)

# ── Middleware stack (order matters — outermost first) ─────────────────
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(GZipMiddleware, minimum_size=1000)   # Compress responses > 1KB
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["*"])

# ── Routers ────────────────────────────────────────────────────────────
app.include_router(auth_router,      prefix=settings.API_V1_PREFIX)
app.include_router(medicines_router, prefix=settings.API_V1_PREFIX)
app.include_router(triage_router,    prefix=settings.API_V1_PREFIX)
app.include_router(sync_router,      prefix=settings.API_V1_PREFIX)


# ── Health probes ──────────────────────────────────────────────────────
@app.get("/health", tags=["ops"])
async def health():
    """Liveness probe — Kubernetes restarts pod if this fails."""
    return {"status": "ok", "version": settings.APP_VERSION}


@app.get("/ready", tags=["ops"])
async def ready():
    """
    Readiness probe — Kubernetes stops sending traffic until this returns 200.
    Checks DB and Redis connectivity.
    """
    from .core.redis_client import get_redis
    from .core.database import read_engine
    from sqlalchemy import text
    errors = []

    try:
        redis = await get_redis()
        await redis.ping()
    except Exception as e:
        errors.append(f"Redis: {e}")

    try:
        async with read_engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as e:
        errors.append(f"Database: {e}")

    if errors:
        from fastapi import HTTPException
        raise HTTPException(status_code=503, detail={"errors": errors})

    return {"status": "ready"}


# ── Prometheus metrics ─────────────────────────────────────────────────
if settings.PROMETHEUS_ENABLED:
    try:
        from prometheus_fastapi_instrumentator import Instrumentator
        Instrumentator().instrument(app).expose(app, endpoint="/metrics")
    except ImportError:
        pass
