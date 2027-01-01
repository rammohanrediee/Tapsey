import asyncio
import logging
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from typing import Annotated, Literal, cast

from authlib.integrations.base_client.errors import OAuthError  # type: ignore[import-untyped]
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import HTMLResponse, RedirectResponse

from tal.core.config import settings
from tal.db.session import get_db_session
from tal.features.auth.csrf import (
    ACCESS_COOKIE,
    CSRF_COOKIE,
    clear_session_cookies,
    set_csrf_cookie,
    set_session_cookies,
)
from tal.features.auth.dependencies import get_current_user
from tal.features.auth.entities import User
from tal.features.auth.errors import AccountLinkRequiredError, InvalidCredentialsError
from tal.features.auth.oauth import oauth
from tal.features.auth.rate_limit import rate_limit_login, rate_limit_oauth, rate_limit_register
from tal.features.auth.schemas import TokenResponse, UserRead, UserRegister
from tal.features.auth.security import create_access_token
from tal.features.auth.service import authenticate_user, get_or_create_external_user
from tal.features.auth.service import register as register_service

router = APIRouter(prefix="/auth")
logger = logging.getLogger(__name__)
OAUTH_RESPONSE_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
}


GoogleErrorReason = Literal["sign_in_failed", "account_link_required", "rate_limited"]


def google_error_redirect(reason: GoogleErrorReason = "sign_in_failed") -> RedirectResponse:
    return RedirectResponse(
        url=f"{settings.frontend_url.rstrip('/')}/backend/api/v1/auth/google/error?reason={reason}",
        status_code=status.HTTP_303_SEE_OTHER,
        headers=OAUTH_RESPONSE_HEADERS,
    )


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def register(
    payload: UserRegister,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _: Annotated[None, Depends(rate_limit_register)],
) -> UserRead:
    return await register_service(payload, session)


@router.post("/token", response_model=TokenResponse)
async def issue_access_token(
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    response: Response,
    _: Annotated[None, Depends(rate_limit_login)],
) -> TokenResponse:
    user = await authenticate_user(
        email=form_data.username,
        password=form_data.password,
        session=session,
    )
    token = create_access_token(user.id)
    set_session_cookies(response, access_token=token)
    return TokenResponse(access_token=token)


@router.get("/me", response_model=UserRead)
async def read_current_user(
    request: Request,
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserRead:
    if request.cookies.get(ACCESS_COOKIE) and not request.cookies.get(CSRF_COOKIE):
        set_csrf_cookie(response)
    return UserRead.model_validate(current_user)


@router.get("/google/login", response_class=RedirectResponse)
async def google_login(
    request: Request,
    _: Annotated[None, Depends(rate_limit_oauth)],
) -> RedirectResponse:
    google = oauth.create_client("google")
    if google is None or settings.google_redirect_uri is None:
        raise HTTPException(status_code=503, detail="Google sign-in is not configured")
    redirect = cast(
        RedirectResponse,
        await google.authorize_redirect(
            request,
            settings.google_redirect_uri,
            response_mode=settings.google_response_mode,
        ),
    )
    redirect.headers.update(OAUTH_RESPONSE_HEADERS)
    return redirect


@router.get("/google/error", response_class=HTMLResponse)
async def google_error(reason: str | None = None) -> HTMLResponse:
    messages = {
        "account_link_required": (
            "An account with this email already exists. Sign in with your password first."
        ),
        "rate_limited": "Too many sign-in attempts. Please wait a minute before trying again.",
    }
    message = messages.get(
        reason or "", "Google sign-in could not be completed. Please start a new sign-in."
    )
    return HTMLResponse(
        content=(
            "<!doctype html><html lang='en'><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width, initial-scale=1'>"
            "<title>Sign-in issue · Tapsey</title>"
            f"<main><h1>Sign-in issue</h1><p>{message}</p>"
            "<p><a href='/login'>Return to sign in</a></p></main></html>"
        ),
        headers={
            **OAUTH_RESPONSE_HEADERS,
            "Content-Security-Policy": (
                "default-src 'none'; base-uri 'none'; frame-ancestors 'none'"
            ),
            "X-Content-Type-Options": "nosniff",
        },
    )


async def open_primed_session(
    opener: Callable[[], AsyncIterator[AsyncSession]],
) -> tuple[AsyncSession, AsyncIterator[AsyncSession]]:
    """Open a database session and start the connection before the caller awaits it."""
    session_iter = opener()
    try:
        session = await anext(session_iter)
        await session.connection()
        return session, session_iter
    except BaseException:
        await cast(AsyncGenerator[AsyncSession, None], session_iter).aclose()
        raise


@router.api_route("/google/callback", methods=["GET", "POST"])
async def google_callback(
    request: Request,
    _: Annotated[None, Depends(rate_limit_oauth)],
) -> RedirectResponse:
    # Neon compute is often suspended between scans. Connect while Google
    # exchanges the code and fetches signing keys instead of after that chain.
    opener = request.app.dependency_overrides.get(get_db_session, get_db_session)
    session_task = asyncio.create_task(open_primed_session(opener))
    session_iter: AsyncIterator[AsyncSession] | None = None
    try:
        try:
            google = oauth.create_client("google")
            if google is None:
                raise HTTPException(status_code=503, detail="Google sign-in is not configured")
            token = await google.authorize_access_token(request)
            user_info = token.get("userinfo")
            if user_info is None:
                raise InvalidCredentialsError()
            provider_user_id = user_info.get("sub")
            email = user_info.get("email")
            email_verified = user_info.get("email_verified")
            if not provider_user_id or not email or email_verified is not True:
                raise InvalidCredentialsError()
            session, session_iter = await session_task
            user = await get_or_create_external_user(
                provider="google",
                provider_subject=provider_user_id,
                email=email,
                session=session,
            )
            tal_access_token = create_access_token(user.id)
        except AccountLinkRequiredError:
            return google_error_redirect("account_link_required")
        except OAuthError as error:
            logger.warning("Google OAuth callback failed: %s", error.error)
            return google_error_redirect()
        except InvalidCredentialsError:
            return google_error_redirect()
        except Exception:
            logger.exception("Google OAuth callback failed unexpectedly")
            return google_error_redirect()
        redirect_response = RedirectResponse(
            url=f"{settings.frontend_url.rstrip('/')}/chat",
            status_code=status.HTTP_303_SEE_OTHER,
            headers=OAUTH_RESPONSE_HEADERS,
        )
        set_session_cookies(redirect_response, access_token=tal_access_token)
        return redirect_response
    finally:
        if not session_task.done():
            session_task.cancel()
        primed: tuple[AsyncSession, AsyncIterator[AsyncSession]] | None
        try:
            primed = await session_task
        except (asyncio.CancelledError, Exception):
            primed = None
        opened = None if primed is None else primed[1]
        to_close = session_iter if session_iter is not None else opened
        if to_close is not None:
            await cast(AsyncGenerator[AsyncSession, None], to_close).aclose()


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(response: Response) -> None:
    clear_session_cookies(response)
