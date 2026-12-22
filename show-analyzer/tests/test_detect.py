from datetime import timedelta

from conftest import dbx_file
from show_analyzer.detect import group_shows, parse_show_date, singer_clips, utcnow

ROOT = "/Band/Board Mixes"


def test_one_show_per_folder_with_sets_in_natural_order():
    files = [
        dbx_file(f"{ROOT}/2026-12-19 Hideaway/Set 10.wav"),
        dbx_file(f"{ROOT}/2026-12-19 Hideaway/Set 2.wav"),
        dbx_file(f"{ROOT}/2026-12-19 Hideaway/Set 1.WAV"),
        dbx_file(f"{ROOT}/2026-12-19 Hideaway/notes.txt"),
        dbx_file(f"{ROOT}/12-12-26 Legion/set1.wav"),
    ]
    shows = group_shows(files, ROOT)
    assert [s.name for s in shows] == ["12-12-26 Legion", "2026-12-19 Hideaway"]
    hideaway = shows[1]
    assert hideaway.show_date == "2026-12-19"
    assert [f.name for f in hideaway.sets] == ["Set 1.WAV", "Set 2.wav", "Set 10.wav"]
    assert hideaway.folder == f"{ROOT}/2026-12-19 Hideaway"
    assert shows[0].show_date == "2026-12-12"


def test_ids_are_stable_and_fingerprint_tracks_file_changes():
    a = group_shows([dbx_file(f"{ROOT}/Show/set1.wav", content_hash="1")], ROOT)[0]
    b = group_shows([dbx_file(f"{ROOT}/Show/set1.wav", content_hash="2")], ROOT)[0]
    c = group_shows([dbx_file(f"{ROOT}/show/set1.wav", content_hash="1")], ROOT)[0]
    assert a.id == b.id == c.id
    assert a.fingerprint != b.fingerprint


def test_loose_root_files_group_by_upload_day_and_singer_clips_are_not_sets():
    files = [
        dbx_file(f"{ROOT}/set1.wav", minutes_ago=60),
        dbx_file(f"{ROOT}/set2.wav", minutes_ago=50),
        dbx_file(f"{ROOT}/_singers/Lindsey.mp3"),
        dbx_file(f"{ROOT}/_singers/Brian.wav"),
        dbx_file("/Elsewhere/x.wav"),
    ]
    shows = group_shows(files, ROOT)
    assert len(shows) == 1
    assert shows[0].name.startswith("Uploads ")
    assert len(shows[0].sets) == 2
    assert sorted(singer_clips(files, ROOT)) == ["Brian", "Lindsey"]


def test_settle_window_uses_newest_file():
    show = group_shows(
        [dbx_file(f"{ROOT}/Show/set1.wav", minutes_ago=90), dbx_file(f"{ROOT}/Show/set2.wav", minutes_ago=5)], ROOT
    )[0]
    assert not show.is_settled(utcnow(), 20)
    assert show.is_settled(utcnow() + timedelta(minutes=16), 20)


def test_parse_show_date_formats():
    assert parse_show_date("2026-12-19 Hideaway") == "2026-12-19"
    assert parse_show_date("Hideaway 12.19.2026") == "2026-12-19"
    assert parse_show_date("12_19_26 Hideaway") == "2026-12-19"
    assert parse_show_date("2026 December 19 - The Shop") == "2026-12-19"
    assert parse_show_date("2026 November 7 - Two Lane") == "2026-11-07"
    assert parse_show_date("Legion Sept 5th, 2026") == "2026-09-05"
    assert parse_show_date("jun 19 st raphael - crazy train.wav", 2026) == "2026-06-19"
    assert parse_show_date("dec 19 the shop") is None
    assert parse_show_date("Summar 12 Tavern", 2026) is None
    assert parse_show_date("Hideaway") is None
    assert parse_show_date("2026-13-40") is None
