"""Rendering a transcript as Markdown text (pure functions, no file access)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional, Sequence

from speech2note.transcript import Segment, TranscriptionResult

NO_SPEECH_TEXT = "_No speech detected in the recording._"
_SPECIAL_CHARS = re.compile(r"([\\*_#|\[\]<>`])")
_LEADING_BULLET = re.compile(r"^(\s*)([-+])", re.MULTILINE)
_LEADING_NUMBER = re.compile(r"^(\s*)(\d+)\.", re.MULTILINE)


@dataclass(frozen=True)
class TranscriptMetadata:
    """Header information of a transcript."""

    source_name: str
    created: datetime
    model: str
    language: Optional[str] = None
    duration: Optional[float] = None
    device: str = ""
    compute_type: str = ""

    @classmethod
    def from_result(
        cls, source_name: str, result: TranscriptionResult, model: str, created: datetime
    ) -> "TranscriptMetadata":
        """Build metadata for a finished transcription."""
        return cls(source_name, created, model, describe_languages(result), result.duration,
                   result.device, result.compute_type)


def describe_languages(result: TranscriptionResult) -> str:
    """Header text for the language: the detected one, or ``mixed (pl, en)`` for several."""
    seen = list(dict.fromkeys(s.language for s in result.segments if s.language))
    return f"mixed ({', '.join(seen)})" if len(seen) > 1 else result.language


def format_timestamp(seconds: float) -> str:
    """Format seconds as HH:MM:SS (hours are not capped)."""
    total = max(0, int(seconds))
    return f"{total // 3600:02d}:{total % 3600 // 60:02d}:{total % 60:02d}"


def escape_markdown(text: str) -> str:
    """Escape characters that could alter Markdown formatting."""
    text = _SPECIAL_CHARS.sub(r"\\\1", text)
    text = _LEADING_BULLET.sub(r"\1\\\2", text)
    return _LEADING_NUMBER.sub(r"\1\2\\.", text)


def format_segment(segment: Segment, show_language: bool = False) -> str:
    """Render one segment as a paragraph.

    Plain: ``**[00:00:03]** text``. With a speaker: ``**[00:00:03] Speaker 1:** text``.
    ``show_language`` adds a ``*(en)*`` tag before the text.
    """
    stamp = format_timestamp(segment.start)
    prefix = f"**[{stamp}] Speaker {segment.speaker}:**" if segment.speaker else f"**[{stamp}]**"
    tag = f" *({segment.language})*" if show_language and segment.language else ""
    return f"{prefix}{tag} {escape_markdown(segment.text.strip())}"


def format_segments(segments: Sequence[Segment], previous_language: Optional[str] = None) -> List[str]:
    """Render segments, tagging the language only where it differs from the previous segment."""
    lines: List[str] = []
    for segment in segments:
        lines.append(format_segment(segment, segment.language not in (None, previous_language)))
        previous_language = segment.language or previous_language
    return lines


def render_header(title: str, meta: TranscriptMetadata) -> str:
    """Render the title and metadata list followed by the transcript heading."""
    model = f"{meta.model} ({meta.device}, {meta.compute_type})" if meta.device else meta.model
    lines = [
        f"# {title}: {escape_markdown(meta.source_name)}" if meta.source_name else f"# {title}",
        f"- **Date:** {meta.created:%Y-%m-%d %H:%M}",
        f"- **Model:** {escape_markdown(model)}",
        f"- **Language:** {escape_markdown(meta.language or 'auto')}",
    ]
    if meta.duration is not None:
        lines.append(f"- **Duration:** {format_timestamp(meta.duration)}")
    return "\n".join(lines) + "\n\n## Transcript\n\n"


def render_markdown(result: TranscriptionResult, meta: TranscriptMetadata) -> str:
    """Render a complete Markdown transcript for a finished transcription."""
    body = "\n\n".join(format_segments(result.segments)) or NO_SPEECH_TEXT
    return render_header("Transcript", meta) + body + "\n"
