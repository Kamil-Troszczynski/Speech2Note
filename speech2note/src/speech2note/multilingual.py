"""Mixed-language transcription: detect the language of every utterance.

Whisper decodes a whole 30-second window in a single language, so a recording that
switches language between sentences loses or garbles the minority language. Instead:

1. Silero VAD cuts the audio into utterances (speech between pauses).
2. Close utterances are merged while they fit in one 30-second window; longer ones
   are cut into 30-second windows.
3. The language of each utterance is detected on its own audio (optionally among a
   candidate set, whose raw probabilities are used). Very short utterances keep the language in effect, and an
   utterance switches away from it only with high confidence (``SWITCH_CONFIDENCE``).
4. Consecutive utterances in the same language form a run. Each run is transcribed in
   one call (Whisper always processes whole 30-second windows, so transcribing every
   short utterance separately would be very slow), with segment and word timestamps
   shifted to the position of the run in the recording.

A language switch inside one sentence without a pause is not split.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import TYPE_CHECKING, Callable, List, Optional, Sequence, Tuple

import numpy as np

if TYPE_CHECKING:  # engine imports this module, so avoid a runtime cycle
    from speech2note.engine import Segment

SAMPLE_RATE = 16000
MAX_UTTERANCE_SECONDS = 30.0
MERGE_GAP_SECONDS = 0.3
MIN_DETECTION_SECONDS = 1.0
MIN_CONFIDENCE = 0.5      # minimum for the first utterance of a recording
SWITCH_CONFIDENCE = 0.85  # minimum to switch away from the language in effect
VAD_MIN_SILENCE_MS = 500
VAD_SPEECH_PAD_MS = 200

SpeechDetector = Callable[[np.ndarray], List[Tuple[int, int]]]
LanguageDetector = Callable[[np.ndarray], Optional["Detection"]]
UtteranceTranscriber = Callable[[np.ndarray, str], List["Segment"]]


@dataclass(frozen=True)
class Detection:
    """A detected language and the probability Whisper gave it."""

    language: str
    confidence: float


@dataclass(frozen=True)
class Utterance:
    """A span of the recording, in samples."""

    start: int
    end: int

    @property
    def seconds(self) -> float:
        return (self.end - self.start) / SAMPLE_RATE


def silero_speech_spans(audio: np.ndarray) -> List[Tuple[int, int]]:
    """Speech spans (start, end in samples) found by faster-whisper's Silero VAD."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    options = VadOptions(
        min_silence_duration_ms=VAD_MIN_SILENCE_MS,
        speech_pad_ms=VAD_SPEECH_PAD_MS,
        max_speech_duration_s=MAX_UTTERANCE_SECONDS,
    )
    return [(t["start"], t["end"]) for t in get_speech_timestamps(audio, options)]


def build_utterances(spans: Sequence[Tuple[int, int]]) -> List[Utterance]:
    """Merge close spans while they fit one window, then cut over-long ones into windows."""
    max_samples = int(MAX_UTTERANCE_SECONDS * SAMPLE_RATE)
    gap_samples = int(MERGE_GAP_SECONDS * SAMPLE_RATE)
    merged: List[Utterance] = []
    for start, end in spans:
        if merged and start - merged[-1].end < gap_samples and end - merged[-1].start <= max_samples:
            merged[-1] = Utterance(merged[-1].start, max(end, merged[-1].end))
        else:
            merged.append(Utterance(start, end))
    return [window for u in merged for window in _windows(u, max_samples)]


def _windows(utterance: Utterance, max_samples: int) -> List[Utterance]:
    return [
        Utterance(start, min(start + max_samples, utterance.end))
        for start in range(utterance.start, utterance.end, max_samples)
    ]


def group_runs(
    utterances: Sequence[Utterance], languages: Sequence[str]
) -> List[Tuple[Utterance, str]]:
    """Join consecutive same-language utterances into runs spanning their pauses."""
    runs: List[Tuple[Utterance, str]] = []
    for utterance, language in zip(utterances, languages):
        if runs and runs[-1][1] == language:
            runs[-1] = (Utterance(runs[-1][0].start, utterance.end), language)
        else:
            runs.append((utterance, language))
    return runs


def resolve_languages(
    detections: Sequence[Optional[Detection]], fallback: Callable[[], str]
) -> List[str]:
    """Choose the language of every utterance, with hysteresis against stray detections.

    ``None`` entries (too short to detect) keep the context language. The first
    utterance takes its own detection when it reaches ``MIN_CONFIDENCE``; earlier
    unsure ones borrow that language, or the whole-file ``fallback`` if there is none.
    After that an utterance leaves the context language (the previous one) only when
    its detection reaches ``SWITCH_CONFIDENCE``; accented speech is often detected as
    another language with low confidence, genuine switches score high.
    """
    first = next((d.language for d in detections if d and d.confidence >= MIN_CONFIDENCE), None)
    context = first if first is not None else fallback()
    started = False
    resolved: List[str] = []
    for detection in detections:
        if detection is None or (not started and detection.confidence < MIN_CONFIDENCE):
            language = context
        elif not started:
            language, started = detection.language, True
        elif detection.language == context or detection.confidence >= SWITCH_CONFIDENCE:
            language = detection.language
        else:
            language = context
        resolved.append(language)
        context = language
    return resolved


def restrict_to_candidates(
    probabilities: Sequence[Tuple[str, float]], allowed: Sequence[str]
) -> Optional[Detection]:
    """Best language among ``allowed`` with its raw probability, or ``None`` if none has any.

    The probabilities are deliberately not renormalised: over two candidates that would
    inflate the score of a language that merely beat a weak rival (accented English
    detected as Polish), defeating the switch threshold.
    """
    kept = [(code, p) for code, p in probabilities if code in allowed and p > 0]
    if not kept:
        return None
    code, best = max(kept, key=lambda item: item[1])
    return Detection(code, best)


def transcribe_mixed(
    audio: np.ndarray,
    speech_spans: SpeechDetector,
    detect: LanguageDetector,
    transcribe: UtteranceTranscriber,
    fallback_language: Callable[[], str],
) -> Tuple[List[Segment], str]:
    """Transcribe ``audio`` utterance by utterance; return segments and the dominant language."""
    fallback_language = lru_cache(maxsize=1)(fallback_language)  # whole-file detection runs at most once
    utterances = build_utterances(speech_spans(audio))
    clips = [audio[u.start:u.end] for u in utterances]
    detections = [_detect_utterance(clip, detect) for clip in clips]
    languages = resolve_languages(detections, fallback_language)
    segments: List[Segment] = []
    for run, language in group_runs(utterances, languages):
        offset = run.start / SAMPLE_RATE
        clip = audio[run.start:run.end]
        segments.extend(_shift(s, offset, language) for s in transcribe(clip, language))
    return segments, _dominant(utterances, languages, fallback_language)


def _detect_utterance(clip: np.ndarray, detect: LanguageDetector) -> Optional[Detection]:
    return detect(clip) if len(clip) >= MIN_DETECTION_SECONDS * SAMPLE_RATE else None  # None: keep context


def _shift(segment: Segment, offset: float, language: str) -> Segment:
    words = tuple(
        replace(
            w,
            start=None if w.start is None else w.start + offset,
            end=None if w.end is None else w.end + offset,
        )
        for w in segment.words
    )
    return replace(segment, start=segment.start + offset, end=segment.end + offset,
                   language=language, words=words)


def _dominant(
    utterances: Sequence[Utterance], languages: Sequence[str], fallback: Callable[[], str]
) -> str:
    seconds: Counter = Counter()
    for utterance, language in zip(utterances, languages):
        seconds[language] += utterance.seconds
    return seconds.most_common(1)[0][0] if seconds else fallback()
