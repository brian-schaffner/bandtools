"""Send one set's audio to Gemini and get back a structured set list."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, Field

PROMPT_PATH = Path(__file__).parent / "prompts" / "set_analysis.md"
Confidence = Literal["high", "medium", "low"]


class SongResult(BaseModel):
    title: str
    artist: str
    start: str
    end: str
    lead_singer: str
    singer_confidence: Confidence
    key: str
    tempo_bpm: int = 0
    title_confidence: Confidence
    notes: str = ""


class SetResult(BaseModel):
    songs: list[SongResult] = Field(default_factory=list)
    set_summary: str = ""


class SetAnalyzer(Protocol):
    model: str

    def analyze_set(
        self,
        audio_path: Path,
        *,
        show_name: str,
        set_label: str,
        duration: str,
        singers: list[str],
        singer_clips: dict[str, Path],
    ) -> SetResult: ...


def build_prompt(
    *,
    show_name: str,
    set_label: str,
    duration: str,
    singers: list[str],
    clip_names: list[str],
    singer_notes: dict[str, str] | None = None,
) -> str:
    clip_note = (
        "After the set recording you will hear a short reference clip of each singer, labeled with their name. "
        "Use the clips to tell their voices apart."
        if clip_names
        else "No reference clips are provided, so tell the singers apart by voice and by any names spoken on stage."
    )
    if about := [f"{name}: {note}" for name, note in (singer_notes or {}).items() if name in singers]:
        clip_note += (
            f"\nAbout the singers: {'; '.join(about)}. "
            "This is only what is usual, so go by the voice you hear on each song."
        )
    return PROMPT_PATH.read_text().format(
        show_name=show_name,
        set_label=set_label,
        duration=duration,
        singers=", ".join(singers) if singers else "(not provided; describe each lead voice, e.g. 'Male lead 1')",
        clip_note=clip_note,
    )


class GeminiSetAnalyzer:
    def __init__(self, api_key: str, model: str, singer_notes: dict[str, str] | None = None):
        from google import genai

        self._client = genai.Client(api_key=api_key)
        self.model = model
        self._singer_notes = singer_notes or {}

    def _upload(self, path: Path):
        mime = "audio/mpeg" if path.suffix.lower() == ".mp3" else None
        uploaded = self._client.files.upload(file=str(path), config={"mime_type": mime} if mime else None)
        deadline = time.time() + 300
        while uploaded.state and uploaded.state.name == "PROCESSING":
            if time.time() > deadline:
                raise TimeoutError(f"Gemini is still processing {path.name}")
            time.sleep(3)
            uploaded = self._client.files.get(name=uploaded.name)
        if uploaded.state and uploaded.state.name == "FAILED":
            raise RuntimeError(f"Gemini could not process {path.name}")
        return uploaded

    def analyze_set(self, audio_path, *, show_name, set_label, duration, singers, singer_clips):
        from google.genai import types

        uploads = []
        try:
            set_file = self._upload(audio_path)
            uploads.append(set_file)
            contents: list = [
                build_prompt(
                    show_name=show_name,
                    set_label=set_label,
                    duration=duration,
                    singers=singers,
                    clip_names=list(singer_clips),
                    singer_notes=self._singer_notes,
                ),
                set_file,
            ]
            for name, clip in singer_clips.items():
                clip_file = self._upload(clip)
                uploads.append(clip_file)
                contents += [f"Reference clip: {name}", clip_file]

            config = types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=SetResult,
                temperature=0.2,
            )
            last_error: Exception | None = None
            for attempt in range(3):
                try:
                    response = self._client.models.generate_content(model=self.model, contents=contents, config=config)
                    if isinstance(response.parsed, SetResult):
                        return response.parsed
                    return SetResult.model_validate_json(response.text or "{}")
                except Exception as exc:  # noqa: BLE001 - retried, then re-raised
                    last_error = exc
                    time.sleep(10 * (attempt + 1))
            raise RuntimeError(f"Gemini analysis failed: {last_error}") from last_error
        finally:
            for f in uploads:
                try:
                    self._client.files.delete(name=f.name)
                except Exception:  # noqa: BLE001 - uploads expire after 48 hours anyway
                    pass
