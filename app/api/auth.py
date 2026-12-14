from __future__ import annotations

import secrets

from fastapi import HTTPException

from app.config import get_settings


def is_auth_required() -> bool:
    return get_settings().admin_token != "change-me"


def require_admin(authorization: str | None) -> None:
    settings = get_settings()
    if settings.admin_token == "change-me":
        return
    expected = f"Bearer {settings.admin_token}"
    if not authorization or not secrets.compare_digest(authorization, expected):
        raise HTTPException(status_code=401, detail="Invalid admin token")
