"""Merging Whisper output with speaker turns into per-speaker segments."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Sequence

from speech2note.diarization import SpeakerTurn
from speech2note.speaker_snapping import refine_speakers
from speech2note.transcript import Segment, Word


def assign_speakers(segments: Sequence[Segment], turns: Sequence[SpeakerTurn]) -> List[Segment]:
    """Label segments with speakers (1-based, numbered by first appearance).

    Every word goes to the turn it overlaps most, or to the nearest turn in time when
    it overlaps none. Speaker changes are then moved to sentence ends (see
    ``speaker_snapping``), also across Whisper segment boundaries, the text is cut where
    the speaker changes, and neighbouring pieces of the same speaker and language are
    merged into one paragraph. Segments without word timing are treated as a single
    word. Without any turns the segments are returned unlabeled.
    """
    if not turns:
        return list(segments)
    units = [_Unit(word, segment) for segment in segments for word in _words_of(segment)]
    raw = [s for segment in segments for s in _word_speakers(_words_of(segment), segment, turns)]
    speakers = refine_speakers([unit.word for unit in units], raw)
    return _renumber(_to_pieces(units, speakers))


@dataclass(frozen=True)
class _Unit:
    word: Word
    segment: Segment


def _words_of(segment: Segment) -> List[Word]:
    """Non-blank words of a segment; the whole text counts as one word without word timing."""
    words = [word for word in segment.words if word.text.strip()]
    if not words and segment.text.strip():
        words = [Word(f" {segment.text}", segment.start, segment.end)]
    return words


def _to_pieces(units: Sequence[_Unit], speakers: Sequence[int]) -> List[Segment]:
    pieces: List[Segment] = []
    for unit, speaker in zip(units, speakers):
        last = pieces[-1] if pieces else None
        if last and last.speaker == speaker and last.language == unit.segment.language:
            pieces[-1] = replace(last, end=_end(unit.word, last.end), text=last.text + unit.word.text)
        else:
            start = unit.word.start if unit.word.start is not None else unit.segment.start
            pieces.append(Segment(start, _end(unit.word, unit.segment.end), unit.word.text,
                                  unit.segment.language, speaker))
    return [replace(piece, text=piece.text.strip()) for piece in pieces]


def _word_speakers(
    words: Sequence[Word], segment: Segment, turns: Sequence[SpeakerTurn]
) -> List[int]:
    found: List[Optional[int]] = [
        _best_turn(w.start, w.end, turns) if w.start is not None and w.end is not None else None
        for w in words
    ]
    fallback = next((s for s in found if s is not None), None)
    if fallback is None:
        fallback = _best_turn(segment.start, segment.end, turns)
    resolved: List[int] = []
    for speaker in found:
        resolved.append(speaker if speaker is not None else (resolved[-1] if resolved else fallback))
    return resolved


def _best_turn(start: float, end: float, turns: Sequence[SpeakerTurn]) -> int:
    """Speaker of the turn with maximum overlap; ties and misses fall back to proximity."""
    best = min(turns, key=lambda t: (-_overlap(start, end, t), _distance(start, end, t)))
    return best.speaker


def _overlap(start: float, end: float, turn: SpeakerTurn) -> float:
    return max(0.0, min(end, turn.end) - max(start, turn.start))


def _distance(start: float, end: float, turn: SpeakerTurn) -> float:
    return max(0.0, turn.start - end, start - turn.end)


def _end(word: Word, default: float) -> float:
    return word.end if word.end is not None else default


def _renumber(segments: Sequence[Segment]) -> List[Segment]:
    numbers: Dict[Optional[int], int] = {}
    return [
        replace(s, speaker=numbers.setdefault(s.speaker, len(numbers) + 1), words=()) for s in segments
    ]
