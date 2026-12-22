"""Cross-show rollups for the dashboard."""

from __future__ import annotations

from collections import Counter, defaultdict

from .store import ShowRecord


def song_key(title: str, artist: str) -> str:
    return f"{title.strip().lower()}|{artist.strip().lower()}"


def summarize(record: ShowRecord) -> dict:
    songs = [song for s in record["sets"] for song in s["songs"]]
    return {
        "id": record["id"],
        "name": record["name"],
        "show_date": record["show_date"],
        "status": record["status"],
        "error": record.get("error"),
        "set_count": len(record["sets"]),
        "song_count": len(songs),
        "duration_sec": sum(s.get("duration_sec") or 0 for s in record["sets"]),
        "singers": dict(Counter(song["lead_singer"] for song in songs).most_common()),
        "detected_at": record.get("detected_at"),
        "completed_at": record.get("completed_at"),
        "notified_at": record.get("notified_at"),
    }


def cross_show(records: list[ShowRecord]) -> dict:
    finished = [r for r in records if r["status"] in ("complete", "partial")]
    songs: dict[str, dict] = {}
    singer_totals: Counter = Counter()
    key_totals: Counter = Counter()
    for record in sorted(finished, key=lambda r: r["show_date"]):
        for s in record["sets"]:
            for song in s["songs"]:
                singer_totals[song["lead_singer"]] += 1
                if song["key"] != "?":
                    key_totals[song["key"]] += 1
                entry = songs.setdefault(
                    song_key(song["title"], song["artist"]),
                    {"title": song["title"], "artist": song["artist"], "plays": 0, "shows": [],
                     "singers": defaultdict(int), "keys": defaultdict(int)},
                )
                entry["plays"] += 1
                entry["last_played"] = record["show_date"]
                if record["id"] not in entry["shows"]:
                    entry["shows"].append(record["id"])
                entry["singers"][song["lead_singer"]] += 1
                if song["key"] != "?":
                    entry["keys"][song["key"]] += 1

    song_list = []
    for entry in songs.values():
        entry["singers"] = dict(entry["singers"])
        entry["keys"] = dict(entry["keys"])
        entry["key_varies"] = len(entry["keys"]) > 1
        song_list.append(entry)
    song_list.sort(key=lambda e: (-e["plays"], e["title"].lower()))
    return {
        "show_count": len(finished),
        "songs": song_list,
        "singers": dict(singer_totals.most_common()),
        "keys": dict(key_totals.most_common()),
    }
