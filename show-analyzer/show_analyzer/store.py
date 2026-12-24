"""One JSON record per show under the data directory, plus the poller's state."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

ShowRecord = dict[str, Any]


class Store:
    def __init__(self, data_dir: Path):
        self.shows_dir = data_dir / "shows"
        self.state_path = data_dir / "state.json"
        self.shows_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _write(self, path: Path, data: Any) -> None:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2))
        os.replace(tmp, path)

    def _show_path(self, show_id: str) -> Path:
        if not show_id or "/" in show_id or show_id.startswith("."):
            raise ValueError("bad show id")
        return self.shows_dir / f"{show_id}.json"

    def get(self, show_id: str) -> ShowRecord | None:
        try:
            path = self._show_path(show_id)
        except ValueError:
            return None
        if not path.exists():
            return None
        return json.loads(path.read_text())

    def save(self, record: ShowRecord) -> None:
        with self._lock:
            self._write(self._show_path(record["id"]), record)

    def all(self) -> list[ShowRecord]:
        records = []
        for path in self.shows_dir.glob("*.json"):
            try:
                records.append(json.loads(path.read_text()))
            except json.JSONDecodeError:
                continue
        return sorted(records, key=lambda r: (r.get("show_date", ""), r.get("name", "")), reverse=True)

    def state(self) -> dict[str, Any]:
        if not self.state_path.exists():
            return {}
        return json.loads(self.state_path.read_text())

    def update_state(self, **changes: Any) -> dict[str, Any]:
        with self._lock:
            state = self.state() | changes
            self._write(self.state_path, state)
            return state
