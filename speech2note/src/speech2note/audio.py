"""Probing and decoding audio/video files with PyAV."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, List, Optional

import av
import numpy as np

from speech2note.exceptions import InputError, InvalidAudioError, NoAudioStreamError

logger = logging.getLogger(__name__)

WHISPER_SAMPLE_RATE = 16000


@dataclass(frozen=True)
class AudioInfo:
    """Basic facts about a probed media file."""

    duration: Optional[float]
    audio_streams: int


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
