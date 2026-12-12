import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import json  # noqa: E402
import zipfile  # noqa: E402

from sbp_library import SBPFile, SBPLibrary, SetItem  # noqa: E402
from song_extraction_library import SongExtractor  # noqa: E402


def _backup(tmp_path: Path, song_count: int) -> Path:
    lib = SBPLibrary()
    songs = [lib.create_song(f"Song {n}", id=100 + n) for n in range(song_count)]
    old_set = lib.create_set("SR", id=2)
    old_set.items = [SetItem(id=6437, order=0, capo=0, set_id=2, song_id=100, key_offset=0)]
    path = tmp_path / "backup.sbp"
    lib.save_sbp_file(SBPFile(songs=songs, sets=[old_set]), path)
    return path


def _validated(song_ids):
    return [{"title": f"Song {i - 100}", "validated": True, "song_id": i} for i in song_ids]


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

    out = tmp_path / "out.sbp"
    extractor.extract_and_save(validated, out, "Nov 07 Two Lane")
    sbp = SBPLibrary().load_sbp_file(out)

    assert [s.name for s in sbp.sets] == [
        "Nov 07 Two Lane S1",
        "Nov 07 Two Lane S2",
        "Nov 07 Two Lane S3",
        "Nov 07 Two Lane X",
    ]
    assert [s.id for s in sbp.sets] == [1002, 1003, 1004, 1005]

    items = [item for s in sbp.sets for item in s.items]
    assert [item.id for item in items] == list(range(16437, 16449))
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


def test_datafile_uses_song_book_pro_field_names(tmp_path):
    extractor = SongExtractor("user", _backup(tmp_path, 2))
    out = tmp_path / "out.sbp"
    extractor.extract_and_save({"sets": [{"name": "Set 1", "songs": _validated([100, 101])}]}, out, "Gig")

    with zipfile.ZipFile(out) as z:
        data = json.loads(z.read("dataFile.txt").decode("utf-8").split("\n", 1)[1])
    song = data["songs"][0]
    assert "Duration" in song and "Duration2" in song
    assert "duration" not in song and "duration2" not in song
    item = data["sets"][0]["contents"][0]
    assert "drawingPathsBackup" in item and item["drawingPathsBackup"] is None
