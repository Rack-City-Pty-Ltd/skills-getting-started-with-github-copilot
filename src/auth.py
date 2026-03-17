"""
Authentication module for Rack City eCommerce.

Supports:
- Customer OAuth via Google, Microsoft, and Apple
- Admin authentication via Microsoft Entra ID
- JWT token creation and validation
"""

import os
import secrets
import time
from typing import Optional

import httpx
from fastapi import Cookie, HTTPException, Request
from jose import JWTError, jwt

# ── Configuration (from environment variables) ──────────────────────────────
SECRET_KEY = os.getenv("SECRET_KEY", secrets.token_hex(32))
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_SECONDS = 3600  # 1 hour

# OAuth providers config
OAUTH_PROVIDERS = {
    "google": {
        "client_id": os.getenv("GOOGLE_CLIENT_ID", ""),
        "client_secret": os.getenv("GOOGLE_CLIENT_SECRET", ""),
        "authorize_url": "https://accounts.google.com/o/oauth2/v2/auth",
        "token_url": "https://oauth2.googleapis.com/token",
        "userinfo_url": "https://openidconnect.googleapis.com/v1/userinfo",
        "scope": "openid email profile",
    },
    "microsoft": {
        "client_id": os.getenv("MICROSOFT_CLIENT_ID", ""),
        "client_secret": os.getenv("MICROSOFT_CLIENT_SECRET", ""),
        "authorize_url": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        "token_url": "https://login.microsoftonline.com/common/oauth2/v2.0/token",
        "userinfo_url": "https://graph.microsoft.com/v1.0/me",
        "scope": "openid email profile",
    },
    "apple": {
        "client_id": os.getenv("APPLE_CLIENT_ID", ""),
        "client_secret": os.getenv("APPLE_CLIENT_SECRET", ""),
        "authorize_url": "https://appleid.apple.com/auth/authorize",
        "token_url": "https://appleid.apple.com/auth/token",
        "scope": "name email",
    },
}

# Entra ID config
ENTRA_TENANT_ID = os.getenv("ENTRA_TENANT_ID", "")
ENTRA_CLIENT_ID = os.getenv("ENTRA_CLIENT_ID", "")
ENTRA_CLIENT_SECRET = os.getenv("ENTRA_CLIENT_SECRET", "")

# In-memory state store for OAuth flows (keyed by state token)
_oauth_state: dict[str, dict] = {}


# ── JWT Utilities ────────────────────────────────────────────────────────────

def create_jwt_token(data: dict, expires_in: int = ACCESS_TOKEN_EXPIRE_SECONDS) -> str:
    """Create a signed JWT token."""
    payload = data.copy()
    payload["exp"] = int(time.time()) + expires_in
    payload["iat"] = int(time.time())
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def verify_jwt_token(token: str) -> dict:
    """Verify and decode a JWT token. Raises HTTPException on failure."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload
    except JWTError as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired token") from exc


# ── Customer OAuth ───────────────────────────────────────────────────────────

async def create_oauth_redirect(request: Request, provider: str) -> str:
    """Build the provider authorization URL and return it."""
    config = OAUTH_PROVIDERS[provider]
    if not config["client_id"]:
        # Dev/demo mode: skip real OAuth, go straight to callback
        return str(request.url_for("customer_auth_callback", provider=provider)) + "?code=demo&state=demo"

    state = secrets.token_urlsafe(16)
    _oauth_state[state] = {"provider": provider}

    redirect_uri = str(request.url_for("customer_auth_callback", provider=provider))
    params = {
        "client_id": config["client_id"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": config["scope"],
        "state": state,
    }
    if provider == "apple":
        params["response_mode"] = "form_post"

    param_str = "&".join(f"{k}={v}" for k, v in params.items())
    return f"{config['authorize_url']}?{param_str}"


async def handle_oauth_callback(request: Request, provider: str) -> dict:
    """Handle OAuth callback, fetch user info, and issue a JWT."""
    config = OAUTH_PROVIDERS[provider]
    code = request.query_params.get("code")
    if not code:
        raise HTTPException(status_code=400, detail="Missing authorization code")

    # Demo mode: issue a demo token without real OAuth
    if code == "demo" or not config["client_id"]:
        demo_user = {
            "sub": f"demo-{provider}-user",
            "email": f"demo@{provider}.com",
            "name": f"Demo {provider.capitalize()} User",
            "provider": provider,
            "role": "customer",
        }
        return {"access_token": create_jwt_token(demo_user), "user": demo_user}

    # Exchange code for token
    redirect_uri = str(request.url_for("customer_auth_callback", provider=provider))
    async with httpx.AsyncClient() as client:
        token_response = await client.post(
            config["token_url"],
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
                "client_id": config["client_id"],
                "client_secret": config["client_secret"],
            },
        )
        token_response.raise_for_status()
        tokens = token_response.json()

        # Apple encodes user info in the ID token; other providers have a userinfo endpoint
        if provider == "apple":
            user_info = {"sub": tokens.get("sub", "apple-user"), "email": tokens.get("email", "")}
        else:
            userinfo_response = await client.get(
                config["userinfo_url"],
                headers={"Authorization": f"Bearer {tokens['access_token']}"},
            )
            userinfo_response.raise_for_status()
            user_info = userinfo_response.json()

    user_data = {
        "sub": user_info.get("sub") or user_info.get("id", ""),
        "email": user_info.get("email", ""),
        "name": user_info.get("name") or user_info.get("displayName", ""),
        "provider": provider,
        "role": "customer",
    }
    return {"access_token": create_jwt_token(user_data), "user": user_data}


# ── Admin Entra ID ───────────────────────────────────────────────────────────

async def create_admin_auth_redirect(request: Request) -> str:
    """Build the Entra ID authorization URL for admin login."""
    if not ENTRA_CLIENT_ID:
        # Dev/demo mode
        return str(request.url_for("admin_auth_callback")) + "?code=demo&state=demo"

    state = secrets.token_urlsafe(16)
    _oauth_state[state] = {"type": "admin_login"}

    redirect_uri = str(request.url_for("admin_auth_callback"))
    params = {
        "client_id": ENTRA_CLIENT_ID,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "response_mode": "query",
    }
    param_str = "&".join(f"{k}={v}" for k, v in params.items())
    authority = f"https://login.microsoftonline.com/{ENTRA_TENANT_ID}/oauth2/v2.0/authorize"
    return f"{authority}?{param_str}"


async def handle_admin_auth_callback(request: Request) -> dict:
    """Handle Entra ID callback and issue an admin JWT."""
    code = request.query_params.get("code")
    if not code:
        raise HTTPException(status_code=400, detail="Missing authorization code")

    # Demo mode
    if code == "demo" or not ENTRA_CLIENT_ID:
        demo_admin = {
            "sub": "demo-admin-user",
            "email": "admin@rackcity.com",
            "name": "Demo Admin",
            "role": "admin",
            "provider": "entra_id",
        }
        return {"access_token": create_jwt_token(demo_admin), "user": demo_admin}

    # Exchange code for token using Entra ID
    redirect_uri = str(request.url_for("admin_auth_callback"))
    token_url = f"https://login.microsoftonline.com/{ENTRA_TENANT_ID}/oauth2/v2.0/token"
    async with httpx.AsyncClient() as client:
        token_response = await client.post(
            token_url,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
                "client_id": ENTRA_CLIENT_ID,
                "client_secret": ENTRA_CLIENT_SECRET,
                "scope": "openid email profile",
            },
        )
        token_response.raise_for_status()
        tokens = token_response.json()

        # Get user info from Microsoft Graph
        userinfo_response = await client.get(
            "https://graph.microsoft.com/v1.0/me",
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
        )
        userinfo_response.raise_for_status()
        user_info = userinfo_response.json()

    user_data = {
        "sub": user_info.get("id", ""),
        "email": user_info.get("mail") or user_info.get("userPrincipalName", ""),
        "name": user_info.get("displayName", ""),
        "role": "admin",
        "provider": "entra_id",
    }
    return {"access_token": create_jwt_token(user_data), "user": user_data}


# ── FastAPI Dependencies ─────────────────────────────────────────────────────

async def get_current_user(
    request: Request,
    access_token: Optional[str] = Cookie(default=None),
) -> dict:
    """FastAPI dependency: returns the current authenticated customer."""
    token = access_token or request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return verify_jwt_token(token)


async def get_current_admin_user(
    request: Request,
    admin_token: Optional[str] = Cookie(default=None),
) -> dict:
    """FastAPI dependency: returns the current authenticated admin user."""
    token = admin_token or request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    user = verify_jwt_token(token)
    if user.get("role") not in ("admin", "standard"):
        raise HTTPException(status_code=403, detail="Admin access required")
    return user
