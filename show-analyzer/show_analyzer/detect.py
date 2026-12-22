"""Turn a Dropbox folder listing into shows (one folder per show, one audio file per set)."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import PurePosixPath

from .config import AUDIO_EXTENSIONS
from .dropbox_client import DropboxFile

SINGER_CLIPS_FOLDER = "_singers"


@dataclass(frozen=True)
class ShowCandidate:
    id: str
    name: str
    folder: str
    show_date: str
    sets: list[DropboxFile]
    fingerprint: str
    last_modified: datetime

    def is_settled(self, now: datetime, settle_minutes: int) -> bool:
        return now - self.last_modified >= timedelta(minutes=settle_minutes)


def natural_key(name: str) -> list:
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", name)]


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "show"


_DATE_PATTERNS = (
    (re.compile(r"(20\d\d)[-_. ](\d{1,2})[-_. ](\d{1,2})"), ("y", "m", "d")),
    (re.compile(r"(\d{1,2})[-_. ](\d{1,2})[-_. ](20\d\d)"), ("m", "d", "y")),
    (re.compile(r"(\d{1,2})[-_. ](\d{1,2})[-_. ](\d\d)(?!\d)"), ("m", "d", "yy")),
)


def parse_show_date(text: str) -> str | None:
    for pattern, order in _DATE_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        parts = dict(zip(order, match.groups()))
        year = int(parts["y"]) if "y" in parts else 2000 + int(parts["yy"])
        try:
            return datetime(year, int(parts["m"]), int(parts["d"])).date().isoformat()
        except ValueError:
            continue
    return None


def _relative(path: str, root: str) -> str | None:
    root_norm = root.rstrip("/").lower()
    if root_norm and not path.lower().startswith(root_norm + "/"):
        return None
    return path[len(root_norm) + 1 :] if root_norm else path.lstrip("/")


def _is_audio(name: str) -> bool:
    return name.lower().endswith(AUDIO_EXTENSIONS) and not name.startswith((".", "_"))


def singer_clips(files: list[DropboxFile], root: str) -> dict[str, DropboxFile]:
    """Reference clips named after each singer, e.g. `<root>/_singers/Lindsey.mp3`."""
    clips: dict[str, DropboxFile] = {}
    for f in files:
        rel = _relative(f.path, root)
        if rel is None:
            continue
        parts = PurePosixPath(rel).parts
        if len(parts) == 2 and parts[0].lower() == SINGER_CLIPS_FOLDER and f.name.lower().endswith(AUDIO_EXTENSIONS):
            clips[PurePosixPath(f.name).stem.strip()] = f
    return clips


def group_shows(files: list[DropboxFile], root: str) -> list[ShowCandidate]:
    groups: dict[str, list[DropboxFile]] = {}
    names: dict[str, str] = {}
    for f in files:
        rel = _relative(f.path, root)
        if rel is None or not _is_audio(f.name):
            continue
        parts = PurePosixPath(rel).parts
        if any(p.startswith(("_", ".")) for p in parts[:-1]):
            continue
        if len(parts) > 1:
            folder = str(PurePosixPath(f.path).parent)
            key, name = folder.lower(), parts[-2]
        else:
            # Loose files in the root: group by upload day.
            day = f.server_modified.date().isoformat()
            key, name = f"{root.lower()}#{day}", f"Uploads {day}"
        groups.setdefault(key, []).append(f)
        names[key] = name

    shows: list[ShowCandidate] = []
    for key, set_files in groups.items():
        set_files = sorted(set_files, key=lambda f: natural_key(f.name))
        name = names[key]
        fingerprint = hashlib.sha1(
            "\n".join(f"{f.path.lower()}|{f.content_hash}" for f in set_files).encode()
        ).hexdigest()
        last_modified = max(f.server_modified for f in set_files)
        show_date = parse_show_date(name) or parse_show_date(set_files[0].name) or min(
            f.server_modified for f in set_files
        ).date().isoformat()
        shows.append(
            ShowCandidate(
                id=f"{slugify(name)}-{hashlib.sha1(key.encode()).hexdigest()[:8]}",
                name=name,
                folder=str(PurePosixPath(set_files[0].path).parent),
                show_date=show_date,
                sets=set_files,
                fingerprint=fingerprint,
                last_modified=last_modified,
            )
        )
    return sorted(shows, key=lambda s: (s.show_date, s.name))


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
