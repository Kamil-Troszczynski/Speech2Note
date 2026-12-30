"""The transcript-notes entry point (skills/transcript-notes/scripts/s2n.py): the shorter reading copy."""
from __future__ import annotations

import importlib.util
import json
from datetime import datetime
from pathlib import Path

import pytest

from speech2note.rendering import TranscriptMetadata, render_markdown
from speech2note.transcript import Segment, TranscriptionResult

SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "transcript-notes" / "scripts" / "s2n.py"


@pytest.fixture(scope="module")
def s2n():
    spec = importlib.util.spec_from_file_location("s2n", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def transcript(*segments: Segment) -> str:
    result = TranscriptionResult(segments=list(segments), language="pl", duration=60.0)
    return render_markdown(result, TranscriptMetadata("a.m4a", datetime(2026, 1, 1), "small", "pl", 60.0))


def body(compact: str) -> list:
    return compact.split("\n\n", 1)[1].splitlines()


def test_short_segments_become_one_paragraph_with_one_timestamp(s2n):
    text = transcript(Segment(3725, 3727, "Zapraszam na"), Segment(3727, 3729, "zajęcia."))

    assert body(s2n.compact_transcript(text)) == ["[62:05] Zapraszam na zajęcia."]


def test_speakers_and_languages_are_never_mixed(s2n):
    text = transcript(Segment(0, 1, "Hi", language="en", speaker="1"), Segment(1, 2, "there", language="en", speaker="1"),
                      Segment(2, 3, "Cześć", language="pl", speaker="1"), Segment(3, 4, "Hej", language="pl", speaker="2"))

    assert body(s2n.compact_transcript(text)) == ["[00:00 S1 en] Hi there", "[00:02 S1 pl] Cześć", "[00:03 S2] Hej"]


def test_markdown_escapes_are_undone(s2n):
    spoken = r"1. plik_a [x] * <b> # | `c` C:\dane"

    assert body(s2n.compact_transcript(transcript(Segment(0, 1, spoken)))) == [f"[00:00] {spoken}"]


@pytest.mark.parametrize("ending", ["", "."])
def test_paragraphs_stay_short_enough_to_read(s2n, ending):
    text = transcript(*(Segment(i, i + 1, f"słowo{i} i jeszcze kilka{ending}") for i in range(500)))

    paragraphs = body(s2n.compact_transcript(text))
    assert len(paragraphs) > 1
    assert max(map(len, paragraphs)) < s2n.PARAGRAPH_MAX_CHARS + 100


def test_read_leaves_the_transcript_alone(s2n, tmp_path, capsys):
    source = tmp_path / "a.md"
    source.write_text(transcript(Segment(0, 1, "jeden"), Segment(1, 2, "dwa")), encoding="utf-8")
    before = source.read_bytes()

    assert s2n.main(["read", str(source)]) == 0
    copy = json.loads(capsys.readouterr().out)["files"][0]["read"]
    assert copy["compact"] and copy["path"] != str(source)
    assert source.read_bytes() == before


def test_other_formats_are_read_as_they_are(s2n, tmp_path, capsys):
    source = tmp_path / "other.md"
    source.write_text("Anna: cześć\n\nJan: hej\n", encoding="utf-8")

    assert s2n.main(["read", str(source)]) == 0
    copy = json.loads(capsys.readouterr().out)["files"][0]["read"]
    assert copy["path"] == str(source) and not copy["compact"]
