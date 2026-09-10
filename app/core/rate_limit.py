"""Global rate limiting (spec §6.6): 120/minute per user on /api/* by default,
login 5/min/IP, upload + bulk 30/min per user.

Keying is user-aware: authenticated requests are bucketed by the JWT `sub`
claim, so a whole office behind one NAT does not share one bucket, and a
single account cannot be throttled by its neighbours. Unauthenticated routes
(login, refresh) and requests with a missing/invalid/expired token fall back
to the client IP.
"""
from starlette.routing import Match
import jwt as pyjwt
from slowapi import Limiter
from slowapi.middleware import SlowAPIMiddleware, _should_exempt, sync_check_limits
from slowapi.util import get_remote_address
from app.core.config import settings

def user_or_ip(request):
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        try:
            claims = pyjwt.decode(auth[7:], settings.jwt_secret,
                                  algorithms=[settings.jwt_algorithm])
            return f"user:{claims.get('sub')}"
        except pyjwt.PyJWTError:
            pass
    return get_remote_address(request)

limiter = Limiter(key_func=user_or_ip, enabled=settings.rate_limit_enabled,
                  headers_enabled=True,   # 429 must carry Retry-After (README/security)
                  default_limits=["120/minute"])

def _resolve_endpoint(routes, scope):
    """slowapi's stock handler lookup scans a flat route list for `.endpoint`;
    current FastAPI nests include_router() results inside `_IncludedRouter`
    wrappers (no `.endpoint` attribute), so the stock middleware sees no handler
    anywhere and default_limits would never fire. Walk nested routers instead."""
    handler = None
    for route in routes:
        try:
            match, _ = route.matches(scope)
        except Exception:   # malformed scope for this route type — skip it
            continue
        if match != Match.FULL:
            continue
        endpoint = getattr(route, "endpoint", None)
        if endpoint is None:
            nested = getattr(route, "original_router", None)   # FastAPI _IncludedRouter
            inner = getattr(nested, "routes", None) or getattr(route, "routes", None)
            if inner is not None:
                endpoint = _resolve_endpoint(inner, scope)
        if endpoint is not None:
            handler = endpoint
    return handler

class FastAPISlowAPIMiddleware(SlowAPIMiddleware):
    """SlowAPIMiddleware with FastAPI-aware endpoint resolution (see
    _resolve_endpoint). Everything else is slowapi's own dispatch behaviour:
    decorator-limited and exempt routes are left alone, everything else gets
    the limiter's default_limits."""

    async def dispatch(self, request, call_next):
        if not limiter.enabled:
            return await call_next(request)
        app = request.app
        handler = _resolve_endpoint(app.routes, request.scope)
        if _should_exempt(limiter, handler):
            return await call_next(request)
        error_response, should_inject_headers = sync_check_limits(
            limiter, request, handler, app)
        if error_response is not None:
            return error_response
        response = await call_next(request)
        if should_inject_headers:
            response = limiter._inject_headers(response, request.state.view_rate_limit)
        return response
