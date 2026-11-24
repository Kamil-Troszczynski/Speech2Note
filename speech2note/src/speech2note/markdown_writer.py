"""Rendering transcripts to Markdown and writing them to disk safely."""

from __future__ import annotations

import os
import re
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import TracebackType
from typing import IO, List, Optional, Sequence, Set, Type

from speech2note.engine import Segment, TranscriptionResult
from speech2note.exceptions import OutputError

NO_SPEECH_TEXT = "_No speech detected in the recording._"
_FORBIDDEN_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)
_MAX_STEM_BYTES = 200  # leaves room for "_NN.md" within the common 255-byte name limit
_SPECIAL_CHARS = re.compile(r"([\\*_#|\[\]<>`])")
_LEADING_BULLET = re.compile(r"^(\s*)([-+])", re.MULTILINE)
_LEADING_NUMBER = re.compile(r"^(\s*)(\d+)\.", re.MULTILINE)


@dataclass(frozen=True)
class NoteMetadata:
    """Header information of a note."""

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
    ) -> "NoteMetadata":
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


def render_header(title: str, meta: NoteMetadata) -> str:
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


def render_markdown(result: TranscriptionResult, meta: NoteMetadata) -> str:
    """Render a complete note for a finished transcription."""
    body = "\n\n".join(format_segments(result.segments)) or NO_SPEECH_TEXT
    return render_header("Transcript", meta) + body + "\n"


def _truncate_utf8(text: str, max_bytes: int) -> str:
    """Cut ``text`` to at most ``max_bytes`` UTF-8 bytes on a character boundary."""
    return text.encode("utf-8")[:max_bytes].decode("utf-8", errors="ignore")


def sanitize_filename(name: str) -> str:
    """Make ``name`` safe as a file stem on Windows, macOS and Linux."""
    cleaned = _truncate_utf8(_FORBIDDEN_FILENAME_CHARS.sub("", name).strip(), _MAX_STEM_BYTES)
    cleaned = cleaned.rstrip(". ")
    if not cleaned:
        return "recording"
    if cleaned.split(".")[0].upper() in _RESERVED_NAMES:
        return f"_{cleaned}"
    return cleaned


def _exists(path: Path) -> bool:
    try:
        return path.exists()
    except OSError as exc:
        raise OutputError(f"Cannot use output path: {path} ({exc})") from exc


class OutputPathAllocator:
    """Thread-safe allocation of unique ``<stem>.md`` paths inside one directory."""

    def __init__(self, output_dir: Path, overwrite: bool = False) -> None:
        self._dir = output_dir
        self._overwrite = overwrite
        self._reserved: Set[str] = set()
        self._lock = threading.Lock()

    def reserve(self, source: Path) -> Path:
        """Reserve and return an output path for ``source``; names never repeat in a batch."""
        stem = sanitize_filename(source.stem)
        with self._lock:
            index = 0
            while True:
                suffix = f"_{index}" if index else ""
                candidate = self._dir / f"{stem}{suffix}.md"
                key = str(candidate).lower()
                if key not in self._reserved and (self._overwrite or not _exists(candidate)):
                    self._reserved.add(key)
                    return candidate
                index += 1


def ensure_output_dir(directory: Path) -> None:
    """Create ``directory`` if needed and make sure it is writable."""
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise OutputError(f"Cannot create output directory: {directory} ({exc})") from exc
    if not os.access(directory, os.W_OK):
        raise OutputError(f"No write permission for directory: {directory}")


def write_markdown_atomic(path: Path, content: str) -> None:
    """Write ``content`` (UTF-8, LF newlines) via a temp file and ``os.replace``.

    The temp file is created with mode 0o666 so the umask yields normal permissions.
    """
    ensure_output_dir(path.parent)
    temp_path = path.parent / f".{uuid.uuid4().hex}.tmp"
    try:
        fd = os.open(temp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        os.replace(temp_path, path)
    except OSError as exc:
        temp_path.unlink(missing_ok=True)
        raise OutputError(f"Cannot write file: {path} ({exc})") from exc


class LiveMarkdownWriter:
    """Writes a header once, then appends segments incrementally with flushing."""

    def __init__(self, path: Path, meta: NoteMetadata) -> None:
        self._path = path
        self._meta = meta
        self._handle: Optional[IO[str]] = None

    def __enter__(self) -> "LiveMarkdownWriter":
        ensure_output_dir(self._path.parent)
        try:
            self._handle = open(self._path, "w", encoding="utf-8", newline="\n")
            self._write(render_header("Live transcript", self._meta))
        except OSError as exc:
            raise OutputError(f"Cannot open file: {self._path} ({exc})") from exc
        return self

    def append(self, segments: Sequence[Segment]) -> None:
        """Append segments (timestamps already relative to the session start)."""
        self._write("".join(format_segment(s) + "\n\n" for s in segments))

    def _write(self, text: str) -> None:
        if self._handle is None:
            raise OutputError("Output file is not open.")
        try:
            self._handle.write(text)
            self._handle.flush()
        except OSError as exc:
            raise OutputError(f"Cannot write file: {self._path} ({exc})") from exc

    def __exit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        if self._handle is not None:
            self._handle.close()
            self._handle = None
