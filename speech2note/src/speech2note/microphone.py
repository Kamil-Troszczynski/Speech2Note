"""Audio sources for live mode: the ``AudioSource`` protocol and the microphone implementation.

The audio callback keeps filling a large raw-block queue and must never block, so raw
blocks are dropped (and reported) only if that queue overflows.
"""

from __future__ import annotations

import logging
import queue
import threading
from typing import Any, Iterator, Optional, Protocol, Union

import numpy as np

from speech2note.devices import import_sounddevice
from speech2note.exceptions import AudioDeviceError

logger = logging.getLogger(__name__)

BLOCK_MS = 100
RAW_QUEUE_BLOCKS = 600
QUEUE_POLL_SECONDS = 0.2


class AudioSource(Protocol):
    """Source of mono float32 audio blocks."""

    def start(self) -> None: ...

    def stop(self) -> None: ...

    def blocks(self) -> Iterator[np.ndarray]:
        """Yield blocks until ``stop`` is called and the queue is drained."""
        ...


class SoundDeviceSource:
    """Microphone input via ``sounddevice`` (imported lazily; optional dependency)."""

    def __init__(self, sample_rate: int, device: Optional[Union[int, str]] = None) -> None:
        self._rate = sample_rate
        self._device = device
        self._queue: "queue.Queue[np.ndarray]" = queue.Queue(maxsize=RAW_QUEUE_BLOCKS)
        self._stopped = threading.Event()
        self._stream: Any = None

    def start(self) -> None:
        sd = import_sounddevice()
        try:
            self._stream = sd.InputStream(
                device=self._device,
                samplerate=self._rate,
                channels=1,
                dtype="float32",
                blocksize=self._rate * BLOCK_MS // 1000,
                callback=self._on_audio,
            )
            self._stream.start()
        except (sd.PortAudioError, ValueError) as exc:
            raise AudioDeviceError(
                f"Cannot open the microphone. Check that it is connected and available ({exc})."
            ) from exc

    def stop(self) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        self._stopped.set()

    def blocks(self) -> Iterator[np.ndarray]:
        while True:
            try:
                yield self._queue.get(timeout=QUEUE_POLL_SECONDS)
            except queue.Empty:
                if self._stopped.is_set():
                    return

    def _on_audio(self, indata: np.ndarray, frames: int, time_info: Any, status: Any) -> None:
        if status:
            logger.warning("Audio device warning: %s", status)
        try:
            self._queue.put_nowait(indata[:, 0].copy())
        except queue.Full:
            logger.warning("Audio buffer overflow - a piece of the recording was dropped.")
