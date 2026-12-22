"""ffmpeg helpers and signal-based key detection."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

PITCH_NAMES = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
MINOR_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B"]

# Albrecht & Shanahan (2013) key profiles; on harmonic-rich test audio they beat Krumhansl–Kessler,
# which tends to land a fifth away.
MAJOR_PROFILE = np.array([0.238, 0.006, 0.111, 0.006, 0.137, 0.094, 0.016, 0.214, 0.009, 0.080, 0.008, 0.081])
MINOR_PROFILE = np.array([0.220, 0.006, 0.104, 0.123, 0.019, 0.103, 0.012, 0.214, 0.062, 0.022, 0.061, 0.052])

KEY_SAMPLE_RATE = 11025
FRAME = 4096
HOP = 2048
MIDI_GRID = np.arange(33, 96)
CHROMA_MIDI_RANGE = (36, 84)
# Harmonic number -> semitones above the fundamental.
HARMONICS = ((1, 0), (2, 12), (3, 19), (4, 24), (5, 28), (6, 31))


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "quiet", "-show_format", "-of", "json", str(path)],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(json.loads(out.stdout)["format"]["duration"])


def transcode_for_model(src: Path, dest: Path) -> Path:
    """Mono 64 kbps MP3: Gemini downsamples audio to 16 kHz anyway, and a 45-minute set lands near 20 MB."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "22050", "-b:a", "64k", str(dest)],
        check=True,
        capture_output=True,
    )
    return dest


def decode_segment(src: Path, start: float, duration: float, sample_rate: int = KEY_SAMPLE_RATE) -> np.ndarray:
    out = subprocess.run(
        [
            "ffmpeg", "-v", "error", "-ss", f"{max(0.0, start):.2f}", "-t", f"{max(0.0, duration):.2f}",
            "-i", str(src), "-ac", "1", "-ar", str(sample_rate), "-f", "f32le", "-",
        ],
        capture_output=True,
        check=True,
    )
    return np.frombuffer(out.stdout, dtype=np.float32)


def _semitone_bins(sample_rate: int) -> list[np.ndarray]:
    freqs = np.fft.rfftfreq(FRAME, 1.0 / sample_rate)
    midi = 69 + 12 * np.log2(np.maximum(freqs, 1e-6) / 440.0)
    return [np.flatnonzero((midi >= m - 0.5) & (midi < m + 0.5)) for m in MIDI_GRID]


def chroma(samples: np.ndarray, sample_rate: int = KEY_SAMPLE_RATE) -> np.ndarray:
    """Pitch-class profile of a segment.

    Each semitone's salience sums its own peak with its overtones' peaks, so a note's harmonics
    (the 3rd lands a fifth up) count toward the note instead of toward a different key.
    Frames are normalized so loud passages don't dominate.
    """
    if samples.size < FRAME:
        return np.zeros(12)
    bins = _semitone_bins(sample_rate)
    keep = (MIDI_GRID >= CHROMA_MIDI_RANGE[0]) & (MIDI_GRID <= CHROMA_MIDI_RANGE[1])
    pitch_class = MIDI_GRID[keep] % 12
    to_chroma = np.zeros((keep.sum(), 12))
    to_chroma[np.arange(keep.sum()), pitch_class] = 1.0

    window = np.hanning(FRAME).astype(np.float32)
    n_frames = 1 + (samples.size - FRAME) // HOP
    total = np.zeros(12)
    for block_start in range(0, n_frames, 256):
        idx = np.arange(block_start, min(n_frames, block_start + 256))[:, None] * HOP + np.arange(FRAME)
        spectrum = np.abs(np.fft.rfft(samples[idx] * window, axis=1))
        pitch = np.zeros((spectrum.shape[0], MIDI_GRID.size))
        for i, b in enumerate(bins):
            if b.size:
                pitch[:, i] = spectrum[:, b].max(axis=1)
        salience = np.zeros_like(pitch)
        for harmonic, shift in HARMONICS:
            salience[:, : MIDI_GRID.size - shift] += 0.8 ** (harmonic - 1) * pitch[:, shift:]
        frame_chroma = salience[:, keep] @ to_chroma
        norms = frame_chroma.sum(axis=1, keepdims=True)
        voiced = norms[:, 0] > 1e-3
        total += (frame_chroma[voiced] / norms[voiced]).sum(axis=0)
    return total


def key_name(tonic: int, minor: bool) -> str:
    return f"{MINOR_NAMES[tonic]}m" if minor else PITCH_NAMES[tonic]


def relative_of(tonic: int, minor: bool) -> tuple[int, bool]:
    return ((tonic + 3) % 12, False) if minor else ((tonic + 9) % 12, True)


@dataclass(frozen=True)
class KeyEstimate:
    key: str
    relative: str
    correlation: float
    margin: float

    @property
    def confidence(self) -> str:
        """`margin` is the lead over the best key outside the relative pair, which shares every note."""
        if self.correlation >= 0.7 and self.margin >= 0.1:
            return "high"
        if self.correlation >= 0.5 and self.margin >= 0.04:
            return "medium"
        return "low"


def estimate_key(pitch_classes: np.ndarray) -> KeyEstimate | None:
    if not np.any(pitch_classes):
        return None
    scores: dict[tuple[int, bool], float] = {}
    for tonic in range(12):
        scores[(tonic, False)] = float(np.corrcoef(pitch_classes, np.roll(MAJOR_PROFILE, tonic))[0, 1])
        scores[(tonic, True)] = float(np.corrcoef(pitch_classes, np.roll(MINOR_PROFILE, tonic))[0, 1])
    best = max(scores, key=scores.get)
    relative = relative_of(*best)
    runner_up = max(v for k, v in scores.items() if k not in (best, relative))
    return KeyEstimate(
        key=key_name(*best),
        relative=key_name(*relative),
        correlation=round(scores[best], 3),
        margin=round(scores[best] - runner_up, 3),
    )


def detect_key(src: Path, start: float, end: float) -> KeyEstimate | None:
    if end - start < 10:
        return None
    return estimate_key(chroma(decode_segment(src, start, end - start)))
