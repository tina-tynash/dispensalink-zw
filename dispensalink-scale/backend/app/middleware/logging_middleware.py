"""Structured JSON access logging."""
import time, json, logging
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger("dispensalink.access")

class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        ms = round((time.perf_counter() - start) * 1000, 2)
        logger.info(json.dumps({
            "method": request.method, "path": request.url.path,
            "status": response.status_code, "duration_ms": ms,
            "user_id": getattr(request.state, "user_id", None),
        }))
        response.headers["X-Response-Time"] = f"{ms}ms"
        return response
