from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from show_analyzer.config import Settings  # noqa: E402
from show_analyzer.dropbox_client import DropboxFile  # noqa: E402
from show_analyzer.gemini_client import SetResult, SongResult  # noqa: E402

SR = 22050
CHORDS = {
    "G": [43, 55, 59, 62], "C": [48, 52, 55, 60], "D": [50, 54, 57, 62], "Em": [40, 52, 55, 59],
    "Am": [45, 57, 60, 64], "Dm": [50, 53, 57, 62], "E": [40, 56, 59, 64], "F": [41, 53, 57, 60],
}
G_MAJOR = ["G", "C", "D", "G", "Em", "C", "D", "G"]
A_MINOR = ["Am", "Dm", "E", "Am", "F", "Dm", "E", "Am"]


def _chord(midis: list[int], seconds: float) -> np.ndarray:
    t = np.arange(int(SR * seconds)) / SR
    y = np.zeros_like(t)
    for m in midis:
        f = 440 * 2 ** ((m - 69) / 12)
        for harmonic, amp in ((1, 1.0), (2, 0.5), (3, 0.3)):
            y += amp * np.sin(2 * np.pi * f * harmonic * t)
    return y * np.exp(-t * 0.8)


def write_set(path: Path, progressions: list[list[str]], gap_seconds: float = 4.0) -> Path:
    """Each progression becomes one ~32 s "song", separated by silence."""
    parts = []
    for prog in progressions:
        parts.append(np.concatenate([_chord(CHORDS[c], 2.0) for _ in range(2) for c in prog]))
        parts.append(np.zeros(int(SR * gap_seconds)))
    y = np.concatenate(parts)
    y = (y / np.abs(y).max() * 0.5).astype(np.float32)
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", str(path)],
        input=y.tobytes(),
        check=True,
    )
    return path


@pytest.fixture(scope="session")
def set_wavs(tmp_path_factory) -> dict[str, Path]:
    root = tmp_path_factory.mktemp("wavs")
    return {
        "set1": write_set(root / "set1.wav", [G_MAJOR, A_MINOR]),
        "set2": write_set(root / "set2.wav", [A_MINOR]),
    }


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        work_dir=tmp_path / "work",
        dropbox_folder="/Band/Board Mixes",
        dropbox_app_key="k",
        dropbox_app_secret="s",
        dropbox_refresh_token="r",
        dropbox_access_token="",
        gemini_api_key="g",
        model="fake-model",
        singers=["Lindsey", "Brian"],
        poll_seconds=3600,
        settle_minutes=20,
        notify_email="me@example.com",
        app_url="https://bandtools.example",
        setloader_secret="secret",
    )


def dbx_file(path: str, *, minutes_ago: float = 120, content_hash: str | None = None, size: int = 1000) -> DropboxFile:
    return DropboxFile(
        path=path,
        name=path.rsplit("/", 1)[-1],
        size=size,
        server_modified=datetime.now(timezone.utc) - timedelta(minutes=minutes_ago),
        content_hash=content_hash or f"hash-{path}",
    )


class FakeDropbox:
    def __init__(self, files: dict[str, Path], *, minutes_ago: float = 120):
        self.local = dict(files)
        self.minutes_ago = minutes_ago
        self.downloads: list[str] = []

    def list_files(self, folder: str) -> list[DropboxFile]:
        return [dbx_file(p, minutes_ago=self.minutes_ago) for p in self.local]

    def download(self, path: str, dest: Path) -> Path:
        self.downloads.append(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(self.local[path], dest)
        return dest


def song(title: str, start: str, end: str, singer: str = "Lindsey", key: str = "?") -> SongResult:
    return SongResult(
        title=title, artist="Artist", start=start, end=end, lead_singer=singer,
        singer_confidence="high", key=key, tempo_bpm=120, title_confidence="high",
    )


class FakeAnalyzer:
    model = "fake-model"

    def __init__(self, results: dict[str, SetResult] | None = None, fail_on: str | None = None):
        self.results = results or {}
        self.fail_on = fail_on
        self.calls: list[dict] = []

    def analyze_set(self, audio_path, **kwargs):
        self.calls.append({"audio_path": audio_path, **kwargs})
        assert audio_path.suffix == ".mp3" and audio_path.exists()
        label = kwargs["set_label"]
        if self.fail_on and self.fail_on in label:
            raise RuntimeError("model unavailable")
        for marker, result in self.results.items():
            if marker in label:
                return result
        return SetResult(songs=[], set_summary="")


def with_settings(settings: Settings, **changes) -> Settings:
    return replace(settings, **changes)
