"""Edge cases of per-file languages, --languages parsing and mixed-language logic.

Complements test_languages_and_speakers.py and test_multilingual.py. Uses fakes only:
no Whisper model, no network, no microphone.
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import List, Optional, Sequence, Tuple

import numpy as np
import pytest

from speech2note import cli
from speech2note import engine as engine_module
from speech2note.audio import InputSpec, discover_files, parse_input_spec
from speech2note.batch import BatchTranscriber
from speech2note.config import BatchConfig, EngineConfig, parse_language_list
from speech2note.engine import Segment, TranscribeOptions, TranscriptionResult, WhisperTranscriber, Word
from speech2note.exceptions import ConfigError, InputError
from speech2note.hardware import HardwareInfo
from speech2note.markdown_writer import NO_SPEECH_TEXT, NoteMetadata, format_segments, render_markdown
from speech2note.multilingual import (
    MIN_CONFIDENCE,
    MIN_DETECTION_SECONDS,
    SAMPLE_RATE,
    SWITCH_CONFIDENCE,
    Detection,
    Utterance,
    build_utterances,
    group_runs,
    resolve_languages,
    restrict_to_candidates,
    transcribe_mixed,
)

S = SAMPLE_RATE
MAX_SAMPLES = 30 * S
GAP_SAMPLES = int(0.3 * S)
EPS = 1e-9


def sec(value: float) -> int:
    return int(round(value * S))


def D(language: str, confidence: float = 0.95) -> Detection:
    return Detection(language, confidence)


class RecordingWhisper:
    instances: List["RecordingWhisper"] = []

    def __init__(self, config: EngineConfig) -> None:
        self.config = config
        self.calls: List[Tuple[Path, Optional[TranscribeOptions]]] = []
        RecordingWhisper.instances.append(self)

    def transcribe(self, audio, options=None) -> TranscriptionResult:
        self.calls.append((audio, options))
        return TranscriptionResult([Segment(0.0, 1.0, "Dzień dobry.")], "pl", 1.0, "cpu", "int8")


@pytest.fixture
def whisper_stub(monkeypatch):
    RecordingWhisper.instances = []
    monkeypatch.setattr(cli, "WhisperTranscriber", RecordingWhisper)
    monkeypatch.setattr(cli, "detect_hardware",
                        lambda: HardwareInfo(cpu_cores=4, ram_available_mb=16000))
    return RecordingWhisper


def _calls_by_name(stub) -> dict:
    return {path.name: options for instance in stub.instances for path, options in instance.calls}


def test_suffix_language_reaches_the_transcriber_from_the_cli(tmp_path, audio_factory, whisper_stub):
    talk = audio_factory.audio("a.wav")
    other = audio_factory.audio("b.wav")

    code = cli.main(["transcribe", f"{talk}:pl", str(other), "-o", str(tmp_path / "out")])

    assert code == 0
    options = _calls_by_name(whisper_stub)
    assert options["a.wav"].language == "pl"
    assert options["b.wav"].language is None


def test_unknown_suffix_on_existing_file_fails_before_any_work(tmp_path, audio_factory, whisper_stub, capsys):
    talk = audio_factory.audio("a.wav")
    out = tmp_path / "out"

    code = cli.main(["transcribe", f"{talk}:xx", "-o", str(out)])

    assert code == 2
    assert "Invalid language code: 'xx'" in capsys.readouterr().out
    assert not out.exists() and whisper_stub.instances == []


def test_suffix_on_missing_file_is_a_path_error_not_a_language_error(tmp_path):
    with pytest.raises(InputError, match="a.mp3:pl"):
        discover_files([parse_input_spec(str(tmp_path / "a.mp3:pl"))])


def test_suffix_on_missing_file_exits_with_usage_code(tmp_path, capsys):
    code = cli.main(["transcribe", "does_not_exist.mp3:pl", "-o", str(tmp_path / "out")])

    assert code == 2
    assert "Path does not exist: does_not_exist.mp3:pl" in capsys.readouterr().out


@pytest.mark.skipif(sys.platform == "win32", reason="':' is not allowed in Windows file names")
def test_existing_file_literally_named_with_language_suffix_is_a_plain_path(tmp_path, monkeypatch):
    literal = tmp_path / "x:pl"
    literal.write_bytes(b"x")
    monkeypatch.chdir(tmp_path)

    spec = parse_input_spec("x:pl")

    assert spec == InputSpec(Path("x:pl"), None)
    found = discover_files([spec])
    assert [p.name for p in found] == ["x:pl"] and list(found.values()) == [None]


def test_windows_style_paths_are_not_read_as_language_suffixes():
    # Parsing only: these files do not exist, so no suffix may be taken from them.
    assert parse_input_spec("C:\\dir\\f.mp3") == InputSpec(Path("C:\\dir\\f.mp3"), None)
    assert parse_input_spec("C:/dir/f.mp3:en") == InputSpec(Path("C:/dir/f.mp3:en"), None)


def test_windows_path_with_a_suffix_that_does_not_exist_stays_an_unresolved_path():
    spec = parse_input_spec("D:\\talk.mp3:pl")

    assert spec.language is None and spec.path == Path("D:\\talk.mp3:pl")


def test_drive_style_text_with_a_folder_named_like_the_drive_is_not_a_language(tmp_path, monkeypatch):
    # Expected: the path does not exist, so it is reported as a missing path (InputError).
    (tmp_path / "C").mkdir()
    monkeypatch.chdir(tmp_path)

    with pytest.raises(InputError):
        discover_files([parse_input_spec("C:\\dir\\f.mp3")])


def test_multiple_colons_split_only_at_the_last_colon(tmp_path, monkeypatch):
    (tmp_path / "a:b.mp3").write_bytes(b"x")
    monkeypatch.chdir(tmp_path)

    assert parse_input_spec("a:b.mp3:en") == InputSpec(Path("a:b.mp3"), "en")
    assert parse_input_spec("a:b.mp3") == InputSpec(Path("a:b.mp3"), None)


def test_multiple_colons_with_unknown_code_is_a_config_error(tmp_path, monkeypatch):
    (tmp_path / "a:b.mp3").write_bytes(b"x")
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ConfigError):
        parse_input_spec("a:b.mp3:zz")


def test_language_codes_are_case_insensitive_everywhere(tmp_path, monkeypatch):
    (tmp_path / "a.mp3").write_bytes(b"x")
    monkeypatch.chdir(tmp_path)

    assert parse_input_spec("a.mp3:PL").language == "pl"
    assert parse_language_list("EN,pl") == ("en", "pl")
    assert EngineConfig(language="PL").language == "pl"
    assert BatchConfig(file_languages={Path("a.mp3"): "DE"}, languages=("EN", "en")).languages == ("en",)


def test_directory_suffix_applies_to_nested_files(tmp_path):
    root = tmp_path / "interviews"
    (root / "sub").mkdir(parents=True)
    (root / "one.mp3").write_bytes(b"x")
    (root / "sub" / "two.wav").write_bytes(b"x")
    (root / "sub" / "notes.txt").write_bytes(b"x")

    nested = discover_files([InputSpec(root, "de")])

    assert {p.name: lang for p, lang in nested.items()} == {"one.mp3": "de", "two.wav": "de"}


def test_same_file_with_two_different_languages_is_a_conflict_in_either_order(tmp_path):
    file = tmp_path / "a.mp3"
    file.write_bytes(b"x")

    for specs in ([InputSpec(file, "pl"), InputSpec(file, "en")], [InputSpec(file, "en"), InputSpec(file, "pl")]):
        with pytest.raises(ConfigError, match="Conflicting languages for a.mp3"):
            discover_files(specs)
    assert list(discover_files([InputSpec(file, "pl"), InputSpec(file, "pl")]).values()) == ["pl"]


def test_suffixed_spelling_wins_over_a_plain_one_in_either_order(tmp_path):
    file = tmp_path / "a.mp3"
    file.write_bytes(b"x")

    assert list(discover_files([InputSpec(file, None), InputSpec(file, "pl")]).values()) == ["pl"]
    assert list(discover_files([InputSpec(file, "pl"), InputSpec(file, None)]).values()) == ["pl"]


def test_directory_language_conflicting_with_a_file_language_is_an_error(tmp_path):
    (tmp_path / "d").mkdir()
    file = tmp_path / "d" / "a.mp3"
    file.write_bytes(b"x")

    with pytest.raises(ConfigError, match="Conflicting"):
        discover_files([InputSpec(tmp_path / "d", "de"), InputSpec(file, "pl")])


def test_explicit_language_wins_over_mixed_mode_only_for_its_own_file(tmp_path, audio_factory, fake_factory):
    a = audio_factory.audio("a.wav")
    b = audio_factory.audio("b.wav")
    factory = fake_factory()
    config = BatchConfig([a, b], tmp_path / "out", file_languages={a: "pl"}, multilingual=True)

    report = BatchTranscriber(factory, config, 1, "fake", probe_file=lambda p: None).run([a, b])

    assert report.successes
    options = {call.name: opt for t in factory.instances for call, opt in zip(t.calls, t.options)}
    assert (options["a.wav"].language, options["a.wav"].multilingual) == ("pl", True)
    assert (options["b.wav"].language, options["b.wav"].multilingual) == (None, True)


def test_engine_with_fixed_language_never_runs_language_detection(monkeypatch):
    class Model:
        detections = 0
        languages: List[Optional[str]] = []

        def detect_language(self, audio):
            Model.detections += 1
            return "en", 0.99, [("en", 0.99)]

        def transcribe(self, audio, **kwargs):
            Model.languages.append(kwargs["language"])
            raw = SimpleNamespace(start=0.0, end=1.0, text=" hi", words=None)
            return [raw], SimpleNamespace(language="pl", duration=1.0)

    monkeypatch.setattr(engine_module, "silero_speech_spans", lambda audio: [(0, sec(2))])
    transcriber = object.__new__(WhisperTranscriber)
    transcriber._config = EngineConfig(model_size="tiny")
    transcriber._model = Model()
    transcriber.device, transcriber.compute_type = "cpu", "int8"

    fixed = transcriber.transcribe(np.zeros(sec(3), np.float32),
                                   TranscribeOptions(language="pl", multilingual=True))
    detected = transcriber.transcribe(np.zeros(sec(3), np.float32),
                                      TranscribeOptions(language=None, multilingual=True))

    assert Model.languages == ["pl", "en"]
    assert Model.detections == 1  # only the second, language-less call detects
    assert fixed.segments[0].language is None and detected.segments[0].language == "en"


@pytest.mark.parametrize("text, expected", [
    ("en, pl", ("en", "pl")),
    ("en,,pl", ("en", "pl")),
    ("en,en", ("en",)),               # duplicates are removed
    ("", ()),
    ("   ", ()),
    (" , ,", ()),
    ("en,pl,", ("en", "pl")),
])
def test_language_list_separators_spaces_and_empties(text, expected):
    assert parse_language_list(text) == expected


@pytest.mark.parametrize("text", ["en,xx", "en, pl, klingon", "en;pl"])
def test_invalid_language_list_items_are_config_errors(text):
    with pytest.raises(ConfigError):
        parse_language_list(text)


def test_cli_languages_with_spaces_and_empties_are_passed_on(tmp_path, audio_factory, whisper_stub):
    talk = audio_factory.audio("a.wav")

    assert cli.main(["transcribe", str(talk), "--languages", "en, ,pl", "-o", str(tmp_path / "out")]) == 0

    [(_, options)] = [c for i in whisper_stub.instances for c in i.calls]
    assert options.languages == ("en", "pl") and options.multilingual


def test_empty_languages_option_does_not_imply_mixed_mode(tmp_path, audio_factory, whisper_stub):
    talk = audio_factory.audio("a.wav")

    assert cli.main(["transcribe", str(talk), "--languages", "", "-o", str(tmp_path / "out")]) == 0

    [(_, options)] = [c for i in whisper_stub.instances for c in i.calls]
    assert options.languages == () and options.multilingual is False


def test_languages_option_implies_multilingual_without_the_flag(tmp_path, audio_factory, whisper_stub):
    talk = audio_factory.audio("a.wav")

    cli.main(["transcribe", str(talk), "--languages", "en,pl", "-o", str(tmp_path / "out")])

    [(_, options)] = [c for i in whisper_stub.instances for c in i.calls]
    assert options.multilingual is True


def test_cli_invalid_language_list_is_usage_error_and_does_no_work(tmp_path, audio_factory, whisper_stub):
    talk = audio_factory.audio("a.wav")
    out = tmp_path / "out"

    assert cli.main(["transcribe", str(talk), "--languages", "en,,xx", "-o", str(out)]) == 2
    assert not out.exists() and whisper_stub.instances == []


@pytest.mark.parametrize("value", ["0", "-1", "two", "1.5"])
def test_num_speakers_must_be_a_positive_integer(tmp_path, audio_factory, value, monkeypatch):
    talk = audio_factory.audio("a.wav")
    monkeypatch.setattr(cli, "require_speaker_support", lambda: None)

    assert cli.main(["transcribe", str(talk), "--num-speakers", value, "-o", str(tmp_path / "out")]) == 2


def test_num_speakers_implies_speakers_and_reaches_the_diarizer(tmp_path, audio_factory, whisper_stub,
                                                                monkeypatch):
    created: List[Optional[int]] = []

    class FakeSherpa:
        def __init__(self, num_speakers=None, **_):
            created.append(num_speakers)

        def diarize(self, audio, sample_rate=16000):
            return []

    monkeypatch.setattr(cli, "require_speaker_support", lambda: None)
    monkeypatch.setattr(cli, "SherpaDiarizer", FakeSherpa)
    talk = audio_factory.audio("a.wav")

    assert cli.main(["transcribe", str(talk), "--num-speakers", "3", "-o", str(tmp_path / "out")]) == 0

    assert created == [3]


def test_live_speakers_flag_is_refused_without_creating_a_note(tmp_path, capsys):
    out = tmp_path / "live.md"

    assert cli.main(["live", "--speakers", "-o", str(out)]) == 2
    assert "not supported in live mode" in capsys.readouterr().out
    assert not out.exists()


def test_live_has_no_multilingual_flag_and_argparse_rejects_it(tmp_path, capsys):
    code = cli.main(["live", "--multilingual", "-o", str(tmp_path / "live.md")])

    assert code == 2
    assert "unrecognized arguments" in capsys.readouterr().err




def test_no_speech_spans_give_no_utterances_and_no_segments():
    assert build_utterances([]) == []

    calls = []
    segments, dominant = transcribe_mixed(
        np.zeros(sec(5), np.float32), lambda audio: [],
        lambda clip: calls.append("detect") or D("pl"),
        lambda clip, lang: calls.append("transcribe") or [],
        lambda: "fallback",
    )

    assert segments == [] and dominant == "fallback" and calls == []


def test_silent_recording_renders_the_no_speech_note():
    result = TranscriptionResult([], "pl", 5.0, "cpu", "int8")

    note = render_markdown(result, NoteMetadata.from_result("silence.wav", result, "tiny",
                                                             datetime(2026, 1, 1)))

    assert NO_SPEECH_TEXT in note


@pytest.mark.parametrize("length", [1, MAX_SAMPLES, MAX_SAMPLES + 1, 2 * MAX_SAMPLES, 2 * MAX_SAMPLES + 7])
def test_over_long_span_is_covered_by_contiguous_windows_of_at_most_30_seconds(length):
    start = 12345
    windows = build_utterances([(start, start + length)])

    assert windows[0].start == start and windows[-1].end == start + length
    assert all(0 < w.end - w.start <= MAX_SAMPLES for w in windows)
    assert all(a.end == b.start for a, b in zip(windows, windows[1:]))


def test_span_of_exactly_30_seconds_is_not_split():
    assert build_utterances([(0, MAX_SAMPLES)]) == [Utterance(0, MAX_SAMPLES)]


def test_many_tiny_spans_merge_up_to_the_window_limit_and_no_further():
    # 200 spans of 0.2 s with 0.1 s pauses: the first merged utterance stops as soon as
    # adding the next span would exceed 30 s measured from its start.
    spans = [(k * 4800, k * 4800 + 3200) for k in range(200)]

    utterances = build_utterances(spans)

    assert utterances == [Utterance(0, 99 * 4800 + 3200), Utterance(100 * 4800, 199 * 4800 + 3200)]
    assert all(u.end - u.start <= MAX_SAMPLES for u in utterances)


def test_gap_of_exactly_0_3_seconds_is_not_merged_but_just_under_is():
    just_under = build_utterances([(0, sec(1)), (sec(1) + GAP_SAMPLES - 1, sec(2))])
    exactly = build_utterances([(0, sec(1)), (sec(1) + GAP_SAMPLES, sec(2))])

    assert just_under == [Utterance(0, sec(2))]
    assert exactly == [Utterance(0, sec(1)), Utterance(sec(1) + GAP_SAMPLES, sec(2))]


def test_unsorted_or_overlapping_spans_do_not_produce_inverted_utterances():
    utterances = build_utterances([(sec(1), sec(3)), (sec(2), sec(4))])

    assert utterances == [Utterance(sec(1), sec(4))]


def test_group_runs_joins_consecutive_languages_and_keeps_pauses_inside_a_run():
    utterances = [Utterance(0, 10), Utterance(20, 30), Utterance(40, 50)]

    runs = group_runs(utterances, ["pl", "pl", "en"])

    assert runs == [(Utterance(0, 30), "pl"), (Utterance(40, 50), "en")]



def test_all_unsure_utterances_use_the_whole_file_fallback():
    calls = []

    result = resolve_languages([D("pl", 0.3), D("en", 0.49), None],
                               lambda: calls.append(1) or "fb")

    assert result == ["fb", "fb", "fb"] and calls == [1]


@pytest.mark.parametrize("confidence, expected_first", [
    (MIN_CONFIDENCE, "pl"),           # exactly at the minimum is trusted
    (MIN_CONFIDENCE - EPS, "en"),     # just under: the later confident detection decides
])
def test_first_utterance_minimum_confidence_boundary(confidence, expected_first):
    result = resolve_languages([D("pl", confidence), D("en", 0.95)], lambda: "fb")

    assert result[0] == expected_first


def test_switch_confidence_boundary_is_inclusive_and_just_below_does_not_switch():
    below = resolve_languages([D("en"), D("pl", SWITCH_CONFIDENCE - EPS)], lambda: "fb")
    at = resolve_languages([D("en"), D("pl", SWITCH_CONFIDENCE)], lambda: "fb")

    assert below == ["en", "en"]
    assert at == ["en", "pl"]


def test_alternating_confident_languages_switch_every_time():
    detections = [D("en"), D("pl"), D("en"), D("pl"), D("en")]

    assert resolve_languages(detections, lambda: "fb") == ["en", "pl", "en", "pl", "en"]


def test_single_confident_outlier_switches_and_switches_back():
    detections = [D("pl"), D("pl"), D("en", 0.95), D("pl")]

    assert resolve_languages(detections, lambda: "fb") == ["pl", "pl", "en", "pl"]


def test_unsure_outlier_inside_a_run_does_not_switch_at_all():
    detections = [D("pl"), D("pl"), D("en", 0.6), D("pl")]

    assert resolve_languages(detections, lambda: "fb") == ["pl", "pl", "pl", "pl"]


def test_same_language_detection_keeps_context_even_with_low_confidence():
    assert resolve_languages([D("pl"), D("pl", 0.01)], lambda: "fb") == ["pl", "pl"]


def test_none_detections_never_change_the_context_language():
    assert resolve_languages([D("en"), None, D("pl", 0.6), None], lambda: "fb") == [
        "en", "en", "en", "en"]


def test_no_detections_at_all_returns_empty_list():
    assert resolve_languages([], lambda: "fb") == []




def test_candidate_missing_from_probabilities_gives_no_detection():
    assert restrict_to_candidates([("pl", 1.0)], ["en", "de"]) is None


def test_candidates_with_zero_probability_give_no_detection():
    assert restrict_to_candidates([("en", 0.0), ("pl", 1.0)], ["en"]) is None


def test_single_candidate_keeps_its_raw_probability():
    assert restrict_to_candidates([("pl", 0.3), ("en", 0.7)], ["pl"]) == Detection("pl", 0.3)


def test_candidate_codes_are_matched_case_sensitively():
    # Config validation lower-cases candidates, so an upper-case one never matches here.
    assert restrict_to_candidates([("en", 0.9), ("pl", 0.1)], ["EN"]) is None


def test_candidate_restriction_drops_other_languages_without_renormalising():
    # Without restriction 'uk' would win; among en/pl only pl remains, at its raw probability.
    result = restrict_to_candidates([("uk", 0.6), ("pl", 0.3), ("en", 0.1)], ["en", "pl"])

    assert result == Detection("pl", 0.3)




def _speech(spans_seconds: Sequence[Tuple[float, float]], total: float = 60.0) -> np.ndarray:
    audio = np.zeros(sec(total), dtype=np.float32)
    for start, end in spans_seconds:
        audio[sec(start):sec(end)] = 0.2
    return audio


def _mixed(audio, spans, languages, transcribe_segments=None):
    """Run transcribe_mixed with detections handed out in call order."""
    queue = list(languages)
    detected_lengths: List[int] = []
    calls: List[Tuple[str, int]] = []

    def detect(clip):
        detected_lengths.append(len(clip))
        return queue.pop(0)

    def transcribe(clip, language):
        calls.append((language, len(clip)))
        if transcribe_segments is not None:
            return transcribe_segments(clip, language)
        return [Segment(0.5, 1.0, "x", words=(Word(" x", 0.5, 1.0),))]

    segments, dominant = transcribe_mixed(audio, lambda a: spans, detect, transcribe, lambda: "fb")
    return segments, dominant, detected_lengths, calls


def test_utterance_shorter_than_a_second_is_not_detected_and_takes_the_next_language():
    audio = _speech([(0, 0.5), (3, 6)])
    spans = [(sec(0), sec(0.5)), (sec(3), sec(6))]

    segments, dominant, detected, calls = _mixed(audio, spans, [D("en")])

    assert detected == [sec(3)]  # only the 3 s utterance is detected
    assert calls == [("en", sec(6))]  # the 0.5 s utterance is part of the first (en) run
    assert dominant == "en"


def test_short_utterance_length_threshold_is_exactly_one_second():
    spans = [(sec(0), sec(MIN_DETECTION_SECONDS) - 1), (sec(10), sec(12))]
    audio = _speech([(0, 1), (10, 12)])

    _, _, detected, _ = _mixed(audio, spans, [D("pl")])

    assert len(detected) == 1  # the 1-sample-short utterance was not detected


def test_run_clip_and_offset_match_the_utterances_it_covers():
    audio = _speech([(10, 12), (13, 15)])
    spans = [(sec(10), sec(12)), (sec(13), sec(15))]

    segments, _, _, calls = _mixed(audio, spans, [D("pl"), D("pl")])

    assert calls == [("pl", sec(15) - sec(10))]
    assert segments[0].start == pytest.approx(10.5)


def test_word_times_are_shifted_and_untimed_words_stay_untimed():
    def segs(clip, language):
        return [Segment(0.5, 1.0, "a b", words=(Word(" a", 0.5, 0.8), Word(" b", None, None)))]

    audio = _speech([(20, 21)])
    segments, _, _, _ = _mixed(audio, [(sec(20), sec(21))], [D("en")], transcribe_segments=segs)

    [segment] = segments
    assert segment.start == pytest.approx(20.5) and segment.end == pytest.approx(21.0)
    assert segment.words[0].start == pytest.approx(20.5) and segment.words[0].end == pytest.approx(20.8)
    assert (segment.words[1].start, segment.words[1].end) == (None, None)


def test_segments_without_words_are_shifted_and_keep_an_empty_word_tuple():
    def segs(clip, language):
        return [Segment(1.0, 2.0, "no words")]

    audio = _speech([(5, 6)])
    [segment], _, _, _ = _mixed(audio, [(sec(5), sec(6))], [D("en")], transcribe_segments=segs)

    assert (segment.start, segment.end, segment.words) == (6.0, 7.0, ())


def test_mixed_utterances_produce_one_segment_list_in_time_order_with_languages():
    audio = _speech([(0, 3), (10, 14), (20, 25)])
    spans = [(sec(0), sec(3)), (sec(10), sec(14)), (sec(20), sec(25))]

    segments, dominant, _, calls = _mixed(audio, spans, [D("en"), D("pl"), D("pl")])

    assert [(s.language, round(s.start, 3)) for s in segments] == [("en", 0.5), ("pl", 10.5)]
    assert dominant == "pl"  # 4 s + 5 s of pl against 3 s of en
    assert calls == [("en", sec(3)), ("pl", sec(25) - sec(10))]




def test_engine_with_only_silence_uses_the_whole_file_fallback(monkeypatch):
    class Model:
        def detect_language(self, audio):
            return "pl", 0.99, [("pl", 0.99)]

        def transcribe(self, audio, **kwargs):  # pragma: no cover - must not be called
            raise AssertionError("no speech, nothing to transcribe")

    monkeypatch.setattr(engine_module, "silero_speech_spans", lambda audio: [])
    transcriber = object.__new__(WhisperTranscriber)
    transcriber._config = EngineConfig(model_size="tiny")
    transcriber._model = Model()
    transcriber.device, transcriber.compute_type = "cpu", "int8"

    result = transcriber.transcribe(np.zeros(sec(4), np.float32), TranscribeOptions(multilingual=True))

    assert result.segments == [] and result.language == "pl"
    assert result.duration == pytest.approx(4.0)




def test_language_tag_only_on_first_segment_and_on_changes():
    segments = [Segment(0, 1, "a", language="pl"), Segment(1, 2, "b", language="pl"),
                Segment(2, 3, "c", language="en"), Segment(3, 4, "d", language="en")]

    lines = format_segments(segments)

    assert [line.count("*(") for line in lines] == [1, 0, 1, 0]


def test_untagged_segments_do_not_reset_the_language_in_effect():
    segments = [Segment(0, 1, "a", language="pl"), Segment(1, 2, "b", language=None),
                Segment(2, 3, "c", language="pl")]

    lines = format_segments(segments)

    assert [line.count("*(") for line in lines] == [1, 0, 0]


def test_single_language_in_mixed_mode_has_a_plain_header_and_one_tag():
    segments = [Segment(0, 1, "a", language="pl"), Segment(1, 2, "b", language="pl")]
    result = TranscriptionResult(segments, "pl", 2.0, "cpu", "int8")

    note = render_markdown(result, NoteMetadata.from_result("a.wav", result, "small",
                                                             datetime(2026, 1, 1)))

    assert "- **Language:** pl" in note and "mixed" not in note
    assert note.count("*(pl)*") == 1


def test_header_lists_languages_in_order_of_first_appearance_and_ignores_untagged():
    segments = [Segment(0, 1, "a", language="pl"), Segment(1, 2, "b", language=None),
                Segment(2, 3, "c", language="en"), Segment(3, 4, "d", language="pl"),
                Segment(4, 5, "e", language="de")]
    result = TranscriptionResult(segments, "pl", 5.0, "cpu", "int8")

    note = render_markdown(result, NoteMetadata.from_result("a.wav", result, "small",
                                                             datetime(2026, 1, 1)))

    assert "- **Language:** mixed (pl, en, de)" in note


def test_header_of_untagged_result_is_the_plain_language():
    result = TranscriptionResult([Segment(0, 1, "a")], "en", 1.0, "cpu", "int8")

    note = render_markdown(result, NoteMetadata.from_result("a.wav", result, "small",
                                                             datetime(2026, 1, 1)))

    assert "- **Language:** en" in note and "*(" not in note




def test_candidate_languages_alone_imply_mixed_mode_for_every_file(tmp_path, audio_factory, fake_factory):
    a = audio_factory.audio("a.wav")
    factory = fake_factory()
    config = BatchConfig([a], tmp_path / "out", languages=("en", "pl"))

    BatchTranscriber(factory, config, 1, "fake", probe_file=lambda p: None).run([a])

    [transcriber] = factory.instances
    [options] = transcriber.options
    assert options.multilingual is True and options.languages == ("en", "pl")
    assert options.language is None
