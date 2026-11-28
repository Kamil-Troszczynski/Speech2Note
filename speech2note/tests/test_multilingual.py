"""Utterance-level language detection (multilingual.py) and its use by the engine."""

from __future__ import annotations

from types import SimpleNamespace
from typing import List

import numpy as np
import pytest

from speech2note import engine as engine_module
from speech2note.config import BatchConfig, EngineConfig
from speech2note.diarization import SpeakerTurn
from speech2note.engine import TranscribeOptions, WhisperTranscriber
from speech2note.exceptions import ConfigError
from speech2note.languages import parse_language_list
from speech2note.multilingual import (
    SAMPLE_RATE,
    SWITCH_CONFIDENCE,
    Detection,
    Utterance,
    build_utterances,
    resolve_languages,
    restrict_to_candidates,
    transcribe_mixed,
)
from speech2note.speakers import assign_speakers
from speech2note.transcript import Segment, Word

S = SAMPLE_RATE


def sec(value: float) -> int:
    return int(value * S)



def test_close_spans_merge_but_distant_ones_stay_apart():
    spans = [(sec(0), sec(1)), (sec(1.2), sec(2)), (sec(3), sec(4))]

    assert build_utterances(spans) == [Utterance(sec(0), sec(2)), Utterance(sec(3), sec(4))]


def test_merging_stops_at_one_window():
    spans = [(sec(0), sec(20)), (sec(20.1), sec(35))]

    assert build_utterances(spans) == [Utterance(sec(0), sec(20)), Utterance(sec(20.1), sec(35))]


def test_over_long_span_is_cut_into_30_second_windows():
    windows = build_utterances([(sec(5), sec(70))])

    assert [(w.start, w.end) for w in windows] == [
        (sec(5), sec(35)), (sec(35), sec(65)), (sec(65), sec(70))]


def D(language, confidence=0.95):
    return Detection(language, confidence)


@pytest.mark.parametrize("detections, expected", [
    ([None, D("pl"), None, D("pl")], ["pl", "pl", "pl", "pl"]),   # leading gap borrows the first confident one
    ([None, None], ["xx", "xx"]),                                  # nothing confident: whole-file fallback
    ([D("en"), None, None, D("pl"), None], ["en", "en", "en", "pl", "pl"]),
    ([D("pl", 0.3), D("en", 0.9)], ["en", "en"]),                  # an unsure first utterance is not trusted
])
def test_short_and_unsure_utterances_keep_the_language_in_effect(detections, expected):
    assert resolve_languages(detections, lambda: "xx") == expected


def test_low_confidence_switch_is_suppressed_and_high_confidence_switch_happens():
    detections = [D("en", 0.9), D("pl", 0.58), D("sv", 0.61), D("pl", SWITCH_CONFIDENCE), D("pl", 0.6)]

    assert resolve_languages(detections, lambda: "xx") == ["en", "en", "en", "pl", "pl"]


def test_glosllma_like_sequence_still_switches_from_english_to_polish():
    detections = [D("en", 0.93), D("pl", 1.0), D("pl", 0.99)]

    assert resolve_languages(detections, lambda: "xx") == ["en", "pl", "pl"]


def test_candidates_are_filtered_without_renormalising():
    probabilities = [("pl", 0.50), ("en", 0.40), ("sv", 0.10)]

    assert restrict_to_candidates(probabilities, ["en", "sv"]) == Detection("en", 0.40)
    assert restrict_to_candidates([("de", 1.0)], ["en", "pl"]) is None


def test_language_list_parsing_and_validation():
    assert parse_language_list(" en, pl ,") == ("en", "pl")
    assert parse_language_list("") == ()
    with pytest.raises(ConfigError):
        parse_language_list("en,xx")
    with pytest.raises(ConfigError):
        BatchConfig(languages=("zz",))
    assert BatchConfig(languages=("en", "pl")).mixed_languages



class Scripted:
    def __init__(self, languages, confidences=None):
        self.languages = languages
        self.confidences = confidences or {}
        self.transcribed: List[tuple] = []

    def detect(self, clip):
        marker = int(round(clip[0]))
        return Detection(self.languages[marker], self.confidences.get(marker, 0.95))

    def transcribe(self, clip, language):
        marker = int(round(clip[0]))
        self.transcribed.append((marker, language))
        word = Word(f" w{marker}", 0.5, 1.0)
        return [Segment(0.5, 1.0, f"w{marker}", words=(word,))]


def _audio(*utterances):
    """Audio whose utterances start with distinct marker samples; returns (audio, spans)."""
    audio = np.zeros(sec(60), dtype=np.float32)
    spans = []
    for marker, (start, end) in enumerate(utterances):
        audio[sec(start):sec(end)] = marker
        spans.append((sec(start), sec(end)))
    return audio, spans


def test_each_utterance_is_transcribed_in_its_language_with_shifted_timestamps():
    audio, spans = _audio((0, 3), (10, 14), (20, 25))
    scripted = Scripted(["en", "pl", "pl"])

    segments, dominant = transcribe_mixed(audio, lambda a: spans, scripted.detect,
                                          scripted.transcribe, lambda: "xx")

    assert [(s.language, s.start) for s in segments] == [("en", 0.5), ("pl", 10.5)]
    assert segments[1].words[0].start == 10.5 and segments[1].words[0].end == 11.0
    assert dominant == "pl"
    assert scripted.transcribed == [(0, "en"), (1, "pl")]  # the two Polish utterances form one run


def test_consecutive_same_language_utterances_are_transcribed_in_one_call():
    audio, spans = _audio((0, 3), (5, 8), (10, 13), (20, 23))
    scripted = Scripted(["pl", "pl", "pl", "en"])
    calls = []

    def transcribe(clip, language):
        calls.append((len(clip) / S, language))
        return []

    transcribe_mixed(audio, lambda a: spans, scripted.detect, transcribe, lambda: "xx")

    assert calls == [(13.0, "pl"), (3.0, "en")]  # the first run spans the pauses between its utterances


def test_short_and_weakly_detected_utterances_keep_the_previous_language():
    audio, spans = _audio((0, 4), (10, 10.5), (20, 24))
    scripted = Scripted(["en", "pl", "pl"], confidences={2: 0.6})

    segments, _ = transcribe_mixed(audio, lambda a: spans, scripted.detect,
                                   scripted.transcribe, lambda: "xx")

    assert [s.language for s in segments] == ["en"]


def test_speakers_and_languages_combine_on_shifted_words():
    audio, spans = _audio((0, 3), (10, 14))
    scripted = Scripted(["en", "pl"])
    segments, _ = transcribe_mixed(audio, lambda a: spans, scripted.detect,
                                   scripted.transcribe, lambda: "xx")

    dialogue = assign_speakers(segments, [SpeakerTurn(0, 5, 0), SpeakerTurn(9, 15, 1)])

    assert [(s.speaker, s.language, s.start) for s in dialogue] == [(1, "en", 0.5), (2, "pl", 10.5)]




class FakeModel:
    def __init__(self):
        self.transcribe_calls = []
        self.detections = 0

    def detect_language(self, audio):
        self.detections += 1
        return "pl", 0.99, [("pl", 0.99), ("en", 0.01)]

    def transcribe(self, audio, **kwargs):
        self.transcribe_calls.append(kwargs)
        raw = SimpleNamespace(start=0.0, end=1.0, text=" hi", words=None)
        return [raw], SimpleNamespace(language="pl", duration=len(audio) / S)


def _transcriber(model, language=None) -> WhisperTranscriber:
    transcriber = object.__new__(WhisperTranscriber)
    transcriber._config = EngineConfig(model_size="tiny", language=language)
    transcriber._model = model
    transcriber.device, transcriber.compute_type = "cpu", "int8"
    return transcriber


def test_explicit_language_wins_over_mixed_mode():
    model = FakeModel()

    result = _transcriber(model).transcribe(np.zeros(S, np.float32),
                                            TranscribeOptions(language="de", multilingual=True))

    assert [c["language"] for c in model.transcribe_calls] == ["de"]
    assert model.detections == 0 and result.segments[0].language is None


def test_mixed_mode_transcribes_runs_in_the_detected_language(monkeypatch):
    model = FakeModel()
    monkeypatch.setattr(engine_module, "silero_speech_spans",
                        lambda audio: [(0, sec(2)), (sec(5), sec(8))])

    result = _transcriber(model).transcribe(np.zeros(sec(10), np.float32),
                                            TranscribeOptions(multilingual=True))

    assert [c["language"] for c in model.transcribe_calls] == ["pl"]  # one run for both utterances
    assert [s.start for s in result.segments] == [0.0]
    assert result.language == "pl" and result.duration == pytest.approx(10.0)


def test_candidate_languages_reach_the_detector_through_the_engine(monkeypatch):
    class Model(FakeModel):
        def detect_language(self, audio):
            return "pl", 0.6, [("pl", 0.6), ("en", 0.3), ("de", 0.1)]

    monkeypatch.setattr(engine_module, "silero_speech_spans", lambda audio: [(0, sec(2))])
    model = Model()

    _transcriber(model).transcribe(np.zeros(sec(3), np.float32),
                                   TranscribeOptions(multilingual=True, languages=("en", "de")))

    assert [c["language"] for c in model.transcribe_calls] == ["en"]


def test_cli_rejects_invalid_languages_option(tmp_path):
    from speech2note.cli import main

    file = tmp_path / "a.wav"
    file.write_bytes(b"x")

    assert main(["transcribe", str(file), "--languages", "en,xx"]) == 2
