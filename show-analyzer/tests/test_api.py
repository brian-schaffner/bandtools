import pytest
from fastapi.testclient import TestClient

from conftest import FakeAnalyzer, FakeDropbox, song, with_settings
from show_analyzer import auth
from show_analyzer.app import create_app
from show_analyzer.gemini_client import SetResult
from show_analyzer.poller import Poller
from show_analyzer.store import Store

ROOT = "/Band/Board Mixes"


@pytest.fixture
def analyzed(settings, set_wavs):
    analyzer = FakeAnalyzer({
        "Set 1": SetResult(songs=[song("Wagon Wheel", "0:00", "0:32", singer="Brian"),
                                  song("Black Magic Woman", "0:36", "1:08")]),
    })
    poller = Poller(
        settings, Store(settings.data_dir),
        source=FakeDropbox({f"{ROOT}/2026-12-19 Hideaway/set1.wav": set_wavs["set1"],
                            f"{ROOT}/2026-12-12 Legion/set1.wav": set_wavs["set1"]}),
        analyzer=analyzer, send_email=lambda *a: None,
    )
    poller.check_now()
    return poller


def test_requires_a_signed_in_user(settings, analyzed, monkeypatch):
    monkeypatch.setattr(auth, "session_email", lambda s, token: "me@example.com" if token == "good" else None)
    client = TestClient(create_app(settings, poller=analyzed, start_poller=False))
    assert client.get("/health").status_code == 200
    assert client.get("/shows").status_code == 401
    assert client.get("/shows", headers={"X-Session-ID": "bad"}).status_code == 401
    assert client.get("/shows", headers={"X-Session-ID": "good"}).status_code == 200

    locked = with_settings(settings, allowed_emails=["someone@else.com"])
    client = TestClient(create_app(locked, poller=analyzed, start_poller=False))
    assert client.get("/shows", headers={"X-Session-ID": "good"}).status_code == 403


def test_shows_detail_stats_and_reanalyze(settings, analyzed):
    client = TestClient(create_app(with_settings(settings, auth_disabled=True), poller=analyzed, start_poller=False))
    shows = client.get("/shows").json()
    assert [s["name"] for s in shows] == ["2026-12-19 Hideaway", "2026-12-12 Legion"]
    assert shows[0]["song_count"] == 2 and shows[0]["singers"] == {"Brian": 1, "Lindsey": 1}

    detail = client.get(f"/shows/{shows[0]['id']}").json()
    assert [s["title"] for s in detail["sets"][0]["songs"]] == ["Wagon Wheel", "Black Magic Woman"]
    assert client.get("/shows/nope").status_code == 404
    assert client.get("/shows/..%2Fstate").status_code == 404

    stats = client.get("/stats").json()
    assert stats["show_count"] == 2
    assert stats["songs"][0]["plays"] == 2
    assert stats["singers"] == {"Brian": 2, "Lindsey": 2}

    status = client.get("/status").json()
    assert status["config"]["singers"] == ["Lindsey", "Brian"]
    assert status["poller"]["shows_seen"] == 2

    assert client.post(f"/shows/{shows[0]['id']}/reanalyze").json() == {"ok": True}
    assert client.get(f"/shows/{shows[0]['id']}").json()["status"] == "queued"
    assert client.post("/check").json() == {"ok": True}
