"""The transcript data model: words, segments and the result of one transcription.

These types carry no behaviour and depend on nothing else in the package, so the engine,
the speaker assignment and the Markdown output can all share them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple


@dataclass(frozen=True)
class Word:
    """A word with optional timing (seconds); ``text`` keeps its leading space."""

    text: str
    start: Optional[float] = None
    end: Optional[float] = None


@dataclass(frozen=True)
class Segment:
    """A recognised piece of speech; times are in seconds.

    ``language`` is set in multilingual mode, ``speaker`` (1-based) after speaker
    identification, and ``words`` when word timestamps were requested.
    """

    start: float
    end: float
    text: str
    language: Optional[str] = None
    speaker: Optional[int] = None
    words: Tuple[Word, ...] = ()


@dataclass(frozen=True)
class TranscriptionResult:
    """Outcome of transcribing one recording or chunk."""

    segments: List[Segment] = field(default_factory=list)
    language: str = ""
    duration: float = 0.0
    device: str = ""
    compute_type: str = ""
