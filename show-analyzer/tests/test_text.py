from show_analyzer.gemini_client import build_prompt
from show_analyzer.notify import render_html, render_text, subject_for
from show_analyzer.timecode import format_timecode, parse_timecode


def test_prompt_names_singers_and_clips():
    prompt = build_prompt(show_name="Hideaway", set_label="Set 1 of 2", duration="45:10",
                          singers=["Lindsey", "Brian"], clip_names=["Lindsey"])
    assert "Lindsey, Brian" in prompt and "reference clip" in prompt and "45:10" in prompt
    assert "{" not in prompt


def test_timecodes():
    assert parse_timecode("3:05") == 185
    assert parse_timecode("1:02:03") == 3723
    assert parse_timecode("12:30.5") == 750.5
    assert parse_timecode("90") == 90
    assert parse_timecode("soon") is None
    assert format_timecode(3723) == "1:02:03"
    assert format_timecode(65) == "1:05"


def test_email_lists_songs_and_escapes():
    record = {
        "name": "Hideaway <live>", "show_date": "2026-12-19", "status": "partial", "error": "Some sets could not be analyzed.",
        "sets": [
            {"label": "Set 1", "file_name": "set1.wav", "duration_sec": 2710, "status": "complete", "error": None,
             "songs": [{"set_position": 1, "title": "Wagon Wheel", "artist": "Old Crow", "key": "G", "lead_singer": "Brian"}]},
            {"label": "Set 2", "file_name": "set2.wav", "duration_sec": None, "status": "error", "error": "timeout", "songs": []},
        ],
    }
    assert subject_for(record) == "Show analysis partly ready: Hideaway <live> (2026-12-19)"
    text = render_text(record, "https://x/show-analyzer?show=a")
    assert "1. Wagon Wheel — Old Crow  [G]  Brian" in text and "Could not analyze: timeout" in text
    assert "Lead vocals: Brian 1" in text
    html = render_html(record, "https://x/show-analyzer?show=a")
    assert "Hideaway &lt;live&gt;" in html and "<live>" not in html


def test_singer_notes_reach_the_prompt_but_stay_out_of_the_names():
    from show_analyzer.config import parse_singers

    names, notes = parse_singers("Lindsey (keyboard, most leads), Brian T (bass; many leads), Brian B, David")
    assert names == ["Lindsey", "Brian T", "Brian B", "David"]
    assert notes == {"Lindsey": "keyboard, most leads", "Brian T": "bass; many leads"}
    prompt = build_prompt(show_name="S", set_label="Set 1", duration="45:10",
                          singers=names, clip_names=[], singer_notes=notes)
    assert "lead singers are: Lindsey, Brian T, Brian B, David." in prompt
    assert "Lindsey: keyboard, most leads; Brian T: bass; many leads" in prompt
    assert parse_singers("") == ([], {})
