"""Cleaning up word-level speaker labels near turn boundaries.

Diarization turn boundaries are off by a few hundred milliseconds, so the words next
to a boundary often land on the wrong speaker ("...my specialization. Thank | you
for explaining..."). Two corrections are applied to the speakers of one segment:

1. tiny isolated runs (at most two words, under 0.6 s) are absorbed by a neighbour,
   unless they form a complete sentence of their own (an interjection like "Yes.");
2. each remaining boundary moves to the nearest sentence end within three words and
   one second of spoken time of where it was (pauses do not count, because Whisper may
   place a word before a long silence); with no sentence end nearby it stays.
"""

from __future__ import annotations

import re
from typing import List, Sequence

from speech2note.transcript import Word

SENTENCE_END = re.compile(r"[.?!…][\"'”’»)\]]*$")
ABBREVIATIONS = frozenset({
    "dr.", "mr.", "mrs.", "ms.", "prof.", "st.", "e.g.", "i.e.",   # English
    "np.", "itd.", "tzn.", "tj.",                                   # Polish
})
MAX_SNAP_WORDS = 3
MAX_SNAP_SECONDS = 1.0
MAX_BLIP_WORDS = 2
MAX_BLIP_SECONDS = 0.6

Run = List[int]  # [speaker, first word index, end index (exclusive)]


def refine_speakers(words: Sequence[Word], speakers: Sequence[int]) -> List[int]:
    """Return corrected per-word speakers for one segment."""
    refined = _absorb_blips(words, list(speakers))
    return _snap_to_sentences(words, refined)


def _runs(speakers: Sequence[int]) -> List[Run]:
    runs: List[Run] = []
    for index, speaker in enumerate(speakers):
        if runs and runs[-1][0] == speaker:
            runs[-1][2] = index + 1
        else:
            runs.append([speaker, index, index + 1])
    return runs


def _ends_sentence(word: Word) -> bool:
    """True for a word ending in . ? ! … (optionally followed by closing quotes or brackets)."""
    token = word.text.strip()
    return bool(SENTENCE_END.search(token)) and token.lower().rstrip("\"'”’»)]") not in ABBREVIATIONS


def _duration(words: Sequence[Word]) -> float:
    starts = [w.start for w in words if w.start is not None]
    ends = [w.end for w in words if w.end is not None]
    return max(ends) - min(starts) if starts and ends else 0.0


def _absorb_blips(words: Sequence[Word], speakers: List[int]) -> List[int]:
    runs = _runs(speakers)
    index = 1
    while index < len(runs) - 1:
        _, start, end = runs[index]
        if _is_blip(words, start, end) and not _is_interjection(words, start, end):
            into_next = _ends_sentence(words[start - 1]) and not _ends_sentence(words[end - 1])
            speakers[start:end] = [runs[index + 1 if into_next else index - 1][0]] * (end - start)
            runs = _runs(speakers)
            index = max(1, index - 1)
        else:
            index += 1
    return speakers


def _is_blip(words: Sequence[Word], start: int, end: int) -> bool:
    return end - start <= MAX_BLIP_WORDS and _duration(words[start:end]) < MAX_BLIP_SECONDS


def _is_interjection(words: Sequence[Word], start: int, end: int) -> bool:
    return _ends_sentence(words[start - 1]) and _ends_sentence(words[end - 1])


def _snap_to_sentences(words: Sequence[Word], speakers: List[int]) -> List[int]:
    runs = _runs(speakers)
    for index in range(1, len(runs)):
        boundary = runs[index][1]
        low, high = runs[index - 1][1] + 1, runs[index][2] - 1
        nearby = range(max(low, boundary - MAX_SNAP_WORDS), min(high, boundary + MAX_SNAP_WORDS) + 1)
        candidates = [
            c for c in nearby
            if _ends_sentence(words[c - 1])
            and _spoken_seconds(words[min(c, boundary):max(c, boundary)]) <= MAX_SNAP_SECONDS
        ]
        if not candidates:
            continue
        target = min(candidates, key=lambda c: abs(c - boundary))
        if target < boundary:
            speakers[target:boundary] = [runs[index][0]] * (boundary - target)
        else:
            speakers[boundary:target] = [runs[index - 1][0]] * (target - boundary)
        runs[index - 1][2] = runs[index][1] = target
    return speakers


def _spoken_seconds(moved: Sequence[Word]) -> float:
    """Speech time of the words that would change speaker (silent gaps do not count)."""
    return sum(w.end - w.start for w in moved if w.start is not None and w.end is not None)
