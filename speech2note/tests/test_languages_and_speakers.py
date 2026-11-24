"""Per-file languages, mixed-language tagging, speaker assignment and dialogue output."""

from __future__ import annotations

import io
import tarfile
from datetime import datetime
from pathlib import Path
from typing import List

import numpy as np
import pytest

from speech2note.audio import InputSpec, discover_files, parse_input_spec
from speech2note.batch import BatchTranscriber
from speech2note.cache import download_atomic, extract_member_atomic
from speech2note.cli import main
from speech2note.config import BatchConfig
from speech2note.diarization import SpeakerTurn
from speech2note.engine import Segment, TranscriptionResult, Word
from speech2note.exceptions import ConfigError, ModelDownloadError
from speech2note.markdown_writer import NoteMetadata, render_markdown
from speech2note.speakers import assign_speakers



def test_language_suffix_is_parsed_when_the_path_exists(tmp_path):
    file = tmp_path / "lecture.mp3"
    file.write_bytes(b"x")

    assert parse_input_spec(f"{file}:pl") == InputSpec(file, "pl")


@pytest.mark.parametrize("text", ["missing.mp3:pl", "C:\\dir\\file.mp3", "name:with:colons.wav"])
def test_nonexistent_paths_and_colons_are_left_alone(text):
    assert parse_input_spec(text) == InputSpec(Path(text))


def test_existing_file_with_a_colon_in_its_name_is_not_split(tmp_path):
    file = tmp_path / "a:pl"
    file.write_bytes(b"x")

    assert parse_input_spec(str(file)) == InputSpec(file)


def test_unknown_language_on_existing_path_is_a_config_error(tmp_path):
    file = tmp_path / "talk.mp3"
    file.write_bytes(b"x")

    with pytest.raises(ConfigError):
        parse_input_spec(f"{file}:xx")


def test_directory_language_applies_to_all_files_inside(tmp_path):
    (tmp_path / "a.mp3").write_bytes(b"x")
    (tmp_path / "b.wav").write_bytes(b"x")

    found = discover_files([InputSpec(tmp_path, "de")])

    assert set(found.values()) == {"de"} and len(found) == 2




def _files(tmp_path: Path, names: List[str]) -> List[Path]:
    paths = [tmp_path / name for name in names]
    for path in paths:
        path.write_bytes(b"x")
    return paths


def test_each_file_reaches_the_transcriber_with_its_own_language(tmp_path, fake_factory):
    files = _files(tmp_path, ["a.wav", "b.wav"])
    config = BatchConfig(files, tmp_path / "out", file_languages={files[0]: "pl"}, multilingual=True)
    factory = fake_factory()

    BatchTranscriber(factory, config, 1, "fake", probe_file=lambda p: None).run(files)

    [transcriber] = factory.instances
    languages = {call.name: opt.language for call, opt in zip(transcriber.calls, transcriber.options)}
    assert languages == {"a.wav": "pl", "b.wav": None}
    assert all(opt.multilingual and not opt.word_timestamps for opt in transcriber.options)


class FakeDiarizer:
    def __init__(self, turns: List[SpeakerTurn]) -> None:
        self.turns = turns
        self.audio_shapes: List[tuple] = []

    def diarize(self, audio, sample_rate=16000):
        self.audio_shapes.append(audio.shape)
        return self.turns


def test_speakers_run_on_shared_audio_with_word_timestamps(tmp_path, fake_factory, audio_factory):
    audio = audio_factory.audio("a.wav")
    segments = [Segment(0.0, 2.0, "Hi there", words=(Word(" Hi", 0.0, 1.0), Word(" there", 1.0, 2.0)))]
    factory = fake_factory(segments=segments)
    diarizer = FakeDiarizer([SpeakerTurn(0.0, 1.0, 7), SpeakerTurn(1.0, 2.0, 3)])
    config = BatchConfig([audio], tmp_path / "out", num_speakers=2)

    report = BatchTranscriber(factory, config, 1, "fake", diarizer_factory=lambda: diarizer).run([audio])

    note = (tmp_path / "out" / "a.md").read_text(encoding="utf-8")
    assert report.successes and "**[00:00:00] Speaker 1:** Hi" in note
    assert "**[00:00:01] Speaker 2:** there" in note
    [transcriber] = factory.instances
    assert isinstance(transcriber.calls[0], np.ndarray) and transcriber.options[0].word_timestamps
    assert diarizer.audio_shapes == [transcriber.calls[0].shape]


def test_speakers_without_a_diarizer_factory_is_a_config_error(tmp_path, fake_factory):
    with pytest.raises(ConfigError):
        BatchTranscriber(fake_factory(), BatchConfig([], tmp_path, speakers=True), 1, "fake")


def test_num_speakers_must_be_positive():
    with pytest.raises(ConfigError):
        BatchConfig(num_speakers=0)



def _words(*items):
    return tuple(Word(f" {text}", start, end) for text, start, end in items)


def test_segment_is_split_where_the_speaker_changes_and_numbers_follow_appearance():
    segment = Segment(0, 4, "a b c d", words=_words(("a", 0, 1), ("b", 1, 2), ("c", 2, 3), ("d", 3, 4)))
    turns = [SpeakerTurn(0, 2, 5), SpeakerTurn(2, 4, 2)]

    result = assign_speakers([segment], turns)

    assert [(s.speaker, s.text, s.start, s.end) for s in result] == [(1, "a b", 0, 2), (2, "c d", 2, 4)]


def test_consecutive_segments_of_the_same_speaker_are_merged():
    segments = [Segment(0, 1, "one"), Segment(1, 2, "two")]

    [merged] = assign_speakers(segments, [SpeakerTurn(0, 2, 0)])

    assert (merged.text, merged.speaker, merged.start, merged.end) == ("one two", 1, 0, 2)


def test_word_without_overlap_goes_to_the_nearest_turn_and_untimed_words_inherit():
    words = (Word(" x", 10.0, 10.5), Word(" y", None, None), Word(" z", 0.1, 0.2))
    turns = [SpeakerTurn(0, 1, 0), SpeakerTurn(5, 6, 1)]

    result = assign_speakers([Segment(0, 10.5, "x y z", words=words)], turns)

    assert [s.text for s in result] == ["x y", "z"]
    assert [s.speaker for s in result] == [1, 2]  # x -> nearest turn (id 1), y inherits, z -> id 0


def test_no_turns_leaves_segments_unlabelled():
    segments = [Segment(0, 1, "hello")]

    assert assign_speakers(segments, []) == segments


def test_different_languages_are_not_merged_across_the_same_speaker():
    segments = [Segment(0, 1, "hello", language="en"), Segment(1, 2, "cześć", language="pl")]

    result = assign_speakers(segments, [SpeakerTurn(0, 2, 0)])

    assert [(s.speaker, s.language) for s in result] == [(1, "en"), (1, "pl")]




def _render(segments, language="pl"):
    result = TranscriptionResult(segments, language, 5.0, "cpu", "int8")
    return render_markdown(result, NoteMetadata.from_result("a.wav", result, "tiny", datetime(2026, 1, 1)))


def test_dialogue_format_with_speaker_labels():
    note = _render([Segment(3, 4, "Hello", speaker=1), Segment(5, 6, "Hi", speaker=2)])

    assert "**[00:00:03] Speaker 1:** Hello\n\n**[00:00:05] Speaker 2:** Hi" in note


def test_language_tag_appears_first_and_only_on_changes():
    segments = [Segment(0, 1, "a", language="pl"), Segment(1, 2, "b", language="pl"),
                Segment(2, 3, "c", language="en")]

    note = _render(segments)

    assert "**[00:00:00]** *(pl)* a" in note and "**[00:00:01]** b" in note
    assert "**[00:00:02]** *(en)* c" in note
    assert "- **Language:** mixed (pl, en)" in note


def test_dialogue_with_language_tags():
    note = _render([Segment(0, 1, "a", language="en", speaker=1)], language="en")

    assert "**[00:00:00] Speaker 1:** *(en)* a" in note and "- **Language:** en" in note




def test_cli_rejects_zero_speakers(tmp_path, capsys):
    file = tmp_path / "a.wav"
    file.write_bytes(b"x")

    assert main(["transcribe", str(file), "--num-speakers", "0"]) == 2


def test_live_mode_refuses_speakers(capsys):
    assert main(["live", "--speakers"]) == 2
    assert "not supported in live mode" in capsys.readouterr().out


def test_cli_rejects_unknown_language_suffix(tmp_path):
    file = tmp_path / "a.wav"
    file.write_bytes(b"x")

    assert main(["transcribe", f"{file}:xx"]) == 2




def test_download_is_atomic_and_failures_become_download_errors(tmp_path):
    class Response(io.BytesIO):
        def __enter__(self):
            return self

    ok = download_atomic("http://x/f", tmp_path / "f.bin", lambda url, timeout: Response(b"data"))
    assert ok.read_bytes() == b"data"

    def failing(url, timeout):
        raise OSError("offline")

    with pytest.raises(ModelDownloadError, match="internet"):
        download_atomic("http://x/g", tmp_path / "g.bin", failing)
    assert not (tmp_path / "g.bin").exists() and not list(tmp_path.glob("*.part"))


def test_extraction_only_writes_the_requested_member_to_the_chosen_path(tmp_path):
    archive = tmp_path / "m.tar.bz2"
    with tarfile.open(archive, "w:bz2") as tar:
        for name, payload in [("../../evil.txt", b"evil"), ("dir/model.onnx", b"model")]:
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
    target = tmp_path / "out" / "model.onnx"
    target.parent.mkdir()

    extract_member_atomic(archive, "model.onnx", target)

    assert target.read_bytes() == b"model" and not (tmp_path.parent / "evil.txt").exists()
    with pytest.raises(ModelDownloadError):
        extract_member_atomic(archive, "missing.onnx", tmp_path / "out" / "x")
