from conftest import FakeAnalyzer, FakeDropbox, song
from show_analyzer.detect import group_shows
from show_analyzer.gemini_client import SetResult
from show_analyzer.pipeline import analyze_show, keys_match, normalize_singer
from show_analyzer.store import Store

ROOT = "/Band/Board Mixes"


def _run(settings, set_wavs, analyzer, clips=None):
    files = {
        f"{ROOT}/2026-12-19 Hideaway/set1.wav": set_wavs["set1"],
        f"{ROOT}/2026-12-19 Hideaway/set2.wav": set_wavs["set2"],
    }
    source = FakeDropbox(files)
    candidate = group_shows(source.list_files(ROOT), ROOT)[0]
    store = Store(settings.data_dir)
    record = analyze_show(
        candidate, store=store, source=source, analyzer=analyzer, singers=settings.singers,
        clips=clips or {}, work_dir=settings.work_dir,
    )
    return record, store, source


def test_set_list_with_measured_keys_and_singers(settings, set_wavs):
    analyzer = FakeAnalyzer({
        "Set 1": SetResult(
            songs=[
                song("Wagon Wheel", "0:00", "0:32", singer="brian", key="D"),
                song("Black Magic Woman", "0:36", "1:08", singer="Lindsey & Brian", key="Am"),
            ],
            set_summary="Strong opener.",
        ),
        "Set 2": SetResult(songs=[song("Song Three", "0:00", "9:99", singer="Instrumental", key="C")]),
    })
    record, store, _ = _run(settings, set_wavs, analyzer)

    assert record["status"] == "complete"
    assert store.get(record["id"]) == record
    s1, s2 = record["sets"]
    assert s1["summary"] == "Strong opener."
    first, second = s1["songs"]
    # The audio measured G major even though the model guessed D.
    assert (first["key"], first["key_source"], first["gemini_key"], first["keys_agree"]) == ("G", "audio", "D", False)
    assert first["lead_singer"] == "Brian"
    assert (second["key"], second["keys_agree"], second["lead_singer"]) == ("Am", True, "Lindsey & Brian")
    assert [x["position"] for x in s1["songs"] + s2["songs"]] == [1, 2, 3]
    # Unparseable end time is clamped to the recording.
    only = s2["songs"][0]
    assert only["end_sec"] == s2["duration_sec"] and only["lead_singer"] == "Instrumental"
    # A minor and C major share every note; the audio finds the family and the model's mode wins.
    assert (only["audio_key"], only["key"], only["key_source"], only["keys_agree"]) == ("Am", "C", "audio+gemini", True)
    assert analyzer.calls[0]["singers"] == ["Lindsey", "Brian"]
    assert not any((settings.work_dir / record["id"]).glob("*"))


def test_one_failed_set_leaves_a_partial_show(settings, set_wavs):
    analyzer = FakeAnalyzer({"Set 1": SetResult(songs=[song("A", "0:00", "0:32")])}, fail_on="Set 2")
    record, _, _ = _run(settings, set_wavs, analyzer)
    assert record["status"] == "partial"
    assert record["sets"][0]["status"] == "complete"
    assert record["sets"][1]["status"] == "error"
    assert "model unavailable" in record["sets"][1]["error"]


def test_singer_names_and_key_matching():
    singers = ["Lindsey", "Brian"]
    assert normalize_singer("LINDSEY", singers) == "Lindsey"
    assert normalize_singer("Brian and Lindsey", singers) == "Brian & Lindsey"
    assert normalize_singer("", singers) == "Instrumental"
    assert normalize_singer("Guest", singers) == "Guest"
    assert keys_match("Bb", "A#") is True
    assert keys_match("F#m", "Gbm") is True
    assert keys_match("C", "Am") is False
    assert keys_match("?", "C") is None


def test_mp3_sets_are_analyzed(tmp_path, set_wavs):
    """Real board mixes arrive as MP3; the copy made for the model must not overwrite the download."""
    import subprocess

    from conftest import FakeAnalyzer, FakeDropbox, song
    from show_analyzer.detect import group_shows
    from show_analyzer.gemini_client import SetResult
    from show_analyzer.pipeline import analyze_show
    from show_analyzer.store import Store

    mp3 = tmp_path / "in.mp3"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(set_wavs["set1"]), str(mp3)], check=True)
    source = FakeDropbox({"/llb/2026 December 19 - The Shop/dec 19 the shop - set 1.mp3": mp3})
    record = analyze_show(
        group_shows(source.list_files("/llb"), "/llb")[0],
        store=Store(tmp_path / "data"),
        source=source,
        analyzer=FakeAnalyzer({"Set 1": SetResult(songs=[song("One", "0:00", "0:32", key="G")])}),
        singers=[],
        clips={},
        work_dir=tmp_path / "work",
    )
    assert record["sets"][0]["error"] is None
    assert record["status"] == "complete"
    assert record["show_date"] == "2026-12-19"
    assert record["sets"][0]["songs"][0]["key"] == "G"
