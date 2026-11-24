"""Edge cases of speaker assignment, boundary snapping, dialogue rendering, the diarizer
batch hook and the diarization model cache.

Complements test_languages_and_speakers.py, test_speaker_snapping.py and
test_integration_speakers.py. No sherpa-onnx, no network: the downloader is injected
and the diarizer is a fake.
"""
from __future__ import annotations

import io
import logging
import os
import socket
import sys
import tarfile
import threading
import time
import urllib.error
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import pytest

from speech2note import cache, diarization_models
from speech2note.batch import BatchTranscriber
from speech2note.config import BatchConfig
from speech2note.diarization import SpeakerTurn, require_speaker_support, SherpaDiarizer
from speech2note.diarization_models import (
    EMBEDDING_URL,
    SEGMENTATION_ARCHIVE_URL,
    ensure_diarization_models,
    speaker_support_status,
)
from speech2note.engine import Segment, TranscriptionResult, Word
from speech2note.exceptions import DependencyMissingError, DiarizationError, ModelDownloadError
from speech2note.markdown_writer import NoteMetadata, render_markdown
from speech2note.speakers import assign_speakers

STEP = 0.3  # seconds per word in the snapping fixtures: three moved words stay under 1 s




def words_segment(texts: List[str], step: float = STEP, start: float = 0.0, language=None) -> Segment:
    words = tuple(Word(f" {t}", start + i * step, start + (i + 1) * step) for i, t in enumerate(texts))
    return Segment(words[0].start, words[-1].end, " ".join(texts), language=language, words=words)


def split_at(boundary: int, step: float = STEP):
    """Two turns whose change falls exactly on the start of word ``boundary``."""
    change = boundary * step
    return [SpeakerTurn(0.0, change, 0), SpeakerTurn(change, 1000.0, 1)]


def pieces(segments: List[Segment]):
    return [(s.speaker, s.text) for s in segments]


def tar_bz2(members: Dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:bz2") as tar:
        for name, payload in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
    return buf.getvalue()


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class BrokenResponse(io.BytesIO):
    def __init__(self, head: bytes) -> None:
        super().__init__(head)
        self._served = False

    def read(self, size=-1):
        if self._served:
            raise ConnectionResetError("connection reset by peer")
        self._served = True
        return super().read(size)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def model_payloads() -> Dict[str, bytes]:
    return {EMBEDDING_URL: b"E" * 4096,
            SEGMENTATION_ARCHIVE_URL: tar_bz2({"seg/model.onnx": b"S" * 4096})}


def serving_opener(payloads: Dict[str, bytes], calls: Optional[List[str]] = None):
    def opener(url, timeout=None):
        if calls is not None:
            calls.append(url)
        return FakeResponse(payloads[url])
    return opener


@pytest.fixture(autouse=True)
def unpinned_models(monkeypatch):
    """The fake model payloads used here cannot match the real pinned checksums."""
    monkeypatch.setattr(diarization_models, "MODEL_SHA256", {})


@pytest.fixture
def cache_root(tmp_path, monkeypatch) -> Path:
    root = tmp_path / "cache"
    monkeypatch.setenv("SPEECH2NOTE_CACHE_DIR", str(root))
    return root


class Diarizer:
    def __init__(self, turns: List[SpeakerTurn]) -> None:
        self.turns = turns
        self.threads: List[str] = []

    def diarize(self, audio, sample_rate=16000):
        self.threads.append(threading.current_thread().name)
        return self.turns




def test_no_turns_returns_the_segments_unlabelled():
    segments = [Segment(0, 1, "hello"), Segment(1, 2, "world")]

    result = assign_speakers(segments, [])

    assert result == segments and all(s.speaker is None for s in result)


def test_turns_without_word_timing_fall_back_to_segment_level_assignment():
    segment = Segment(0, 4, "alpha beta gamma delta")  # no words at all
    turns = [SpeakerTurn(0, 2, 5), SpeakerTurn(2, 4, 2)]  # equal overlap: first listed turn wins

    result = assign_speakers([segment], turns)

    assert [(s.speaker, s.text, s.start, s.end) for s in result] == [(1, "alpha beta gamma delta", 0, 4)]


def test_segment_with_turns_but_untimed_words_is_one_piece_with_segment_times():
    segment = Segment(2.0, 5.0, "one two", words=(Word(" one", None, None), Word(" two", None, None)))

    [piece] = assign_speakers([segment], [SpeakerTurn(0, 10, 3)])

    assert (piece.speaker, piece.text, piece.start, piece.end) == (1, "one two", 2.0, 5.0)


def test_words_before_the_first_turn_and_after_the_last_go_to_the_nearest_turn():
    early = words_segment(["one", "two", "three", "four"], start=0.0)
    late = words_segment(["five", "six", "seven", "eight"], start=30.0)
    turns = [SpeakerTurn(10, 11, 4), SpeakerTurn(20, 21, 9)]

    result = assign_speakers([early, late], turns)

    assert pieces(result) == [(1, "one two three four"), (2, "five six seven eight")]


def test_overlapping_turns_are_assigned_by_maximum_overlap_not_by_list_order():
    segment = words_segment(["w0", "w1"], step=1.0)
    turns = [SpeakerTurn(0.0, 1.5, 7), SpeakerTurn(1.0, 2.0, 3)]

    forward = assign_speakers([segment], turns)
    backward = assign_speakers([segment], list(reversed(turns)))

    assert pieces(forward) == [(1, "w0"), (2, "w1")]
    assert pieces(backward) == pieces(forward)


def test_exact_overlap_tie_is_deterministic_and_follows_turn_order():
    segment = words_segment(["alpha"], step=2.0)
    turns = [SpeakerTurn(0.0, 2.0, 7), SpeakerTurn(0.0, 2.0, 3)]

    first = assign_speakers([segment], turns)
    second = assign_speakers([segment], list(turns))

    assert first == second
    assert first[0].speaker == 1  # the first listed turn (speaker 7) wins the tie


def test_speakers_are_renumbered_by_first_appearance_not_by_diarizer_id():
    segment = words_segment(["one", "two", "three"], step=1.0)
    turns = [SpeakerTurn(0, 1, 5), SpeakerTurn(1, 2, 2), SpeakerTurn(2, 3, 5)]

    result = assign_speakers([segment], turns)

    assert pieces(result) == [(1, "one"), (2, "two"), (1, "three")]


def test_one_speaker_gives_every_paragraph_speaker_one_and_merges_them():
    segments = [Segment(0, 1, "a"), Segment(1, 2, "b"), Segment(2, 3, "c")]

    result = assign_speakers(segments, [SpeakerTurn(0, 10, 9)])

    assert pieces(result) == [(1, "a b c")]


def test_untagged_segment_followed_by_a_tagged_one_of_the_same_speaker_is_not_merged():
    segments = [Segment(0, 1, "plain", language=None), Segment(1, 2, "tagged", language="en")]

    result = assign_speakers(segments, [SpeakerTurn(0, 10, 0)])

    assert [(s.speaker, s.language, s.text) for s in result] == [(1, None, "plain"), (1, "en", "tagged")]


def test_piece_keeps_the_language_of_its_segment_after_a_speaker_change():
    segment = words_segment(["ahoj", "světe", "hello", "there"], step=1.0, language="cs")
    turns = [SpeakerTurn(0, 2, 0), SpeakerTurn(2, 10, 1)]

    result = assign_speakers([segment], turns)

    assert [(s.speaker, s.language) for s in result] == [(1, "cs"), (2, "cs")]


def test_untimed_first_word_takes_the_segment_start_as_paragraph_time():
    segment = Segment(4.0, 6.0, "x y", words=(Word(" x", None, None), Word(" y", 5.0, 6.0)))

    [piece] = assign_speakers([segment], [SpeakerTurn(0, 10, 0)])

    assert piece.start == 4.0


@pytest.mark.parametrize("text", ["   ", ""])
def test_blank_segments_produce_no_dialogue_paragraph(text):
    # The engine drops blank segments, but assign_speakers is a public function and its
    # output is written as dialogue, so it should not emit empty "Speaker N:" paragraphs.
    result = assign_speakers([Segment(0, 1, text)], [SpeakerTurn(0, 2, 0)])

    assert result == []


def test_blank_words_between_turns_do_not_create_empty_paragraphs():
    segment = Segment(0, 3, "alpha beta", words=(
        Word(" alpha", 0.0, 1.0), Word(" ", 1.0, 1.1), Word(" beta", 1.1, 2.0)))
    turns = [SpeakerTurn(0, 1.05, 0), SpeakerTurn(1.05, 10, 1)]

    result = assign_speakers([segment], turns)

    assert all(s.text.strip() for s in result)




def test_sentence_end_exactly_three_words_before_the_change_moves_the_change():
    segment = words_segment(["one", "two", "three.", "four", "five", "six",
                             "seven", "eight", "nine", "ten"])

    result = assign_speakers([segment], split_at(6))

    assert pieces(result) == [(1, "one two three."), (2, "four five six seven eight nine ten")]


def test_sentence_end_four_words_before_the_change_is_ignored():
    segment = words_segment(["one", "two.", "three", "four", "five", "six",
                             "seven", "eight", "nine", "ten"])

    result = assign_speakers([segment], split_at(6))

    assert pieces(result) == [(1, "one two. three four five six"), (2, "seven eight nine ten")]


def test_sentence_end_three_words_after_the_change_moves_the_change_forward():
    segment = words_segment(["one", "two", "three", "four", "five", "six",
                             "seven", "eight.", "nine", "ten"])

    result = assign_speakers([segment], split_at(6))

    assert pieces(result) == [(1, "one two three four five six seven eight."), (2, "nine ten")]


def test_sentence_end_at_the_last_word_cannot_empty_the_following_speaker():
    segment = words_segment(["one", "two", "three", "four", "five", "six",
                             "seven", "eight", "nine", "ten."])

    result = assign_speakers([segment], split_at(6))

    assert pieces(result) == [(1, "one two three four five six"), (2, "seven eight nine ten.")]


@pytest.mark.parametrize("ending", ["?", "!", "…"])
def test_question_exclamation_and_ellipsis_are_sentence_ends(ending):
    texts = ["one", "two", f"three{ending}", "four", "five", "six", "seven", "eight", "nine", "ten"]

    result = assign_speakers([words_segment(texts)], split_at(6))

    assert pieces(result)[0] == (1, f"one two three{ending}")


def test_sentence_end_followed_by_a_closing_quote_counts_as_a_sentence_end():
    texts = ["he", "said", 'hi."', "then", "left", "quickly", "and", "we", "stayed", "here"]

    result = assign_speakers([words_segment(texts)], split_at(6))

    assert pieces(result) == [(1, 'he said hi."'), (2, "then left quickly and we stayed here")]


def test_common_abbreviations_are_not_sentence_ends():
    # "Dr." ends with a dot but is an abbreviation, so the change stays where the diarizer put it.
    texts = ["I", "asked", "Dr.", "Smith", "about", "it", "today", "and", "left", "early"]

    result = assign_speakers([words_segment(texts)], split_at(6))

    assert pieces(result) == [(1, "I asked Dr. Smith about it"), (2, "today and left early")]


def test_speaker_change_on_a_single_final_word_is_kept_when_no_sentence_end_is_near():
    segment = words_segment(["a", "b", "c", "d"])

    result = assign_speakers([segment], split_at(3))

    assert pieces(result) == [(1, "a b c"), (2, "d")]


def test_boundary_at_the_first_word_of_the_second_speaker_keeps_a_sentence_end_in_place():
    segment = words_segment(["Yes.", "we", "go", "now"])

    result = assign_speakers([segment], split_at(1))

    assert pieces(result) == [(1, "Yes."), (2, "we go now")]


@pytest.mark.parametrize("boundary", range(1, 9))
def test_snapping_never_loses_duplicates_or_empties_a_word(boundary):
    texts = ["w0", "w1.", "w2", "w3?", "w4", "w5!", "w6", "w7.", "w8", "w9"]

    result = assign_speakers([words_segment(texts)], split_at(boundary))

    assert all(text for _, text in pieces(result))
    assert " ".join(text for _, text in pieces(result)).split() == texts


def test_blip_of_two_words_under_0_6_seconds_is_absorbed():
    segment = Segment(0, 2, "one two x y three", words=(
        Word(" one", 0.0, 0.5), Word(" two", 0.5, 1.0), Word(" x", 1.0, 1.3),
        Word(" y", 1.3, 1.59), Word(" three", 1.59, 2.0)))
    turns = [SpeakerTurn(0, 1.0, 0), SpeakerTurn(1.0, 1.59, 1), SpeakerTurn(1.59, 100, 0)]

    assert pieces(assign_speakers([segment], turns)) == [(1, "one two x y three")]


def test_blip_of_two_words_just_over_0_6_seconds_is_kept_as_its_own_turn():
    # The blip duration is measured from its word times (1.0 -> 1.61 = 0.61 s), not from the turns.
    segment = Segment(0, 2, "one two x y three", words=(
        Word(" one", 0.0, 0.5), Word(" two", 0.5, 1.0), Word(" x", 1.0, 1.3),
        Word(" y", 1.3, 1.61), Word(" three", 1.61, 2.0)))
    turns = [SpeakerTurn(0, 1.0, 0), SpeakerTurn(1.0, 1.61, 1), SpeakerTurn(1.61, 100, 0)]

    assert pieces(assign_speakers([segment], turns)) == [(1, "one two"), (2, "x y"), (1, "three")]




def test_speaker_paragraph_escapes_markdown_special_characters():
    segment = Segment(3, 4, "*bold* _it_ #1 [link] `code`", speaker=1)
    result = TranscriptionResult([segment], "en", 5.0, "cpu", "int8")

    note = render_markdown(result, NoteMetadata.from_result("a.wav", result, "tiny",
                                                             datetime(2026, 1, 1)))

    assert "**[00:00:03] Speaker 1:** \\*bold\\* \\_it\\_ \\#1 \\[link\\] \\`code\\`" in note


def test_speaker_paragraph_escapes_a_leading_list_marker_text():
    segment = Segment(0, 1, "- not a list", speaker=2)
    result = TranscriptionResult([segment], "en", 1.0, "cpu", "int8")

    note = render_markdown(result, NoteMetadata.from_result("a.wav", result, "tiny",
                                                             datetime(2026, 1, 1)))

    # The text is escaped before the bold label is prepended, so a leading "-" is escaped too.
    assert "**[00:00:00] Speaker 2:** \\- not a list" in note




def test_no_diarizer_turns_leaves_note_unlabelled_and_logs_a_warning(tmp_path, audio_factory, fake_factory,
                                                                    caplog):
    audio = audio_factory.audio("quiet.wav")
    factory = fake_factory(segments=[Segment(0.0, 1.0, "Hello there.")])
    config = BatchConfig([audio], tmp_path / "out", speakers=True)

    with caplog.at_level(logging.WARNING, logger="speech2note.batch"):
        report = BatchTranscriber(factory, config, 1, "fake", probe_file=lambda p: None,
                                  diarizer_factory=lambda: Diarizer([])).run([audio])

    note = (tmp_path / "out" / "quiet.md").read_text(encoding="utf-8")
    assert report.successes and "Speaker" not in note and "**[00:00:00]** Hello there." in note
    assert any("No speech turns" in r.getMessage() for r in caplog.records)


def test_turns_without_word_timing_label_whole_segments(tmp_path, audio_factory, fake_factory):
    audio = audio_factory.audio("two.wav")
    factory = fake_factory(segments=[Segment(0.0, 2.0, "Hi there")])  # no words returned
    config = BatchConfig([audio], tmp_path / "out", speakers=True)
    diarizer = Diarizer([SpeakerTurn(0.0, 1.0, 7), SpeakerTurn(1.0, 2.0, 3)])

    BatchTranscriber(factory, config, 1, "fake", probe_file=lambda p: None,
                     diarizer_factory=lambda: diarizer).run([audio])

    note = (tmp_path / "out" / "two.md").read_text(encoding="utf-8")
    assert "**[00:00:00] Speaker 1:** Hi there" in note and "Speaker 2" not in note


def test_diarization_error_fails_only_that_file_with_its_message(tmp_path, audio_factory, fake_factory):
    good = audio_factory.audio("good.wav")
    bad = audio_factory.audio("bad.wav")
    calls: List[str] = []

    class Failing:
        def diarize(self, audio, sample_rate=16000):
            calls.append("x")
            if len(calls) == 2:
                raise DiarizationError("speaker model rejected this recording")
            return [SpeakerTurn(0, 10, 0)]

    config = BatchConfig([good, bad], tmp_path / "out", speakers=True)
    report = BatchTranscriber(fake_factory(), config, 1, "fake", probe_file=lambda p: None,
                              diarizer_factory=Failing).run([good, bad])

    assert [r.path.name for r in report.successes] == ["good.wav"]
    [failure] = report.failures
    assert failure.path.name == "bad.wav" and failure.error == "speaker model rejected this recording"


def test_unexpected_diarizer_exception_is_reported_with_its_type(tmp_path, audio_factory, fake_factory):
    audio = audio_factory.audio("x.wav")

    class Crashing:
        def diarize(self, audio, sample_rate=16000):
            raise RuntimeError("onnx runtime exploded")

    config = BatchConfig([audio], tmp_path / "out", speakers=True)
    [result] = BatchTranscriber(fake_factory(), config, 1, "fake", probe_file=lambda p: None,
                                diarizer_factory=Crashing).run([audio]).results

    assert result.error == "RuntimeError: onnx runtime exploded"


def test_model_download_error_in_factory_fails_one_file_and_the_next_retries(tmp_path, audio_factory,
                                                                           fake_factory):
    first = audio_factory.audio("first.wav")
    second = audio_factory.audio("second.wav")
    attempts: List[int] = []

    def factory():
        attempts.append(1)
        if len(attempts) == 1:
            raise ModelDownloadError("no network for the speaker model")
        return Diarizer([SpeakerTurn(0, 10, 0)])

    config = BatchConfig([first, second], tmp_path / "out", speakers=True)
    report = BatchTranscriber(fake_factory(), config, 1, "fake", probe_file=lambda p: None,
                              diarizer_factory=factory).run([first, second])

    assert [r.path.name for r in report.failures] == ["first.wav"]
    assert report.failures[0].error == "no network for the speaker model"
    assert [r.path.name for r in report.successes] == ["second.wav"]


def test_each_worker_thread_creates_and_uses_its_own_diarizer(tmp_path, audio_factory, fake_factory):
    files = [audio_factory.audio(f"d{i}.wav") for i in range(6)]
    created: List[Diarizer] = []
    lock = threading.Lock()

    def factory():
        diarizer = Diarizer([SpeakerTurn(0, 10, 0)])
        with lock:
            created.append(diarizer)
        time.sleep(0.02)
        return diarizer

    config = BatchConfig(files, tmp_path / "out", speakers=True)
    report = BatchTranscriber(fake_factory(delay=0.05), config, 3, "fake", probe_file=lambda p: None,
                              diarizer_factory=factory).run(files)

    assert len(report.successes) == 6
    assert 1 <= len(created) <= 3
    assert all(len(set(d.threads)) == 1 for d in created)
    assert sum(len(d.threads) for d in created) == 6


def test_speaker_identification_requires_a_diarizer_factory_in_the_runner(tmp_path, fake_factory):
    from speech2note.exceptions import ConfigError

    with pytest.raises(ConfigError):
        BatchTranscriber(fake_factory(), BatchConfig([], tmp_path, speakers=True), 1, "fake")




def test_missing_sherpa_onnx_raises_dependency_error_with_install_hint(monkeypatch):
    monkeypatch.setitem(sys.modules, "sherpa_onnx", None)  # makes `import sherpa_onnx` raise ImportError

    with pytest.raises(DependencyMissingError, match=r"speech2note\[speakers\]"):
        require_speaker_support()
    with pytest.raises(DependencyMissingError, match=r"speech2note\[speakers\]"):
        SherpaDiarizer()


def test_status_line_reports_missing_sherpa_as_not_installed(monkeypatch):
    monkeypatch.setitem(sys.modules, "sherpa_onnx", None)

    assert speaker_support_status().startswith("not installed")




def test_download_failure_from_urlopen_is_a_model_download_error(cache_root):
    def refused(url, timeout=None):
        raise urllib.error.URLError("network unreachable")

    with pytest.raises(ModelDownloadError, match="internet"):
        ensure_diarization_models(opener=refused)


def test_timeout_during_download_is_a_model_download_error(cache_root):
    def slow(url, timeout=None):
        raise socket.timeout("timed out")

    with pytest.raises(ModelDownloadError):
        ensure_diarization_models(opener=slow)


def test_connection_dropped_mid_download_leaves_no_partial_file(cache_root):
    def dropping(url, timeout=None):
        return BrokenResponse(b"partial bytes")

    with pytest.raises(ModelDownloadError):
        ensure_diarization_models(opener=dropping)

    models = cache_root / "diarization"
    assert not (models / diarization_models.EMBEDDING_FILE).exists()
    assert not any(models.glob("*.part"))


def test_truncated_segmentation_archive_is_an_error_and_the_next_attempt_retries(cache_root):
    good = model_payloads()
    truncated = dict(good)
    truncated[SEGMENTATION_ARCHIVE_URL] = good[SEGMENTATION_ARCHIVE_URL][:40]

    with pytest.raises(ModelDownloadError):
        ensure_diarization_models(opener=serving_opener(truncated))

    models = cache_root / "diarization"
    assert not (models / diarization_models.SEGMENTATION_MODEL).exists()
    calls: List[str] = []
    paths = ensure_diarization_models(opener=serving_opener(good, calls))
    assert paths.segmentation.read_bytes() == b"S" * 4096
    assert SEGMENTATION_ARCHIVE_URL in calls


def test_cached_models_mean_no_network_call_at_all(cache_root):
    models = cache_root / "diarization"
    models.mkdir(parents=True)
    (models / diarization_models.SEGMENTATION_MODEL).write_bytes(b"seg")
    (models / diarization_models.EMBEDDING_FILE).write_bytes(b"emb")

    def never(url, timeout=None):
        raise AssertionError(f"unexpected download of {url}")

    paths = ensure_diarization_models(opener=never)

    assert paths.embedding.read_bytes() == b"emb"
    assert diarization_models.diarization_models_cached()


def test_zero_byte_cached_file_counts_as_missing_and_is_downloaded_again(cache_root):
    models = cache_root / "diarization"
    models.mkdir(parents=True)
    (models / diarization_models.SEGMENTATION_MODEL).write_bytes(b"")  # left by an interrupted run
    (models / diarization_models.EMBEDDING_FILE).write_bytes(b"emb")
    calls: List[str] = []

    ensure_diarization_models(opener=serving_opener(model_payloads(), calls))

    assert calls == [SEGMENTATION_ARCHIVE_URL]


def test_archive_members_cannot_write_outside_the_chosen_destination(cache_root, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    archive = tar_bz2({"../../../../" + outside.name + "/model.onnx": b"evil",
                       "pkg/model.onnx": b"good"})
    archive_path = tmp_path / "a.tar.bz2"
    archive_path.write_bytes(archive)
    target = cache_root / "diarization" / "x.onnx"
    target.parent.mkdir(parents=True)

    cache.extract_member_atomic(archive_path, "model.onnx", target)

    assert list(outside.iterdir()) == []
    assert target.read_bytes() == b"evil"  # first matching regular member; written only to target


def test_symlink_named_like_the_model_is_not_followed(cache_root, tmp_path):
    archive_path = tmp_path / "link.tar.bz2"
    with tarfile.open(archive_path, "w:bz2") as tar:
        info = tarfile.TarInfo("pkg/model.onnx")
        info.type = tarfile.SYMTYPE
        info.linkname = "/etc/passwd"
        tar.addfile(info)
    target = tmp_path / "out.onnx"

    with pytest.raises(ModelDownloadError, match="does not contain"):
        cache.extract_member_atomic(archive_path, "model.onnx", target)
    assert not target.exists()


def test_concurrent_first_use_downloads_each_model_once(cache_root):
    calls: List[str] = []
    payloads = model_payloads()
    lock = threading.Lock()

    def slow_opener(url, timeout=None):
        time.sleep(0.05)
        with lock:
            calls.append(url)
        return FakeResponse(payloads[url])

    results: List[object] = []
    errors: List[BaseException] = []

    def worker():
        try:
            results.append(ensure_diarization_models(opener=slow_opener))
        except BaseException as exc:  # pragma: no cover - reported by the assertion below
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert errors == []
    assert sorted(calls) == sorted([EMBEDDING_URL, SEGMENTATION_ARCHIVE_URL])
    assert len(results) == 6 and len({r.segmentation for r in results}) == 1


def test_default_cache_dir_honours_the_override_variable(monkeypatch, tmp_path):
    monkeypatch.setenv("SPEECH2NOTE_CACHE_DIR", str(tmp_path / "custom"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))

    assert cache.user_cache_dir() == tmp_path / "custom"


def test_xdg_cache_home_is_used_on_linux_and_empty_value_falls_back_to_home(monkeypatch, tmp_path):
    monkeypatch.delenv("SPEECH2NOTE_CACHE_DIR", raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    assert cache.user_cache_dir() == tmp_path / "xdg" / "speech2note"

    monkeypatch.setenv("XDG_CACHE_HOME", "")
    assert cache.user_cache_dir() == tmp_path / "home" / ".cache" / "speech2note"


def test_windows_cache_uses_localappdata_or_the_home_fallback(monkeypatch, tmp_path):
    monkeypatch.delenv("SPEECH2NOTE_CACHE_DIR", raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    assert cache.user_cache_dir() == tmp_path / "local" / "speech2note"

    monkeypatch.delenv("LOCALAPPDATA")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert cache.user_cache_dir() == tmp_path / "home" / "AppData" / "Local" / "speech2note"


def test_macos_cache_is_library_caches_and_ignores_xdg(monkeypatch, tmp_path):
    monkeypatch.delenv("SPEECH2NOTE_CACHE_DIR", raising=False)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    assert cache.user_cache_dir() == tmp_path / "home" / "Library" / "Caches" / "speech2note"


def test_cache_directory_that_is_a_file_gives_a_model_download_error(tmp_path, monkeypatch):
    blocker = tmp_path / "not_a_dir"
    blocker.write_text("occupied")
    monkeypatch.setenv("SPEECH2NOTE_CACHE_DIR", str(blocker))

    with pytest.raises(ModelDownloadError):
        ensure_diarization_models(opener=serving_opener(model_payloads()))


@pytest.mark.skipif(os.geteuid() == 0 if hasattr(os, "geteuid") else False,
                    reason="root ignores directory permissions")
def test_read_only_cache_directory_gives_a_model_download_error(cache_root):
    cache_root.mkdir(parents=True)
    cache_root.chmod(0o500)
    try:
        with pytest.raises(ModelDownloadError):
            ensure_diarization_models(opener=serving_opener(model_payloads()))
    finally:
        cache_root.chmod(0o700)


@pytest.mark.skipif(os.geteuid() == 0 if hasattr(os, "geteuid") else False,
                    reason="root ignores directory permissions")
def test_read_only_cache_with_embedding_cached_fails_clearly_when_segmentation_is_needed(cache_root):
    models = cache_root / "diarization"
    models.mkdir(parents=True)
    (models / diarization_models.EMBEDDING_FILE).write_bytes(b"emb")
    models.chmod(0o500)
    try:
        with pytest.raises(ModelDownloadError):
            ensure_diarization_models(opener=serving_opener(model_payloads()))
    finally:
        models.chmod(0o700)
