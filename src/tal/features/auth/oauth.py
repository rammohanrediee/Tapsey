from authlib.integrations.starlette_client import OAuth  # type: ignore[import-untyped]

from tal.core.config import settings

oauth = OAuth()
OAUTH_STATE_COOKIE = "tapsey_oauth_state"

# Fixed Google endpoints so sign-in does not wait on the OpenID discovery document.
# Authlib otherwise GETs that document before it can redirect, and again before the
# code exchange whenever the API process is new.
GOOGLE_AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_ACCESS_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_JWKS_URI = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUER = "https://accounts.google.com"


def register_google_client(registry: OAuth) -> None:
    if not settings.google_client_id or not settings.google_client_secret:
        return
    registry.register(
        name="google",
        client_id=settings.google_client_id.get_secret_value(),
        client_secret=settings.google_client_secret.get_secret_value(),
        authorize_url=GOOGLE_AUTHORIZE_URL,
        access_token_url=GOOGLE_ACCESS_TOKEN_URL,
        client_kwargs={"scope": "openid email profile"},
        jwks_uri=GOOGLE_JWKS_URI,
        issuer=GOOGLE_ISSUER,
    )


register_google_client(oauth)
