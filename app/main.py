import logging
import uuid as uuid_lib

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from app.api.routes import auth, dashboard, health, records, samples, users
from app.core.config import settings
from app.core.rate_limit import FastAPISlowAPIMiddleware, limiter

logger = logging.getLogger("sih_new")

_DEV_DEFAULT_SECRET = "dev-only-secret-change-me-0123456789abcdef"

def _add_security_headers(response, path: str) -> None:
    """Header policy shared by the http middleware and the 500 handler — the
    handler's response bypasses the middleware stack, so both must stamp it."""
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if settings.env == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if path.startswith("/api/auth"):
        response.headers["Cache-Control"] = "no-store"

def create_app() -> FastAPI:
    if len(settings.jwt_secret) < 32:
        raise RuntimeError("JWT_SECRET must be at least 32 characters.")
    if settings.env == "production" and settings.jwt_secret == _DEV_DEFAULT_SECRET:
        raise RuntimeError("JWT_SECRET must be changed from the default in production.")
    app = FastAPI(title=settings.app_name, version=settings.app_version,
                  description="SIH26018 rebuild — production hardening pass.")
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    # default_limits are only enforced through the middleware (decorator-limited
    # routes self-enforce); added before CORS so 429s still leave the stack with
    # CORS + security headers applied.
    app.add_middleware(FastAPISlowAPIMiddleware)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(users.router)
    app.include_router(records.router)
    app.include_router(dashboard.router)
    app.include_router(samples.router)
    # /docs + /redoc + /openapi.json are browser-facing meta routes served by
    # FastAPI itself — keep them out of the global 120/min bucket. limiter.exempt
    # registers by endpoint name, so handing it the route endpoint is enough.
    docs_paths = {"/docs", "/redoc", "/openapi.json"}
    for route in app.routes:
        if getattr(route, "path", None) in docs_paths and getattr(route, "endpoint", None):
            limiter.exempt(route.endpoint)
    # add_middleware first so the http middleware below lands OUTSIDE CORS and
    # stamps headers onto every response, CORS-approved or not.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
        # browser JS must be able to read the download filename and the 423/429
        # countdowns — both are header-delivered.
        expose_headers=["Content-Disposition", "Retry-After"],
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        _add_security_headers(response, request.url.path)
        return response

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        correlation_id = uuid_lib.uuid4().hex[:8]
        logger.exception("Unhandled error correlation_id=%s path=%s",
                         correlation_id, request.url.path)
        response = JSONResponse(status_code=500,
                                content={"detail": "Internal server error",
                                         "correlation_id": correlation_id})
        _add_security_headers(response, request.url.path)
        # CORSMiddleware never sees this response (ServerErrorMiddleware sends it
        # from outside the user middleware), so echo allowed origins here or an
        # allowed origin's XHR cannot read the correlation_id.
        origin = request.headers.get("origin")
        if origin in settings.cors_origin_list:
            response.headers["Access-Control-Allow-Origin"] = origin
            # axios runs withCredentials:true (refresh cookie) — without this the
            # browser still blocks an allowed origin from reading the body.
            response.headers["Access-Control-Allow-Credentials"] = "true"
        return response
    return app

app = create_app()
