"""Input discovery and validation of audio/video files."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Sequence, Tuple

import av
import numpy as np

from speech2note.config import validate_language
from speech2note.exceptions import ConfigError, InputError, InvalidAudioError, NoAudioStreamError

logger = logging.getLogger(__name__)

AUDIO_EXTENSIONS = frozenset(
    {".mp3", ".wav", ".flac", ".ogg", ".opus", ".m4a", ".aac", ".wma", ".aiff", ".aif",
     ".amr", ".webm", ".mka"}
)
VIDEO_EXTENSIONS = frozenset({".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v"})
MEDIA_EXTENSIONS = AUDIO_EXTENSIONS | VIDEO_EXTENSIONS
WHISPER_SAMPLE_RATE = 16000
_CODE_SYNTAX = re.compile(r"[A-Za-z]{2,3}")


@dataclass(frozen=True)
class AudioInfo:
    """Basic facts about a probed media file."""

    duration: Optional[float]
    audio_streams: int


@dataclass(frozen=True)
class InputSpec:
    """A file or directory given by the user, optionally with its own language."""

    path: Path
    language: Optional[str] = None


def parse_input_spec(text: str) -> InputSpec:
    """Parse ``path`` or ``path:lang`` (e.g. ``lecture.mp3:pl``).

    The suffix is only interpreted when ``text`` itself is not an existing path, the part
    before the last colon is one, and the suffix looks like a language code (two or three
    letters, so nothing containing path separators such as the rest of ``C:\\dir\\f.mp3``).
    Codes are case-insensitive; an unknown code on an existing path raises ``ConfigError``.
    """
    head, colon, code = text.rpartition(":")
    if (Path(text).exists() or not colon or not head or not _CODE_SYNTAX.fullmatch(code)
            or not Path(head).exists()):
        return InputSpec(Path(text))
    return InputSpec(Path(head), validate_language(code))


def discover_files(specs: Sequence[InputSpec]) -> Dict[Path, Optional[str]]:
    """Expand specs into an ordered ``{file: language}`` map, de-duplicated by resolved path.

    Explicitly given files are accepted regardless of extension; directories are
    scanned recursively for known media extensions (case-insensitive), skipping hidden
    files and folders.
    A directory's language applies to every file inside. A file given both plainly and with a
    language gets that language; two different languages for one file raise ``ConfigError``.
    """
    found: Dict[Path, Tuple[Path, Optional[str]]] = {}
    for spec in specs:
        item = spec.path
        if not item.exists():
            raise InputError(f"Path does not exist: {item}")
        files = _scan_directory(item) if item.is_dir() else [item]
        if item.is_dir() and not files:
            raise InputError(f"No audio/video files found in directory: {item}")
        for file in files:
            key = file.resolve()
            known_file, known_language = found.get(key, (file, None))
            found[key] = (known_file, _merge_languages(known_file, known_language, spec.language))
    if not found:
        raise InputError("No files to transcribe were given.")
    return {file: language for file, language in found.values()}


def _merge_languages(file: Path, current: Optional[str], new: Optional[str]) -> Optional[str]:
    """A suffixed spec beats a plain one; two different languages for one file conflict."""
    if current is not None and new is not None and current != new:
        raise ConfigError(f"Conflicting languages for {file.name}: '{current}' and '{new}'.")
    return current or new


def discover_inputs(inputs: Sequence[Path]) -> List[Path]:
    """Expand files and directories (with subfolders) into a de-duplicated, ordered list of media files."""
    return list(discover_files([InputSpec(path) for path in inputs]))


def _scan_directory(directory: Path) -> List[Path]:
    return sorted(p for p in directory.rglob("*") if _is_media_file(p, directory))


def _is_media_file(path: Path, root: Path) -> bool:
    relative_parts = path.relative_to(root).parts
    if any(part.startswith(".") for part in relative_parts):
        return False
    return path.suffix.lower() in MEDIA_EXTENSIONS and path.is_file()


def probe(path: Path) -> AudioInfo:
    """Verify that ``path`` is a decodable media file with an audio stream."""
    if not path.is_file():
        raise InputError(f"File does not exist: {path}")
    if path.stat().st_size == 0:
        raise InvalidAudioError(f"File is empty (0 bytes): {path.name}")
    try:
        with av.open(str(path)) as container:
            streams = container.streams.audio
            if not streams:
                raise NoAudioStreamError(f"File has no audio stream: {path.name}")
            if len(streams) > 1:
                logger.info("%s: multiple audio streams (%d), using the first one.", path.name, len(streams))
            _require_decodable_frame(container)
            duration = container.duration / av.time_base if container.duration else None
            return AudioInfo(duration=duration, audio_streams=len(streams))
    except (av.error.FFmpegError, ValueError, OSError) as exc:
        raise InvalidAudioError(f"Cannot read file (corrupt or unsupported format): "
                                f"{path.name}") from exc


def _require_decodable_frame(container: "av.container.InputContainer") -> None:
    frames: Iterator = container.decode(audio=0)
    if next(frames, None) is None:
        raise InvalidAudioError("File contains no audio data.")


def load_audio(path: Path, sample_rate: int = WHISPER_SAMPLE_RATE) -> np.ndarray:
    """Decode the first audio stream of ``path`` into a mono float32 array at ``sample_rate``.

    Decoding is done here rather than by faster-whisper so that it works with any PyAV
    version and any channel layout or source sample rate.
    """
    resampler = av.AudioResampler(format="s16", layout="mono", rate=sample_rate)
    chunks: List[np.ndarray] = []
    try:
        with av.open(str(path)) as container:
            if not container.streams.audio:
                raise NoAudioStreamError(f"File has no audio stream: {path.name}")
            for frame in container.decode(audio=0):
                chunks.extend(f.to_ndarray().ravel() for f in resampler.resample(frame))
            chunks.extend(f.to_ndarray().ravel() for f in resampler.resample(None))
    except (av.error.FFmpegError, ValueError, OSError) as exc:
        raise InvalidAudioError(f"Cannot decode file: {path.name}") from exc
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32) / 32768.0
