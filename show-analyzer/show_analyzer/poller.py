"""Background thread: check the Dropbox folder on a timer (or on demand) and analyze new shows."""

from __future__ import annotations

import logging
import threading
from datetime import timedelta
from typing import Callable

from .config import Settings
from .detect import group_shows, singer_clips, utcnow
from .dropbox_client import DropboxClient
from .gemini_client import GeminiSetAnalyzer, SetAnalyzer
from .notify import send_show_email
from .pipeline import analyze_show, new_record
from .store import ShowRecord, Store

log = logging.getLogger("show-analyzer")
DONE = ("complete", "partial", "error")
FIRST_CHECK_DELAY_SECONDS = 30


class Poller:
    def __init__(
        self,
        settings: Settings,
        store: Store,
        *,
        source: DropboxClient | None = None,
        analyzer: SetAnalyzer | None = None,
        send_email: Callable[[ShowRecord, str, str], None] = send_show_email,
    ):
        self.settings = settings
        self.store = store
        self._source = source
        self._analyzer = analyzer
        self._send_email = send_email
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def source(self) -> DropboxClient:
        if self._source is None:
            self._source = DropboxClient(self.settings)
        return self._source

    @property
    def analyzer(self) -> SetAnalyzer:
        if self._analyzer is None:
            self._analyzer = GeminiSetAnalyzer(
                self.settings.gemini_api_key, self.settings.model, self.settings.singer_notes
            )
        return self._analyzer

    def start(self) -> None:
        self.store.update_state(running=False)
        self._thread = threading.Thread(target=self._loop, name="show-analyzer-poller", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def wake(self) -> None:
        self._wake.set()

    def _loop(self) -> None:
        delay = FIRST_CHECK_DELAY_SECONDS
        while not self._stop.is_set():
            self.store.update_state(next_check_at=(utcnow() + timedelta(seconds=delay)).isoformat())
            self._wake.wait(timeout=delay)
            self._wake.clear()
            if self._stop.is_set():
                return
            try:
                self.check_now()
            except Exception:  # noqa: BLE001 - keep the loop alive; the error is in state.json
                log.exception("Dropbox check failed")
            delay = self.settings.poll_seconds

    def check_now(self) -> list[ShowRecord]:
        s = self.settings
        self.store.update_state(running=True, last_check_started_at=utcnow().isoformat())
        processed: list[ShowRecord] = []
        try:
            if not s.dropbox_configured:
                raise RuntimeError("Dropbox is not configured (set SHOW_ANALYZER_DROPBOX_FOLDER and DROPBOX_* secrets).")
            files = self.source.list_files(s.dropbox_folder)
            candidates = [c for c in group_shows(files, s.dropbox_folder) if c.show_date >= s.since]
            clips = singer_clips(files, s.dropbox_folder)
            now = utcnow()

            ready = []
            for candidate in candidates:
                record = self.store.get(candidate.id)
                same_files = record is not None and record["fingerprint"] == candidate.fingerprint
                if same_files and record["status"] in DONE:
                    continue
                if not candidate.is_settled(now, s.settle_minutes):
                    if not (same_files and record["status"] == "waiting"):
                        self.store.save(new_record(candidate, "waiting"))
                    continue
                ready.append(candidate)

            if ready and not s.gemini_configured:
                for candidate in ready:
                    self.store.save(new_record(candidate, "queued"))
                raise RuntimeError("Gemini is not configured (set GEMINI_API_KEY).")

            for candidate in ready:
                log.info("Analyzing %s (%d sets)", candidate.name, len(candidate.sets))
                record = analyze_show(
                    candidate,
                    store=self.store,
                    source=self.source,
                    analyzer=self.analyzer,
                    singers=s.singers,
                    clips=clips,
                    work_dir=s.work_dir,
                )
                self._notify(record)
                processed.append(record)

            self.store.update_state(
                last_check_at=utcnow().isoformat(),
                last_error=None,
                files_seen=len(files),
                shows_seen=len(candidates),
                singer_clips=sorted(clips),
            )
        except Exception as exc:
            self.store.update_state(last_check_at=utcnow().isoformat(), last_error=str(exc)[:500])
            raise
        finally:
            self.store.update_state(running=False)
        return processed

    def _notify(self, record: ShowRecord) -> None:
        s = self.settings
        if not s.email_configured:
            return
        try:
            self._send_email(record, s.notify_email, s.dashboard_url(record["id"]))
            record["notified_at"] = utcnow().isoformat()
            record["notify_error"] = None
        except Exception as exc:  # noqa: BLE001 - the analysis is still saved and on the dashboard
            log.exception("Email for %s failed", record["name"])
            record["notify_error"] = str(exc)[:300]
        self.store.save(record)
