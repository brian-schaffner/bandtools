"""Settings read from the environment (Fly secrets in production)."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

DEFAULT_MODEL = "gemini-4-carbon"
AUDIO_EXTENSIONS = (".wav", ".wave", ".aif", ".aiff", ".flac", ".mp3", ".m4a")


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _list(value: str) -> list[str]:
    return [item.strip() for item in re.split(r"[,\n]", value) if item.strip()]


def parse_singers(value: str) -> tuple[list[str], dict[str, str]]:
    """"Lindsey (keyboard, most leads), David" -> names, plus notes that help the model tell voices apart."""
    names: list[str] = []
    notes: dict[str, str] = {}
    for item in re.split(r"[,\n](?![^()]*\))", value):
        match = re.fullmatch(r"\s*([^()]+?)\s*(?:\(([^()]*)\))?\s*", item)
        if not match:
            continue
        names.append(match[1])
        if match[2] and match[2].strip():
            notes[match[1]] = match[2].strip()
    return names, notes


def _since(value: str) -> str:
    return date.fromisoformat(value).isoformat() if value else ""


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    work_dir: Path
    dropbox_folder: str
    dropbox_app_key: str
    dropbox_app_secret: str
    dropbox_refresh_token: str
    dropbox_access_token: str
    gemini_api_key: str
    model: str
    singers: list[str] = field(default_factory=list)
    singer_notes: dict[str, str] = field(default_factory=dict)
    poll_seconds: int = 3600
    settle_minutes: int = 20
    since: str = ""  # ISO date; older shows are ignored
    notify_email: str = ""
    app_url: str = ""
    setloader_url: str = "http://127.0.0.1:8002"
    setloader_secret: str = ""
    allowed_emails: list[str] = field(default_factory=list)
    auth_disabled: bool = False

    @property
    def dropbox_configured(self) -> bool:
        has_refresh = bool(self.dropbox_refresh_token and self.dropbox_app_key and self.dropbox_app_secret)
        return bool(self.dropbox_folder) and (has_refresh or bool(self.dropbox_access_token))

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key)

    @property
    def email_configured(self) -> bool:
        return bool(_env("SMTP_HOST") and self.notify_email)

    def dashboard_url(self, show_id: str | None = None) -> str:
        base = f"{self.app_url.rstrip('/')}/show-analyzer"
        return f"{base}?show={show_id}" if show_id else base


def load_settings() -> Settings:
    singers, singer_notes = parse_singers(_env("SHOW_ANALYZER_SINGERS"))
    data_dir = Path(_env("SHOW_ANALYZER_DATA_DIR", "/data/show-analyzer"))
    return Settings(
        data_dir=data_dir,
        # Board mixes are hundreds of MB each; keep them off the small persistent volume.
        work_dir=Path(_env("SHOW_ANALYZER_WORK_DIR", "/tmp/show-analyzer")),
        dropbox_folder=_env("SHOW_ANALYZER_DROPBOX_FOLDER").rstrip("/"),
        dropbox_app_key=_env("DROPBOX_APP_KEY"),
        dropbox_app_secret=_env("DROPBOX_APP_SECRET"),
        dropbox_refresh_token=_env("DROPBOX_REFRESH_TOKEN"),
        dropbox_access_token=_env("DROPBOX_ACCESS_TOKEN"),
        gemini_api_key=_env("GEMINI_API_KEY") or _env("GOOGLE_API_KEY"),
        model=_env("SHOW_ANALYZER_MODEL", DEFAULT_MODEL),
        singers=singers,
        singer_notes=singer_notes,
        poll_seconds=max(60, int(_env("SHOW_ANALYZER_POLL_SECONDS", "3600"))),
        settle_minutes=max(0, int(_env("SHOW_ANALYZER_SETTLE_MINUTES", "20"))),
        since=_since(_env("SHOW_ANALYZER_SINCE")),
        notify_email=_env("SHOW_ANALYZER_NOTIFY_EMAIL") or _env("LOGISTICS_EMAIL_TO"),
        app_url=_env("APP_URL") or f"https://{_env('FLY_APP_NAME', 'bandtools')}.fly.dev",
        setloader_url=_env("SETLOADER_INTERNAL_URL", "http://127.0.0.1:8002").rstrip("/"),
        setloader_secret=_env("SETLOADER_SECRET") or _env("SECRET"),
        allowed_emails=[e.lower() for e in _list(_env("SHOW_ANALYZER_ALLOWED_EMAILS") or _env("ALLOWED_EMAILS"))],
        auth_disabled=_env("SHOW_ANALYZER_AUTH").lower() == "off",
    )
