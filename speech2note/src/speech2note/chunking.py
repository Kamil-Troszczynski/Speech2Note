"""Cutting a stream of audio blocks into speech chunks (voice activity detection, no I/O)."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Deque, List, Optional, Protocol

import numpy as np

PREROLL_MS = 200
ENERGY_THRESHOLD = 0.01


class VoiceActivityDetector(Protocol):
    """Decides whether a short block of audio contains speech."""

    def is_speech(self, block: np.ndarray) -> bool: ...


def rms_level(block: np.ndarray) -> float:
    """Root-mean-square amplitude of an audio block."""
    return float(np.sqrt(np.mean(np.square(block))))


class EnergyVad:
    """Simple RMS-energy voice activity detector."""

    def __init__(self, threshold: float = ENERGY_THRESHOLD) -> None:
        self._threshold = threshold

    def is_speech(self, block: np.ndarray) -> bool:
        return rms_level(block) >= self._threshold


@dataclass(frozen=True)
class Chunk:
    """A piece of speech cut from the stream; ``start_seconds`` is session-relative."""

    audio: np.ndarray
    start_seconds: float


class ChunkSegmenter:
    """Cuts a stream of audio blocks into speech chunks.

    A chunk ends after ``silence_ms`` of silence or when it reaches
    ``max_chunk_seconds``. Pure silence is never buffered (only a short pre-roll),
    and chunks with less than ``min_speech_ms`` of speech are discarded.
    """

    def __init__(
        self,
        vad: VoiceActivityDetector,
        sample_rate: int,
        max_chunk_seconds: float,
        silence_ms: int,
        min_speech_ms: int = 200,
        preroll_ms: int = PREROLL_MS,
    ) -> None:
        self._vad = vad
        self._rate = sample_rate
        self._max_samples = int(max_chunk_seconds * sample_rate)
        self._silence_samples = silence_ms * sample_rate // 1000
        self._min_speech_samples = min_speech_ms * sample_rate // 1000
        self._preroll_limit = preroll_ms * sample_rate // 1000
        self._preroll: Deque[np.ndarray] = deque()
        self._preroll_samples = 0
        self._total = 0
        self._reset()

    def _reset(self) -> None:
        self._active = False
        self._blocks: List[np.ndarray] = []
        self._buffered = 0
        self._speech_samples = 0
        self._trailing_silence = 0
        self._start_sample = 0

    def feed(self, block: np.ndarray) -> Optional[Chunk]:
        """Consume one block; return a finished chunk if this block completed one."""
        is_speech = self._vad.is_speech(block)
        if self._active:
            self._append(block, is_speech)
        elif is_speech:
            self._start(block)
        else:
            self._remember_preroll(block)
        self._total += len(block)
        if self._active and (
            self._trailing_silence >= self._silence_samples or self._buffered >= self._max_samples
        ):
            return self._finish()
        return None

    def flush(self) -> Optional[Chunk]:
        """Return the pending partial chunk, if any (call when the stream ends)."""
        return self._finish() if self._active else None

    def _start(self, block: np.ndarray) -> None:
        self._blocks = list(self._preroll) + [block]
        self._buffered = self._preroll_samples + len(block)
        self._start_sample = self._total - self._preroll_samples
        self._speech_samples = len(block)
        self._trailing_silence = 0
        self._preroll.clear()
        self._preroll_samples = 0
        self._active = True

    def _append(self, block: np.ndarray, is_speech: bool) -> None:
        self._blocks.append(block)
        self._buffered += len(block)
        if is_speech:
            self._speech_samples += len(block)
            self._trailing_silence = 0
        else:
            self._trailing_silence += len(block)

    def _remember_preroll(self, block: np.ndarray) -> None:
        self._preroll.append(block)
        self._preroll_samples += len(block)
        while self._preroll_samples > self._preroll_limit and len(self._preroll) > 1:
            self._preroll_samples -= len(self._preroll.popleft())

    def _finish(self) -> Optional[Chunk]:
        chunk = None
        if self._speech_samples >= self._min_speech_samples:
            chunk = Chunk(np.concatenate(self._blocks), self._start_sample / self._rate)
        self._reset()
        return chunk
