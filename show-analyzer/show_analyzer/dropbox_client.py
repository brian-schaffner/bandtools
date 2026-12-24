"""Minimal Dropbox HTTP API client: list a folder tree and download files."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import httpx

from .config import Settings

API = "https://api.dropboxapi.com"
CONTENT = "https://content.dropboxapi.com"


@dataclass(frozen=True)
class DropboxFile:
    path: str
    name: str
    size: int
    server_modified: datetime
    content_hash: str

    @classmethod
    def from_entry(cls, entry: dict) -> "DropboxFile":
        return cls(
            path=entry["path_display"],
            name=entry["name"],
            size=int(entry.get("size", 0)),
            server_modified=datetime.fromisoformat(entry["server_modified"].replace("Z", "+00:00")),
            content_hash=entry.get("content_hash") or entry.get("rev", ""),
        )


class DropboxError(RuntimeError):
    pass


class DropboxClient:
    def __init__(self, settings: Settings, http: httpx.Client | None = None):
        self._settings = settings
        self._http = http or httpx.Client(timeout=httpx.Timeout(60.0, read=600.0))
        self._token = settings.dropbox_access_token
        self._token_expires = float("inf") if self._token and not settings.dropbox_refresh_token else 0.0

    def _access_token(self) -> str:
        s = self._settings
        if s.dropbox_refresh_token and time.time() >= self._token_expires - 60:
            res = self._http.post(
                f"{API}/oauth2/token",
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": s.dropbox_refresh_token,
                    "client_id": s.dropbox_app_key,
                    "client_secret": s.dropbox_app_secret,
                },
            )
            if res.status_code != 200:
                raise DropboxError(f"Dropbox token refresh failed ({res.status_code}): {res.text[:300]}")
            body = res.json()
            self._token = body["access_token"]
            self._token_expires = time.time() + int(body.get("expires_in", 14400))
        if not self._token:
            raise DropboxError("Dropbox is not configured")
        return self._token

    def _rpc(self, endpoint: str, payload: dict) -> dict:
        res = self._http.post(
            f"{API}/2/{endpoint}",
            headers={"Authorization": f"Bearer {self._access_token()}"},
            json=payload,
        )
        if res.status_code != 200:
            raise DropboxError(f"Dropbox {endpoint} failed ({res.status_code}): {res.text[:300]}")
        return res.json()

    def list_files(self, folder: str) -> list[DropboxFile]:
        body = self._rpc(
            "files/list_folder",
            {"path": folder, "recursive": True, "include_deleted": False, "limit": 2000},
        )
        entries = list(body.get("entries", []))
        while body.get("has_more"):
            body = self._rpc("files/list_folder/continue", {"cursor": body["cursor"]})
            entries.extend(body.get("entries", []))
        return [DropboxFile.from_entry(e) for e in entries if e.get(".tag") == "file"]

    def download(self, path: str, dest: Path) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        headers = {
            "Authorization": f"Bearer {self._access_token()}",
            "Dropbox-API-Arg": json.dumps({"path": path}),
        }
        with self._http.stream("POST", f"{CONTENT}/2/files/download", headers=headers) as res:
            if res.status_code != 200:
                res.read()
                raise DropboxError(f"Dropbox download of {path} failed ({res.status_code}): {res.text[:300]}")
            with tmp.open("wb") as out:
                for chunk in res.iter_bytes(1024 * 1024):
                    out.write(chunk)
        tmp.replace(dest)
        return dest
