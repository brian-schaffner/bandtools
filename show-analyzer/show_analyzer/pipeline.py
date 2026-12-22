"""Analyze one show: download each set, ask Gemini for the set list, measure keys, save as we go."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Callable, Protocol

from . import audio
from .detect import ShowCandidate, utcnow
from .dropbox_client import DropboxFile
from .gemini_client import SetAnalyzer, SongResult
from .store import ShowRecord, Store
from .timecode import format_timecode, parse_timecode

log = logging.getLogger("show-analyzer")

PITCH_CLASS = {
    "C": 0, "B#": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "Fb": 4, "E#": 5, "F": 5,
    "F#": 6, "Gb": 6, "G": 7, "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11, "Cb": 11,
}
INSTRUMENTAL = "Instrumental"
GUEST = "Guest"


class FileSource(Protocol):
    def download(self, path: str, dest: Path) -> Path: ...


def parse_key(key: str) -> tuple[int, bool] | None:
    text = key.strip().replace("♭", "b").replace("♯", "#")
    minor = text.endswith("m") and not text.endswith("maj")
    root = text[:-1] if minor else text
    root = root[:1].upper() + root[1:]
    if root not in PITCH_CLASS:
        return None
    return PITCH_CLASS[root], minor


def keys_match(a: str, b: str) -> bool | None:
    pa, pb = parse_key(a), parse_key(b)
    if pa is None or pb is None:
        return None
    return pa == pb


def normalize_singer(name: str, singers: list[str]) -> str:
    cleaned = name.strip()
    lookup = {s.lower(): s for s in singers}
    parts = [p.strip() for p in cleaned.replace(" and ", " & ").split("&") if p.strip()]
    if parts and all(p.lower() in lookup for p in parts):
        return " & ".join(lookup[p.lower()] for p in parts)
    if cleaned.lower() in {"instrumental", "none", "no vocals", ""}:
        return INSTRUMENTAL
    if not singers:
        return cleaned
    return GUEST if cleaned.lower() == "guest" else cleaned


def build_song(
    result: SongResult,
    *,
    position: int,
    set_position: int,
    duration: float,
    singers: list[str],
    measure_key: Callable[[float, float], audio.KeyEstimate | None],
) -> dict:
    start = parse_timecode(result.start)
    end = parse_timecode(result.end)
    start = min(max(0.0, start if start is not None else 0.0), duration)
    end = min(max(start, end if end is not None else start), duration)

    measured = measure_key(start, end)
    gemini_key = result.key.strip() or "?"
    in_family = bool(measured) and any(keys_match(gemini_key, k) for k in (measured.key, measured.relative))
    if measured and measured.confidence in ("high", "medium"):
        # The audio pins down the notes; a major key and its relative minor share them, so let the model pick the mode.
        if keys_match(gemini_key, measured.relative):
            key, key_source = gemini_key, "audio+gemini"
        else:
            key, key_source = measured.key, "audio"
    elif parse_key(gemini_key):
        key, key_source = gemini_key, "gemini"
    elif measured:
        key, key_source = measured.key, "audio"
    else:
        key, key_source = "?", "none"

    return {
        "position": position,
        "set_position": set_position,
        "title": result.title.strip(),
        "artist": result.artist.strip(),
        "title_confidence": result.title_confidence,
        "start_sec": round(start, 1),
        "end_sec": round(end, 1),
        "duration_sec": round(end - start, 1),
        "lead_singer": normalize_singer(result.lead_singer, singers),
        "singer_confidence": result.singer_confidence,
        "key": key,
        "key_source": key_source,
        "audio_key": measured.key if measured else None,
        "audio_key_confidence": measured.confidence if measured else None,
        "gemini_key": gemini_key,
        "keys_agree": in_family if measured and parse_key(gemini_key) else None,
        "tempo_bpm": result.tempo_bpm or None,
        "notes": result.notes.strip(),
    }


def new_record(candidate: ShowCandidate, status: str) -> ShowRecord:
    return {
        "id": candidate.id,
        "name": candidate.name,
        "folder": candidate.folder,
        "show_date": candidate.show_date,
        "fingerprint": candidate.fingerprint,
        "status": status,
        "error": None,
        "detected_at": utcnow().isoformat(),
        "last_upload_at": candidate.last_modified.isoformat(),
        "started_at": None,
        "completed_at": None,
        "notified_at": None,
        "model": None,
        "singers": [],
        "sets": [
            {
                "index": i + 1,
                "label": f"Set {i + 1}",
                "file_name": f.name,
                "dropbox_path": f.path,
                "size_bytes": f.size,
                "status": "pending",
                "error": None,
                "duration_sec": None,
                "summary": "",
                "songs": [],
            }
            for i, f in enumerate(candidate.sets)
        ],
    }


def download_clips(source: FileSource, clips: dict[str, DropboxFile], work_dir: Path) -> dict[str, Path]:
    local: dict[str, Path] = {}
    clip_dir = work_dir / "_singers"
    for name, f in clips.items():
        dest = clip_dir / f"{f.content_hash[:16] or 'clip'}{Path(f.name).suffix.lower()}"
        if not dest.exists():
            source.download(f.path, dest)
        local[name] = dest
    return local


def analyze_show(
    candidate: ShowCandidate,
    *,
    store: Store,
    source: FileSource,
    analyzer: SetAnalyzer,
    singers: list[str],
    clips: dict[str, DropboxFile],
    work_dir: Path,
) -> ShowRecord:
    record = new_record(candidate, "analyzing")
    record["started_at"] = utcnow().isoformat()
    record["model"] = analyzer.model
    all_singers = singers + [name for name in clips if name.lower() not in {s.lower() for s in singers}]
    record["singers"] = all_singers
    store.save(record)

    show_dir = work_dir / candidate.id
    position = 0
    try:
        clip_paths = download_clips(source, clips, work_dir)
        for set_record, set_file in zip(record["sets"], candidate.sets):
            set_record["status"] = "analyzing"
            store.save(record)
            try:
                local = source.download(set_file.path, show_dir / f"set{set_record['index']}{Path(set_file.name).suffix.lower()}")
                duration = audio.probe_duration(local)
                set_record["duration_sec"] = round(duration, 1)
                compressed = audio.transcode_for_model(local, show_dir / f"set{set_record['index']}.model.mp3")
                result = analyzer.analyze_set(
                    compressed,
                    show_name=candidate.name,
                    set_label=f"{set_record['label']} of {len(candidate.sets)} ({set_file.name})",
                    duration=format_timecode(duration),
                    singers=all_singers,
                    singer_clips=clip_paths,
                )
                songs = []
                for set_position, song in enumerate(result.songs, start=1):
                    position += 1
                    songs.append(
                        build_song(
                            song,
                            position=position,
                            set_position=set_position,
                            duration=duration,
                            singers=all_singers,
                            measure_key=lambda s, e, path=local: audio.detect_key(path, s, e),
                        )
                    )
                set_record["songs"] = songs
                set_record["summary"] = result.set_summary.strip()
                set_record["status"] = "complete"
            except Exception as exc:  # noqa: BLE001 - one bad set should not sink the show
                log.exception("Set %s of %s failed", set_record["index"], candidate.name)
                set_record["status"] = "error"
                set_record["error"] = str(exc)[:500]
            finally:
                for leftover in show_dir.glob(f"set{set_record['index']}.*"):
                    leftover.unlink(missing_ok=True)
            store.save(record)
    finally:
        shutil.rmtree(show_dir, ignore_errors=True)

    statuses = {s["status"] for s in record["sets"]}
    if statuses == {"complete"}:
        record["status"] = "complete"
    elif "complete" in statuses:
        record["status"] = "partial"
        record["error"] = "Some sets could not be analyzed."
    else:
        record["status"] = "error"
        record["error"] = next((s["error"] for s in record["sets"] if s["error"]), "Analysis failed.")
    record["completed_at"] = utcnow().isoformat()
    store.save(record)
    return record
