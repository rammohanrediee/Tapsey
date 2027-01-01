import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.sessions import SessionMiddleware
from starlette.responses import Response

from tal.api.router import api_router
from tal.core.config import settings
from tal.core.csrf_middleware import CsrfMiddleware
from tal.core.errors import DomainError
from tal.features.auth.oauth import OAUTH_STATE_COOKIE
from tal.features.auth.router import OAUTH_RESPONSE_HEADERS, google_error_redirect

logger = logging.getLogger(__name__)


class GoogleCallbackSafetyMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.url.path != f"{settings.api_v1_prefix}/auth/google/callback":
            return await call_next(request)
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("Google callback request failed unexpectedly")
            return google_error_redirect()
        if response.status_code >= 400:
            if response.status_code == 429:
                return google_error_redirect("rate_limited")
            return google_error_redirect()
        response.headers.update(OAUTH_RESPONSE_HEADERS)
        return response


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Own application startup and shutdown resources."""
    yield


async def domain_error_handler(_: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, DomainError)
    headers: dict[str, str] = {}
    retry_after = getattr(error, "retry_after_seconds", None)
    if isinstance(retry_after, int):
        headers["Retry-After"] = str(retry_after)
    return JSONResponse(
        status_code=error.status_code,
        content={
            "code": error.code,
            "message": error.message,
        },
        headers=headers,
    )


def create_app() -> FastAPI:
    application = FastAPI(
        title=settings.app_name,
        debug=settings.app_debug,
        lifespan=lifespan,
    )
    application.include_router(api_router, prefix=settings.api_v1_prefix)
    application.add_exception_handler(DomainError, domain_error_handler)
    application.add_middleware(CsrfMiddleware)
    application.add_middleware(
        SessionMiddleware,
        secret_key=settings.oauth_state_secret.get_secret_value(),
        session_cookie=OAUTH_STATE_COOKIE,
        # Google's form_post callback is cross-site; the OAuth state cookie must allow it.
        same_site="none" if settings.app_env == "production" else "lax",
        https_only=settings.app_env == "production",
    )
    application.add_middleware(GoogleCallbackSafetyMiddleware)
    return application


app = create_app()


@app.get("/")
def root() -> dict[str, str]:
    return {"message": "Welcome to Tapsey"}
