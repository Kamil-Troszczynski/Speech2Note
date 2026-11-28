"""Markdown rendering (rendering.py), filename sanitising and safe file writing (output.py)."""

from __future__ import annotations

import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import pytest

from speech2note import output as output_module
from speech2note.exceptions import OutputError
from speech2note.output import (
    LiveMarkdownWriter,
    OutputPathAllocator,
    ensure_output_dir,
    sanitize_filename,
    write_markdown_atomic,
)
from speech2note.rendering import (
    NO_SPEECH_TEXT,
    TranscriptMetadata,
    escape_markdown,
    format_segment,
    format_timestamp,
    render_markdown,
)
from speech2note.transcript import Segment, TranscriptionResult

META = TranscriptMetadata("a.wav", datetime(2026, 1, 2, 3, 4), "tiny", "pl", 12.0, "cpu", "int8")



@pytest.mark.parametrize("char", list("*_#|[]<>`\\"))
def test_markdown_special_characters_are_escaped(char):
    assert escape_markdown(f"a{char}b") == f"a\\{char}b"


@pytest.mark.parametrize(
    "text, expected",
    [("- item", "\\- item"), ("+ item", "\\+ item"), ("1. item", "1\\. item"), ("12. item", "12\\. item")],
)
def test_leading_list_markers_are_escaped(text, expected):
    assert escape_markdown(text) == expected


def test_list_markers_are_escaped_on_every_line():
    assert escape_markdown("ok\n- a\n+ b\n2. c") == "ok\n\\- a\n\\+ b\n2\\. c"


def test_segment_text_cannot_inject_formatting():
    line = format_segment(Segment(0.0, 1.0, "# Tytuł *pogrubienie* [link](http://x) `kod`"))

    assert line == "**[00:00:00]** \\# Tytuł \\*pogrubienie\\* \\[link\\](http://x) \\`kod\\`"



@pytest.mark.parametrize(
    "seconds, expected",
    [
        (0, "00:00:00"),
        (59.9, "00:00:59"),
        (60, "00:01:00"),
        (3599.99, "00:59:59"),
        (3600, "01:00:00"),
        (86399.9, "23:59:59"),
        (90000, "25:00:00"),  # hours are not capped at 24
        (-1, "00:00:00"),
        (-0.001, "00:00:00"),
    ],
)
def test_format_timestamp_edges(seconds, expected):
    assert format_timestamp(seconds) == expected



def test_no_segments_renders_no_speech_notice():
    text = render_markdown(TranscriptionResult(), META)

    assert NO_SPEECH_TEXT in text
    assert "No speech detected" in text
    assert "**[" not in text


def test_header_shows_auto_when_language_unknown():
    meta = TranscriptMetadata("", datetime(2026, 1, 1, 0, 0), "small", language=None)

    text = render_markdown(TranscriptionResult(), meta)

    assert "- **Language:** auto" in text
    assert text.startswith("# Transcript\n")


def test_polish_text_is_written_as_utf8_with_lf_newlines(tmp_path):
    result = TranscriptionResult(segments=[Segment(0.0, 1.0, "Zażółć gęślą jaźń\nDruga linia")])
    content = render_markdown(result, META)
    path = tmp_path / "out.md"

    write_markdown_atomic(path, content)

    raw = path.read_bytes()
    assert b"\r" not in raw
    assert raw.decode("utf-8") == content
    assert "Zażółć gęślą jaźń" in raw.decode("utf-8")




@pytest.mark.parametrize(
    "raw, expected",
    [
        ('a<b>c:d"e/f\\g|h?i*j', "abcdefghij"),
        ("name. ", "name"),
        ("name...", "name"),
        ("  spaced  ", "spaced"),
        ("ctrl\x00\x1fchars", "ctrlchars"),
        ("zażółć nagranie ąę", "zażółć nagranie ąę"),
    ],
)
def test_forbidden_characters_and_trailing_dots_are_removed(raw, expected):
    assert sanitize_filename(raw) == expected


@pytest.mark.parametrize("raw", ["CON", "nul", "Com1", "LPT9", "prn", "aux", "COM1.x", "con.txt"])
def test_reserved_windows_names_are_prefixed(raw):
    assert sanitize_filename(raw) == "_" + raw


@pytest.mark.parametrize("raw", ["", "???", "...", "   ", '<>:"|', "\x00"])
def test_empty_or_forbidden_only_names_fall_back(raw):
    assert sanitize_filename(raw) == "recording"


def test_very_long_ascii_name_is_truncated_to_200_chars():
    assert len(sanitize_filename("a" * 500)) == 200


def test_truncated_multibyte_name_fits_filesystem_name_limit():
    # ext4 and most POSIX filesystems limit names to 255 *bytes*; "ż" is 2 bytes in UTF-8.
    name = sanitize_filename("ż" * 300) + ".md"

    assert len(name.encode("utf-8")) <= 255




def test_same_stem_from_different_directories_gets_suffix(tmp_path):
    allocator = OutputPathAllocator(tmp_path)

    first = allocator.reserve(Path("a/x.mp3"))
    second = allocator.reserve(Path("b/x.wav"))

    assert (first.name, second.name) == ("x.md", "x_1.md")


def test_existing_output_on_disk_is_not_overwritten_by_default(tmp_path):
    (tmp_path / "x.md").write_text("stara notatka", encoding="utf-8")

    reserved = OutputPathAllocator(tmp_path).reserve(Path("x.wav"))

    assert reserved.name == "x_1.md"
    assert (tmp_path / "x.md").read_text(encoding="utf-8") == "stara notatka"


def test_overwrite_reuses_existing_output_name(tmp_path):
    (tmp_path / "x.md").write_text("stara notatka", encoding="utf-8")

    reserved = OutputPathAllocator(tmp_path, overwrite=True).reserve(Path("x.wav"))

    assert reserved.name == "x.md"


def test_case_insensitive_collisions_are_suffixed(tmp_path):
    allocator = OutputPathAllocator(tmp_path)

    first = allocator.reserve(Path("X.wav"))
    second = allocator.reserve(Path("x.wav"))

    assert (first.name, second.name) == ("X.md", "x_1.md")


def test_concurrent_reserve_yields_unique_paths(tmp_path):
    allocator = OutputPathAllocator(tmp_path)
    sources = [Path(f"dir{i}/same.wav") for i in range(200)]

    with ThreadPoolExecutor(max_workers=16) as pool:
        paths = list(pool.map(allocator.reserve, sources))

    assert len({str(p).lower() for p in paths}) == 200



def test_ensure_output_dir_creates_nested_missing_directories(tmp_path):
    target = tmp_path / "a" / "b" / "c"

    ensure_output_dir(target)

    assert target.is_dir()


@pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="permission bits are not enforced on Windows or for root",
)
def test_non_writable_directory_raises_output_error(tmp_path):
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o500)
    try:
        with pytest.raises(OutputError):
            ensure_output_dir(locked)
        with pytest.raises(OutputError):
            write_markdown_atomic(locked / "x.md", "x")
        with pytest.raises(OutputError):
            ensure_output_dir(locked / "sub")
    finally:
        locked.chmod(0o700)


def test_atomic_write_replaces_content_and_leaves_no_temp_files(tmp_path):
    target = tmp_path / "note.md"

    write_markdown_atomic(target, "pierwsza")
    write_markdown_atomic(target, "druga")

    assert target.read_text(encoding="utf-8") == "druga"
    assert list(tmp_path.glob("*.tmp")) == []


def test_failed_replace_raises_output_error_and_keeps_original(tmp_path, monkeypatch):
    target = tmp_path / "note.md"
    target.write_text("oryginał", encoding="utf-8")

    def boom(src, dst):
        raise OSError("simulated disk failure")

    monkeypatch.setattr(output_module.os, "replace", boom)

    with pytest.raises(OutputError):
        write_markdown_atomic(target, "nowa treść")

    assert target.read_text(encoding="utf-8") == "oryginał"
    assert list(tmp_path.glob("*.tmp")) == []


def test_live_writer_writes_header_once_and_appends_incrementally(tmp_path):
    path = tmp_path / "live.md"
    meta = TranscriptMetadata("", datetime(2026, 1, 2, 3, 4), "tiny", "pl")

    with LiveMarkdownWriter(path, meta) as writer:
        header_only = path.read_text(encoding="utf-8")
        assert header_only.count("# Live transcript") == 1

        writer.append([Segment(1.0, 2.0, "Pierwszy")])
        after_one = path.read_text(encoding="utf-8")
        assert "**[00:00:01]** Pierwszy" in after_one

        writer.append([Segment(61.0, 62.0, "Drugi")])
        after_two = path.read_text(encoding="utf-8")
        assert "**[00:01:01]** Drugi" in after_two
        assert after_two.startswith(after_one)

    final = path.read_text(encoding="utf-8")
    assert final.count("## Transcript") == 1
    assert final.count("# Live transcript") == 1


def test_live_writer_rejects_append_after_close(tmp_path):
    meta = TranscriptMetadata("", datetime(2026, 1, 2, 3, 4), "tiny")
    with LiveMarkdownWriter(tmp_path / "live.md", meta) as writer:
        pass

    with pytest.raises(OutputError):
        writer.append([Segment(0.0, 1.0, "po zamknięciu")])


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
def test_written_note_respects_umask_instead_of_owner_only_mode(tmp_path):
    previous = os.umask(0o022)
    try:
        write_markdown_atomic(tmp_path / "note.md", "text")
    finally:
        os.umask(previous)

    assert (tmp_path / "note.md").stat().st_mode & 0o777 == 0o644
