"""HTTP API for the dashboard (served at /api/show-analyzer/ behind nginx)."""

from __future__ import annotations

import logging
from collections import Counter
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException

from .auth import require_user
from .config import Settings, load_settings
from .poller import Poller
from .stats import cross_show, summarize
from .store import Store


def create_app(settings: Settings | None = None, *, poller: Poller | None = None, start_poller: bool = True) -> FastAPI:
    settings = settings or load_settings()
    store = poller.store if poller else Store(settings.data_dir)
    poller = poller or Poller(settings, store)
    user = require_user(settings)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        logging.basicConfig(level=logging.INFO)
        if start_poller:
            poller.start()
        yield
        poller.stop()

    app = FastAPI(title="Show Analyzer", lifespan=lifespan)

    @app.get("/health")
    def health():
        # Public, so counts and flags only: no show names, folders or error text.
        state = store.state()
        return {
            "status": "healthy",
            "service": "show-analyzer",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "dropbox_configured": settings.dropbox_configured,
            "gemini_configured": settings.gemini_configured,
            "email_configured": settings.email_configured,
            "checking": bool(state.get("running")),
            "last_check_at": state.get("last_check_at"),
            "last_check_ok": None if not state.get("last_check_at") else not state.get("last_error"),
            "shows": dict(Counter(r["status"] for r in store.all())),
            "sets": dict(Counter(x["status"] for r in store.all() for x in r["sets"])),
        }

    @app.get("/status")
    def status(_: str = Depends(user)):
        return {
            "poller": store.state(),
            "config": {
                "dropbox_folder": settings.dropbox_folder or None,
                "dropbox_configured": settings.dropbox_configured,
                "gemini_configured": settings.gemini_configured,
                "email_configured": settings.email_configured,
                "notify_email": settings.notify_email or None,
                "model": settings.model,
                "singers": settings.singers,
                "poll_minutes": settings.poll_seconds // 60,
                "settle_minutes": settings.settle_minutes,
            },
        }

    @app.post("/check")
    def check(_: str = Depends(user)):
        poller.wake()
        return {"ok": True}

    @app.get("/shows")
    def shows(_: str = Depends(user)):
        return [summarize(r) for r in store.all()]

    @app.get("/shows/{show_id}")
    def show(show_id: str, _: str = Depends(user)):
        record = store.get(show_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Show not found")
        return record

    @app.post("/shows/{show_id}/reanalyze")
    def reanalyze(show_id: str, _: str = Depends(user)):
        record = store.get(show_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Show not found")
        if record["status"] == "analyzing" and store.state().get("running"):
            raise HTTPException(status_code=409, detail="This show is being analyzed right now.")
        record["status"] = "queued"
        store.save(record)
        poller.wake()
        return {"ok": True}

    @app.get("/stats")
    def stats(_: str = Depends(user)):
        return cross_show(store.all())

    return app
