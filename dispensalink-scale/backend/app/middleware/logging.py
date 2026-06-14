"""
Structured JSON request logging middleware.
All requests logged with: method, path, status, duration_ms, user_id.
Shipped to centralised log aggregator (CloudWatch / ELK) via stdout.
"""
import time, json, logging
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger("dispensalink.access")


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start) * 1000, 2)

        log = {
            "method": request.method,
            "path": request.url.path,
            "status": response.status_code,
            "duration_ms": duration_ms,
            "user_id": getattr(request.state, "user_id", None),
            "facility_id": getattr(request.state, "facility_id", None),
            "client_ip": request.client.host if request.client else None,
        }
        logger.info(json.dumps(log))
        response.headers["X-Response-Time"] = f"{duration_ms}ms"
        return response
