import asyncio
import time
from collections.abc import AsyncIterator

import pytest
from authlib.integrations.base_client.errors import OAuthError
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from starlette.responses import RedirectResponse

from tal.core.config import settings
from tal.db.base import Base
from tal.db.session import get_db_session
from tal.features.auth.errors import AuthRateLimitedError
from tal.features.auth.oauth import (
    GOOGLE_AUTHORIZE_URL,
    GOOGLE_JWKS_URI,
    oauth,
    register_google_client,
)
from tal.features.auth.rate_limit import rate_limit_oauth
from tal.main import app, create_app


@pytest.fixture
async def client() -> AsyncIterator[TestClient]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async def override_get_db_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


def test_register_user(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "Buddy@Example.COM",
            "password": "securepass123",
        },
    )

    data = response.json()

    assert response.status_code == 201
    assert data["email"] == "buddy@example.com"
    assert data["is_active"] is True
    assert data["id"]
    assert data["created_at"]
    assert data["updated_at"]
    assert "password" not in data
    assert "password_hash" not in data


def test_register_rejects_duplicate_email(client: TestClient) -> None:
    first_response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "Buddy@Example.COM",
            "password": "securepass123",
        },
    )
    duplicate_response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "buddy@example.com",
            "password": "anotherpass123",
        },
    )

    assert first_response.status_code == 201
    assert duplicate_response.status_code == 409
    assert duplicate_response.json() == {
        "code": "email_already_registered",
        "message": "Email already registered",
    }


def test_password_sign_in_sets_chat_session_cookie(client: TestClient) -> None:
    client.post(
        "/api/v1/auth/register",
        json={"email": "buddy@example.com", "password": "securepass123"},
    )

    response = client.post(
        "/api/v1/auth/token",
        data={"username": "buddy@example.com", "password": "securepass123"},
    )

    assert response.status_code == 200
    assert "tal_access_token=" in response.headers["set-cookie"]
    assert "httponly" in response.headers["set-cookie"].lower()
    assert client.get("/api/v1/auth/me").json()["email"] == "buddy@example.com"


@pytest.mark.parametrize(
    "payload",
    [
        {"email": "not-an-email", "password": "securepass123"},
        {"email": "buddy@example.com", "password": "short"},
    ],
)
def test_register_rejects_invalid_payload(
    client: TestClient,
    payload: dict[str, str],
) -> None:
    response = client.post("/api/v1/auth/register", json=payload)

    assert response.status_code == 422


class FakeGoogleClient:
    def __init__(self, user_info: dict[str, object]) -> None:
        self.user_info = user_info

    async def authorize_access_token(self, _: object) -> dict[str, object]:
        return {"userinfo": self.user_info}

class FailingGoogleClient:
    async def authorize_access_token(self, _: object) -> dict[str, object]:
        raise OAuthError(error="access_denied")


def test_google_login_requests_form_post(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    class FakeGoogleAuthorizationClient:
        async def authorize_redirect(self, request, redirect_uri, **kwargs):
            assert kwargs["response_mode"] == "form_post"
            request.session["test_state"] = "synthetic"
            return RedirectResponse("https://accounts.google.com/test")

    monkeypatch.setattr(oauth, "create_client", lambda _: FakeGoogleAuthorizationClient())
    monkeypatch.setattr(
        settings,
        "google_redirect_uri",
        "http://localhost:3000/backend/api/v1/auth/google/callback",
    )

    response = client.get("/api/v1/auth/google/login", follow_redirects=False)

    assert response.status_code == 307
    assert response.headers["location"] == "https://accounts.google.com/test"
    assert "tapsey_oauth_state=" in response.headers["set-cookie"]
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"


def test_google_form_post_state_cookie_is_secure_in_production(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeGoogleAuthorizationClient:
        async def authorize_redirect(self, request, redirect_uri, **kwargs):
            request.session["test_state"] = "synthetic"
            return RedirectResponse("https://accounts.google.com/test")

    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "google_redirect_uri", "https://example.com/callback")
    monkeypatch.setattr(oauth, "create_client", lambda _: FakeGoogleAuthorizationClient())
    production_app = create_app()
    production_app.dependency_overrides[rate_limit_oauth] = lambda: None

    with TestClient(production_app, base_url="https://example.com") as production_client:
        response = production_client.get("/api/v1/auth/google/login", follow_redirects=False)

    assert response.status_code == 307
    assert "samesite=none" in response.headers["set-cookie"].lower()
    assert "secure" in response.headers["set-cookie"].lower()


def test_google_login_uses_query_mode_when_configured_for_preview(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    class FakeGoogleAuthorizationClient:
        async def authorize_redirect(self, request, redirect_uri, **kwargs):
            assert kwargs["response_mode"] == "query"
            request.session["test_state"] = "synthetic"
            return RedirectResponse("https://accounts.google.com/test")

    monkeypatch.setattr(settings, "google_response_mode", "query")
    monkeypatch.setattr(settings, "google_redirect_uri", "https://example.com/callback")
    monkeypatch.setattr(oauth, "create_client", lambda _: FakeGoogleAuthorizationClient())

    response = client.get("/api/v1/auth/google/login", follow_redirects=False)

    assert response.status_code == 307
    assert "tapsey_oauth_state=" in response.headers["set-cookie"]


def test_google_login_metadata_does_not_fetch_discovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from authlib.integrations.starlette_client import OAuth
    from pydantic import SecretStr

    monkeypatch.setattr(settings, "google_client_id", SecretStr("client-id"))
    monkeypatch.setattr(settings, "google_client_secret", SecretStr("client-secret"))
    registry = OAuth()
    register_google_client(registry)
    google = registry.create_client("google")
    assert google is not None
    assert google._server_metadata_url is None
    assert google.authorize_url == GOOGLE_AUTHORIZE_URL
    assert google.server_metadata["jwks_uri"] == GOOGLE_JWKS_URI

    def fail_discovery() -> None:
        raise AssertionError("OpenID discovery was fetched")

    monkeypatch.setattr(google, "_get_session", fail_discovery)
    asyncio.run(google.load_server_metadata())


def test_google_callback_connects_database_during_token_exchange(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    events: list[tuple[str, float]] = []

    async def slow_db_session() -> AsyncIterator[AsyncSession]:
        events.append(("db_start", time.monotonic()))
        await asyncio.sleep(0.2)
        events.append(("db_ready", time.monotonic()))
        async with session_factory() as session:
            yield session

    class SlowGoogleClient:
        async def authorize_access_token(self, _: object) -> dict[str, object]:
            events.append(("token_start", time.monotonic()))
            await asyncio.sleep(0.2)
            events.append(("token_end", time.monotonic()))
            return {
                "userinfo": {
                    "sub": "overlap-user",
                    "email": "overlap@example.com",
                    "email_verified": True,
                }
            }

    async def prepare() -> None:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    asyncio.run(prepare())
    app.dependency_overrides[get_db_session] = slow_db_session
    monkeypatch.setattr(oauth, "create_client", lambda _: SlowGoogleClient())
    try:
        with TestClient(app) as overlap_client:
            response = overlap_client.post(
                "/api/v1/auth/google/callback",
                data={"code": "synthetic-code", "state": "synthetic-state"},
                follow_redirects=False,
            )
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        asyncio.run(engine.dispose())

    assert response.status_code == 303
    db_ready = next(stamp for name, stamp in events if name == "db_ready")
    token_start = next(stamp for name, stamp in events if name == "token_start")
    token_end = next(stamp for name, stamp in events if name == "token_end")
    db_start = next(stamp for name, stamp in events if name == "db_start")
    assert token_start < db_ready
    assert db_start < token_end


def test_google_callback_accepts_form_post(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    google = FakeGoogleClient(
        {"sub": "post-user", "email": "post@example.com", "email_verified": True}
    )
    monkeypatch.setattr(oauth, "create_client", lambda _: google)

    response = client.post(
        "/api/v1/auth/google/callback",
        data={"code": "synthetic-code", "state": "synthetic-state"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == "http://localhost:3000/chat"
    assert "tal_access_token=" in response.headers["set-cookie"]

def test_google_callback_redirects_with_tal_session_cookie(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    google = FakeGoogleClient(
        {
            "sub": "google-user-123",
            "email": "buddy@example.com",
            "email_verified": True,
            "name": "Buddy",
        }
    )
    monkeypatch.setattr(
        oauth,
        "create_client",
        lambda _: google,
    )

    callback_response = client.get(
        "/api/v1/auth/google/callback",
        follow_redirects=False,
    )

    assert callback_response.status_code == 303
    assert (
        callback_response.headers["location"]
        == "http://localhost:3000/chat"
    )
    assert callback_response.headers["referrer-policy"] == "no-referrer"
    assert callback_response.headers["cache-control"] == "no-store"

    set_cookie = callback_response.headers["set-cookie"].lower()

    assert "tal_access_token=" in set_cookie
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie
    assert "path=/" in set_cookie
    assert "secure" not in set_cookie

    profile_response = client.get("/api/v1/auth/me")

    assert profile_response.status_code == 200
    assert (
        profile_response.json()["email"]
        == "buddy@example.com"
    )


def test_google_callback_rejects_unverified_email(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    google = FakeGoogleClient(
        {
            "sub": "google-user-123",
            "email": "buddy@example.com",
            "email_verified": False,
        }
    )
    monkeypatch.setattr(oauth, "create_client", lambda _: google)

    response = client.get(
        "/api/v1/auth/google/callback?code=sensitive-code&state=sensitive-state",
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == (
        "http://localhost:3000/backend/api/v1/auth/google/error?reason=sign_in_failed"
    )
    assert "sensitive" not in response.headers["location"]
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["cache-control"] == "no-store"

def test_me_accepts_access_token_cookie(client:TestClient,
                                        monkeypatch:pytest.MonkeyPatch,)->None:
    google=FakeGoogleClient(
        {
        "sub":"google-cookie-user",
        "email":"cookie_@gmail.com",
        "email_verified":True,
    }
    )
    monkeypatch.setattr(oauth,"create_client",lambda _:google)
    callback_response=client.get(
        "/api/v1/auth/google/callback",
        follow_redirects=False,
    )

    assert callback_response.status_code == 303

    response=client.get("/api/v1/auth/me")
    assert response.status_code==200
    assert response.json()["email"]=="cookie_@gmail.com"

def test_logout_clears_access_token_cookie(client:TestClient)->None:
    response=client.post("/api/v1/auth/logout")
    assert response.status_code==204
    set_cookie=response.headers["set-cookie"].lower()
    assert "tal_access_token" in set_cookie
    assert "max-age=0" in set_cookie
    assert "httponly" in set_cookie
    assert "secure" not in set_cookie
    assert "path=/" in set_cookie

def test_google_callback_returns_same_tal_user(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    google = FakeGoogleClient(
        {
            "sub": "returning-google-user",
            "email": "returning@example.com",
            "email_verified": True,
        }
    )
    monkeypatch.setattr(oauth, "create_client", lambda _: google)

    first_callback = client.get(
        "/api/v1/auth/google/callback",
        follow_redirects=False,
    )
    first_profile = client.get("/api/v1/auth/me")

    second_callback = client.get(
        "/api/v1/auth/google/callback",
        follow_redirects=False,
    )
    second_profile = client.get("/api/v1/auth/me")

    assert first_callback.status_code == 303
    assert second_callback.status_code == 303
    assert first_profile.json()["id"] == second_profile.json()["id"]



def test_google_callback_rejects_existing_password_email(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registration = client.post(
        "/api/v1/auth/register",
        json={
            "email": "conflict@example.com",
            "password": "securepass123",
        },
    )
    assert registration.status_code == 201

    google = FakeGoogleClient(
        {
            "sub": "new-google-subject",
            "email": "conflict@example.com",
            "email_verified": True,
        }
    )
    monkeypatch.setattr(oauth, "create_client", lambda _: google)

    response = client.get("/api/v1/auth/google/callback", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == (
        "http://localhost:3000/backend/api/v1/auth/google/error?reason=account_link_required"
    )


def test_google_callback_rejects_oauth_error(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        oauth,
        "create_client",
        lambda _: FailingGoogleClient(),
    )

    response = client.get(
        "/api/v1/auth/google/callback?code=sensitive-code&state=sensitive-state",
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert "sensitive" not in response.headers["location"]
    assert response.headers["referrer-policy"] == "no-referrer"


def test_google_error_page_is_clean_and_not_cached(client: TestClient) -> None:
    response = client.get("/api/v1/auth/google/error?reason=account_link_required")

    assert response.status_code == 200
    assert "Sign in with your password first" in response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "default-src 'none'" in response.headers["content-security-policy"]


def test_google_callback_rate_limit_redirects_without_code(client: TestClient) -> None:
    async def reject_callback() -> None:
        raise AuthRateLimitedError(retry_after_seconds=60)

    app.dependency_overrides[rate_limit_oauth] = reject_callback
    response = client.get(
        "/api/v1/auth/google/callback?code=sensitive-code&state=sensitive-state",
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == (
        "http://localhost:3000/backend/api/v1/auth/google/error?reason=rate_limited"
    )
    assert "sensitive" not in response.headers["location"]
