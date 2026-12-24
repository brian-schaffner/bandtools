import pytest

from conftest import FakeAnalyzer, FakeDropbox, song, with_settings
from show_analyzer.gemini_client import SetResult
from show_analyzer.poller import Poller
from show_analyzer.store import Store

ROOT = "/Band/Board Mixes"


def _poller(settings, source, analyzer=None):
    sent = []
    poller = Poller(
        settings,
        Store(settings.data_dir),
        source=source,
        analyzer=analyzer or FakeAnalyzer({"Set 1": SetResult(songs=[song("Wagon Wheel", "0:00", "0:32")])}),
        send_email=lambda record, to, url: sent.append((record["id"], to, url)),
    )
    return poller, sent


@pytest.fixture
def source(set_wavs):
    return FakeDropbox({f"{ROOT}/2026-12-19 Hideaway/set1.wav": set_wavs["set1"]})


def test_new_show_is_analyzed_once_and_emailed(settings, source, monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    poller, sent = _poller(settings, source)

    processed = poller.check_now()
    assert [r["status"] for r in processed] == ["complete"]
    show_id = processed[0]["id"]
    assert sent == [(show_id, "me@example.com", f"https://bandtools.example/show-analyzer?show={show_id}")]
    assert poller.store.get(show_id)["notified_at"]
    state = poller.store.state()
    assert state["last_error"] is None and state["shows_seen"] == 1 and state["running"] is False

    assert poller.check_now() == []
    assert len(sent) == 1


def test_show_still_uploading_waits(settings, set_wavs):
    source = FakeDropbox({f"{ROOT}/Show/set1.wav": set_wavs["set1"]}, minutes_ago=5)
    poller, _ = _poller(settings, source)
    assert poller.check_now() == []
    [record] = poller.store.all()
    assert record["status"] == "waiting"
    assert source.downloads == []

    source.minutes_ago = 60
    assert [r["status"] for r in poller.check_now()] == ["complete"]


def test_changed_files_trigger_reanalysis(settings, source, set_wavs):
    poller, _ = _poller(settings, source)
    poller.check_now()
    source.local[f"{ROOT}/2026-12-19 Hideaway/set2.wav"] = set_wavs["set2"]
    [record] = poller.check_now()
    assert len(record["sets"]) == 2


def test_queued_show_is_reanalyzed(settings, source):
    poller, _ = _poller(settings, source)
    [record] = poller.check_now()
    record["status"] = "queued"
    poller.store.save(record)
    assert len(poller.check_now()) == 1


def test_missing_gemini_key_queues_and_reports(settings, source):
    poller, _ = _poller(with_settings(settings, gemini_api_key=""), source)
    with pytest.raises(RuntimeError, match="Gemini"):
        poller.check_now()
    [record] = poller.store.all()
    assert record["status"] == "queued"
    assert "Gemini" in poller.store.state()["last_error"]


def test_missing_dropbox_config_is_reported(settings, source):
    poller, _ = _poller(with_settings(settings, dropbox_folder=""), source)
    with pytest.raises(RuntimeError, match="Dropbox"):
        poller.check_now()
    assert "Dropbox" in poller.store.state()["last_error"]


def test_email_failure_is_recorded_not_raised(settings, source, monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")

    def boom(*_):
        raise OSError("connection refused")

    poller, _ = _poller(settings, source)
    poller._send_email = boom
    [record] = poller.check_now()
    assert record["notify_error"] == "connection refused"
    assert record["notified_at"] is None


def test_shows_before_since_are_ignored(settings, set_wavs):
    from conftest import FakeAnalyzer, FakeDropbox, with_settings
    from show_analyzer.poller import Poller
    from show_analyzer.store import Store

    source = FakeDropbox({
        "/Band/Board Mixes/2026 December 12 Buds/set 1.wav": set_wavs["set2"],
        "/Band/Board Mixes/2026 December 19 - The Shop/set 1.wav": set_wavs["set2"],
    })
    poller = Poller(
        with_settings(settings, since="2026-12-19"), Store(settings.data_dir),
        source=source, analyzer=FakeAnalyzer(), send_email=lambda *a: None,
    )
    assert [r["show_date"] for r in poller.check_now()] == ["2026-12-19"]
