import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sbp_library import SBPFile, SBPLibrary  # noqa: E402
from song_extraction_library import (  # noqa: E402
    OUTPUT_SUFFIX,
    TRAILING_TOMBSTONE_SLOTS,
    SongExtractor,
)


def _backup(tmp_path: Path, song_count: int) -> Path:
    lib = SBPLibrary()
    songs = [lib.create_song(f"Song {n}", id=100 + n, sync_id=f"library-sync-{n}") for n in range(song_count)]
    path = tmp_path / "backup.sbp"
    lib.save_sbp_file(SBPFile(songs=songs), path)
    return path


def _validated(song_ids):
    return [{"title": f"Song {i - 100}", "validated": True, "song_id": i} for i in song_ids]


def _live(set_obj):
    return [item for item in set_obj.items if not item.deleted]


def test_output_is_a_song_book_pro_backup():
    assert OUTPUT_SUFFIX == ".sbpbackup"


def test_multi_set_items_have_file_wide_unique_ids(tmp_path):
    extractor = SongExtractor("user", _backup(tmp_path, 12))
    validated = {
        "sets": [
            {"name": "Set 1", "songs": _validated(range(100, 105))},
            {"name": "Set 2", "songs": _validated(range(105, 109))},
            {"name": "Set 3", "songs": _validated(range(109, 111))},
        ],
        "extras": _validated([111]),
    }

    out = tmp_path / f"out{OUTPUT_SUFFIX}"
    result = extractor.extract_and_save(validated, out, "Nov 07 Two Lane")
    sbp = SBPLibrary().load_sbp_file(out)

    assert [s.name for s in sbp.sets] == [
        "Nov 07 Two Lane S1",
        "Nov 07 Two Lane S2",
        "Nov 07 Two Lane S3",
        "Nov 07 Two Lane X",
    ]
    assert [s["song_count"] for s in result["sets"]] == [5, 4, 2, 1]
    assert [[i.song_id for i in _live(s)] for s in sbp.sets] == [
        list(range(100, 105)), list(range(105, 109)), [109, 110], [111],
    ]

    items = [item for s in sbp.sets for item in s.items]
    assert len({item.id for item in items}) == len(items)
    for s in sbp.sets:
        assert all(item.set_id == s.id for item in s.items)
        assert [item.order for item in s.items] == list(range(len(s.items)))

    sync_ids = [s.sync_id for s in sbp.sets] + [item.sync_id for item in items]
    assert all(sync_ids)
    assert len(set(sync_ids)) == len(sync_ids)


def test_regenerating_a_gig_keeps_its_sync_ids(tmp_path):
    extractor = SongExtractor("user", _backup(tmp_path, 3))
    validated = {"sets": [{"name": "Set 1", "songs": _validated(range(100, 103))}]}

    first = extractor.create_sbp_file(validated, "Gig")
    second = extractor.create_sbp_file(validated, "Gig")
    other_gig = extractor.create_sbp_file(validated, "Other Gig")
    other_user = SongExtractor("someone else", _backup(tmp_path, 3)).create_sbp_file(validated, "Gig")

    assert first.sets[0].sync_id == second.sets[0].sync_id
    assert [i.sync_id for i in first.sets[0].items] == [i.sync_id for i in second.sets[0].items]
    assert first.sets[0].sync_id != other_gig.sets[0].sync_id
    assert first.sets[0].sync_id != other_user.sets[0].sync_id


def test_shorter_regenerated_set_hides_leftover_slots(tmp_path):
    extractor = SongExtractor("user", _backup(tmp_path, 5))
    long_set = extractor.create_sbp_file({"sets": [{"name": "Set 1", "songs": _validated(range(100, 105))}]}, "Gig")
    short_set = extractor.create_sbp_file({"sets": [{"name": "Set 1", "songs": _validated([104, 100])}]}, "Gig")

    assert len(long_set.sets[0].items) == 5 + TRAILING_TOMBSTONE_SLOTS
    live_long = {i.sync_id for i in _live(long_set.sets[0])}
    by_sync = {i.sync_id: i for i in short_set.sets[0].items}
    assert live_long <= by_sync.keys()
    assert [i.song_id for i in _live(short_set.sets[0])] == [104, 100]
    for item in long_set.sets[0].items[2:5]:
        assert by_sync[item.sync_id].deleted
    assert all(i.song_id in (104, 100) for i in short_set.sets[0].items)


def test_songs_carry_no_sync_id_and_backup_is_untouched(tmp_path):
    extractor = SongExtractor("user", _backup(tmp_path, 2))
    sbp = extractor.create_sbp_file({"sets": [{"name": "Set 1", "songs": _validated([100, 101])}]}, "Gig")

    assert [s.sync_id for s in sbp.songs] == ["", ""]
    assert [s.sync_id for s in extractor.backup_sbp.songs] == ["library-sync-0", "library-sync-1"]
