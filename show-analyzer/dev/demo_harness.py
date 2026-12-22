"""Local demo harness: real Show Analyzer app/poller/pipeline/email, fake Dropbox + Gemini, local SMTP."""
import os
import ssl
import sys
import time
from email import message_from_bytes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))

import numpy as np
import uvicorn
from aiosmtpd.controller import Controller

from conftest import FakeDropbox, _chord, SR  # noqa
from show_analyzer.app import create_app
from show_analyzer.config import Settings
from show_analyzer.gemini_client import SetResult, SongResult
from show_analyzer.poller import Poller
from show_analyzer.store import Store
import subprocess

DEMO = Path(os.environ.get("DEMO_DIR", "/tmp/sa-demo"))
ROOT = "/Band/Board Mixes"
PITCH = {"C": 0, "C#": 1, "Db": 1, "D": 2, "Eb": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "Ab": 8, "A": 9, "Bb": 10, "B": 11}
SONG_SECONDS = 16
GAP = 3


def song_audio(key: str) -> np.ndarray:
    minor = key.endswith("m")
    tonic = PITCH[key[:-1] if minor else key]
    maj, mnr = [0, 12, 16, 19], [0, 12, 15, 19]
    steps = [(0, mnr), (5, mnr), (7, maj), (0, mnr)] if minor else [(0, maj), (5, maj), (7, maj), (0, maj)]
    return np.concatenate([_chord([36 + tonic + r + n for n in shape], 2.0) for r, shape in steps * 2])


def write_set(path: Path, keys: list[str]):
    parts = []
    for k in keys:
        parts += [song_audio(k), np.zeros(SR * GAP)]
    y = np.concatenate(parts)
    y = (y / np.abs(y).max() * 0.5).astype(np.float32)
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", str(path)],
                   input=y.tobytes(), check=True)
    return path


def ts(i):
    s = i * (SONG_SECONDS + GAP)
    return f"{s // 60}:{s % 60:02d}", f"{(s + SONG_SECONDS) // 60}:{(s + SONG_SECONDS) % 60:02d}"


# (title, artist, singer, played key, what the model "hears", notes)
SETS = {
    "legion-1": [
        ("Brown Eyed Girl", "Van Morrison", "Marcus", "G", "G", ""),
        ("Gimme Three Steps", "Lynyrd Skynyrd", "Marcus", "D", "D", ""),
        ("Black Velvet", "Alannah Myles", "Lindsey", "Em", "Em", ""),
        ("Wagon Wheel", "Darius Rucker", "Marcus & Lindsey", "A", "A", "Crowd sing-along on the last chorus"),
        ("Before He Cheats", "Carrie Underwood", "Lindsey", "Fm", "Fm", ""),
    ],
    "legion-2": [
        ("Mustang Sally", "Wilson Pickett", "Dana", "C", "C", ""),
        ("Folsom Prison Blues", "Johnny Cash", "Marcus", "E", "E", ""),
        ("Jolene", "Dolly Parton", "Lindsey", "C#m", "C#m", ""),
        ("Sweet Home Alabama", "Lynyrd Skynyrd", "Marcus", "D", "G", "Segues straight in from Jolene"),
    ],
    "hideaway-1": [
        ("Brown Eyed Girl", "Van Morrison", "Marcus", "G", "G", ""),
        ("Black Velvet", "Alannah Myles", "Lindsey", "Em", "Em", ""),
        ("Take Me Home, Country Roads", "John Denver", "Dana", "A", "A", ""),
        ("[Unidentified blues shuffle]", "Unknown", "Instrumental", "E", "?", "Band vamp while the singers swapped mics"),
        ("Wagon Wheel", "Darius Rucker", "Marcus & Lindsey", "Bb", "A", "False start, restarted after 0:05"),
        ("Gunpowder & Lead", "Miranda Lambert", "Lindsey", "Am", "C", ""),
    ],
    "hideaway-2": [
        ("Mustang Sally", "Wilson Pickett", "Dana", "C", "C", ""),
        ("Jolene", "Dolly Parton", "Lindsey", "C#m", "C#m", ""),
        ("Friends in Low Places", "Garth Brooks", "Marcus", "A", "A", ""),
        ("Sweet Home Alabama", "Lynyrd Skynyrd", "Marcus", "D", "D", ""),
        ("Before He Cheats", "Carrie Underwood", "Lindsey", "Fm", "Fm", ""),
    ],
    "hideaway-3": [
        ("Tennessee Whiskey", "Chris Stapleton", "Marcus", "A", "A", ""),
        ("Gimme Three Steps", "Lynyrd Skynyrd", "Marcus", "D", "D", ""),
        ("Folsom Prison Blues", "Johnny Cash", "Marcus", "E", "E", ""),
        ("Black Velvet", "Alannah Myles", "Dana", "Em", "Em", "Dana covered the lead"),
    ],
}
SUMMARIES = {
    "legion-1": "A steady, confident opener that built energy song by song. Vocals sat clearly on top of the mix.",
    "legion-2": "Shorter set with a strong finish; the Jolene-into-Sweet Home segue landed well.",
    "hideaway-1": "Opened hot, dipped in the middle during the instrumental vamp and the Wagon Wheel restart, then recovered.",
    "hideaway-2": "The tightest set of the night, with crowd energy peaking on Friends in Low Places.",
    "hideaway-3": "A loose, fun closer heavy on Marcus; the room had thinned out by the end.",
}


class DemoAnalyzer:
    model = "gemini-4-carbon (demo stand-in)"

    def analyze_set(self, audio_path, *, set_label, **kw):
        key = CURRENT[set_label]
        time.sleep(4)
        songs = []
        for i, (title, artist, singer, _played, heard, notes) in enumerate(SETS[key]):
            start, end = ts(i)
            songs.append(SongResult(title=title, artist=artist, start=start, end=end, lead_singer=singer,
                                    singer_confidence="medium" if singer == "Dana" and notes else "high",
                                    key=heard, tempo_bpm=[118, 96, 104, 76, 132, 88][i % 6],
                                    title_confidence="low" if artist == "Unknown" else "high", notes=notes))
        return SetResult(songs=songs, set_summary=SUMMARIES[key])


CURRENT: dict = {}


class LabelledDropbox(FakeDropbox):
    def download(self, path, dest):
        show = "legion" if "Legion" in path else "hideaway"
        n = path.rsplit("Set ", 1)[-1].split(".")[0]
        total = 2 if show == "legion" else 3
        CURRENT[f"Set {n} of {total} (Set {n}.wav)"] = f"{show}-{n}"
        return super().download(path, dest)


mails = []


class Handler:
    async def handle_DATA(self, server, session, envelope):
        mails.append(envelope.content)
        n = len(mails)
        (DEMO / f"email-{n}.eml").write_bytes(envelope.content)
        msg = message_from_bytes(envelope.content)
        for part in msg.walk():
            if part.get_content_type() == "text/html":
                (DEMO / f"email-{n}.html").write_bytes(part.get_payload(decode=True))
        print(f"[smtp] captured email {n}: {msg['Subject']} -> {msg['To']}", flush=True)
        return "250 OK"


def main():
    wav_dir = DEMO / "wavs"
    files = {}
    for key, songs in SETS.items():
        show, n = key.split("-")
        folder = "2026-12-12 Legion Post 81" if show == "legion" else "2026-12-19 The Hideaway"
        files[f"{ROOT}/{folder}/Set {n}.wav"] = write_set(wav_dir / f"{key}.wav", [s[3] for s in songs])

    ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ctx.load_cert_chain(DEMO / "cert.pem", DEMO / "key.pem")
    Controller(Handler(), hostname="127.0.0.1", port=2525, tls_context=ctx).start()
    os.environ.update(SMTP_HOST="127.0.0.1", SMTP_PORT="2525", EMAIL_FROM="Band Tools <bandtools@example.com>")

    legion = {p: f for p, f in files.items() if "Legion" in p}
    hideaway = {p: f for p, f in files.items() if "Hideaway" in p}
    source = LabelledDropbox(legion)
    settings = Settings(
        data_dir=DEMO / "data", work_dir=DEMO / "work", dropbox_folder=ROOT,
        dropbox_app_key="demo", dropbox_app_secret="demo", dropbox_refresh_token="demo", dropbox_access_token="",
        gemini_api_key="demo", model="gemini-4-carbon", singers=["Lindsey", "Marcus", "Dana"],
        poll_seconds=3600, settle_minutes=0, notify_email="brian@example.com",
        app_url="http://localhost:8090", auth_disabled=True,
    )
    poller = Poller(settings, Store(settings.data_dir), source=source, analyzer=DemoAnalyzer())
    if os.environ.get("DEMO_PRESEED") == "1":
        poller.check_now()
    app = create_app(settings, poller=poller)

    @app.post("/demo/upload-hideaway")
    def upload():
        source.local.update(hideaway)
        return {"ok": True}

    uvicorn.run(app, host="127.0.0.1", port=8004, log_level="info")


if __name__ == "__main__":
    main()
