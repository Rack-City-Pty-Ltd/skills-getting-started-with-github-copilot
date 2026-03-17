"""
SCIM 2.0 implementation for Rack City admin user provisioning.

Supports provisioning of standard and admin users via SCIM 2.0.
Authentication is via Bearer token (configured via SCIM_TOKEN env var).
"""

import os
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

# Bearer token for SCIM authentication
SCIM_TOKEN = os.getenv("SCIM_TOKEN", "demo-scim-token")

SCIM_SCHEMA_USER = "urn:ietf:params:scim:schemas:core:2.0:User"
SCIM_SCHEMA_LIST = "urn:ietf:params:scim:api:messages:2.0:ListResponse"

router = APIRouter()
_security = HTTPBearer()

# In-memory user store for SCIM-provisioned admin users
_scim_users: dict[str, dict] = {}


def _verify_scim_token(credentials: HTTPAuthorizationCredentials = Depends(_security)) -> str:
    """Verify the SCIM bearer token."""
    if credentials.credentials != SCIM_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid SCIM token")
    return credentials.credentials


def _scim_user_response(user: dict) -> dict:
    """Format a user dict as a SCIM 2.0 User resource."""
    return {
        "schemas": [SCIM_SCHEMA_USER],
        "id": user["id"],
        "externalId": user.get("externalId"),
        "userName": user["userName"],
        "displayName": user.get("displayName", ""),
        "emails": user.get("emails", []),
        "active": user.get("active", True),
        "roles": user.get("roles", [{"value": "standard", "primary": True}]),
        "meta": {
            "resourceType": "User",
            "location": f"/scim/v2/Users/{user['id']}",
        },
    }


@router.get("/Users")
async def list_scim_users(
    startIndex: int = 1,
    count: int = 100,
    filter: Optional[str] = None,
    _token: str = Depends(_verify_scim_token),
):
    """List all provisioned admin users (SCIM 2.0 ListResponse)."""
    users = list(_scim_users.values())

    # Basic filter support: attribute eq "value"
    if filter:
        try:
            attr, op, value = filter.split(" ", 2)
            value = value.strip('"')
            if op == "eq":
                users = [u for u in users if str(u.get(attr, "")) == value]
        except ValueError:
            pass  # Ignore malformed filters

    total = len(users)
    paged = users[startIndex - 1: startIndex - 1 + count]
    return {
        "schemas": [SCIM_SCHEMA_LIST],
        "totalResults": total,
        "startIndex": startIndex,
        "itemsPerPage": len(paged),
        "Resources": [_scim_user_response(u) for u in paged],
    }


@router.post("/Users", status_code=201)
async def create_scim_user(
    user_data: dict,
    _token: str = Depends(_verify_scim_token),
):
    """Provision a new admin user via SCIM 2.0."""
    user_name = user_data.get("userName")
    if not user_name:
        raise HTTPException(status_code=400, detail="userName is required")

    # Check for duplicate
    for existing in _scim_users.values():
        if existing["userName"] == user_name:
            raise HTTPException(status_code=409, detail="User already exists")

    user_id = str(uuid.uuid4())
    new_user = {
        "id": user_id,
        "externalId": user_data.get("externalId"),
        "userName": user_name,
        "displayName": user_data.get("displayName", ""),
        "emails": user_data.get("emails", []),
        "active": user_data.get("active", True),
        "roles": user_data.get("roles", [{"value": "standard", "primary": True}]),
    }
    _scim_users[user_id] = new_user
    return _scim_user_response(new_user)


@router.get("/Users/{user_id}")
async def get_scim_user(
    user_id: str,
    _token: str = Depends(_verify_scim_token),
):
    """Get a specific provisioned admin user."""
    if user_id not in _scim_users:
        raise HTTPException(status_code=404, detail="User not found")
    return _scim_user_response(_scim_users[user_id])


@router.put("/Users/{user_id}")
async def replace_scim_user(
    user_id: str,
    user_data: dict,
    _token: str = Depends(_verify_scim_token),
):
    """Replace (full update) a provisioned admin user."""
    if user_id not in _scim_users:
        raise HTTPException(status_code=404, detail="User not found")

    user_name = user_data.get("userName")
    if not user_name:
        raise HTTPException(status_code=400, detail="userName is required")

    _scim_users[user_id] = {
        "id": user_id,
        "externalId": user_data.get("externalId"),
        "userName": user_name,
        "displayName": user_data.get("displayName", ""),
        "emails": user_data.get("emails", []),
        "active": user_data.get("active", True),
        "roles": user_data.get("roles", [{"value": "standard", "primary": True}]),
    }
    return _scim_user_response(_scim_users[user_id])


@router.patch("/Users/{user_id}")
async def patch_scim_user(
    user_id: str,
    patch_data: dict,
    _token: str = Depends(_verify_scim_token),
):
    """Partially update a provisioned admin user (SCIM PATCH)."""
    if user_id not in _scim_users:
        raise HTTPException(status_code=404, detail="User not found")

    user = _scim_users[user_id]
    for op in patch_data.get("Operations", []):
        operation = op.get("op", "").lower()
        path = op.get("path", "")
        value = op.get("value")

        if operation == "replace":
            if path:
                user[path] = value
            elif isinstance(value, dict):
                user.update(value)
        elif operation == "add":
            if path and path in user and isinstance(user[path], list):
                if isinstance(value, list):
                    user[path].extend(value)
                else:
                    user[path].append(value)
            elif path:
                user[path] = value
        elif operation == "remove" and path and path in user:
            del user[path]

    return _scim_user_response(user)


@router.delete("/Users/{user_id}", status_code=204)
async def delete_scim_user(
    user_id: str,
    _token: str = Depends(_verify_scim_token),
):
    """Deprovision (delete) an admin user."""
    if user_id not in _scim_users:
        raise HTTPException(status_code=404, detail="User not found")
    del _scim_users[user_id]
