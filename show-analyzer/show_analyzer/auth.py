"""Require a signed-in Band Tools user; the Setlist Loader API says whose session a token is."""

from __future__ import annotations

import time

import httpx
from fastapi import Header, HTTPException

from .config import Settings

_cache: dict[str, tuple[str | None, float]] = {}
OK_TTL = 60.0
MISS_TTL = 10.0


def session_email(settings: Settings, token: str) -> str | None:
    hit = _cache.get(token)
    if hit and time.time() - hit[1] < (OK_TTL if hit[0] else MISS_TTL):
        return hit[0]
    email: str | None = None
    try:
        res = httpx.get(
            f"{settings.setloader_url}/user/status",
            headers={"X-Secret": settings.setloader_secret, "X-Session-ID": token},
            timeout=8.0,
        )
        if res.status_code == 200:
            data = res.json()
            candidate = str(data.get("user_email") or "").strip().lower()
            if data.get("authenticated") and candidate:
                email = candidate
    except httpx.HTTPError:
        return None
    if len(_cache) > 500:
        _cache.clear()
    _cache[token] = (email, time.time())
    return email


def require_user(settings: Settings):
    def dependency(x_session_id: str | None = Header(default=None, alias="X-Session-ID")) -> str:
        if settings.auth_disabled:
            return "dev@localhost"
        if not x_session_id or x_session_id == "guest-session" or not settings.setloader_secret:
            raise HTTPException(status_code=401, detail="Sign in to Band Tools first.")
        email = session_email(settings, x_session_id)
        if not email:
            raise HTTPException(status_code=401, detail="Sign in to Band Tools first.")
        if settings.allowed_emails and email not in settings.allowed_emails:
            raise HTTPException(status_code=403, detail="This account is not allowed to see show analyses.")
        return email

    return dependency
