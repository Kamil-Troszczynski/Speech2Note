"""Live transcription from the microphone.

Pipeline: audio source -> ``ChunkSegmenter`` (VAD) -> bounded chunk queue ->
transcription worker thread -> terminal + ``LiveMarkdownWriter``.

Backpressure choice: when the chunk queue is full the producer (main thread)
blocks and logs a warning instead of silently dropping speech. Meanwhile the
audio callback keeps filling a large raw-block queue; only if that overflows are
raw blocks dropped (and reported), since a real-time callback must never block.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Deque, Iterator, List, Optional, Protocol, Union

import numpy as np

from speech2note.config import LiveConfig
from speech2note.engine import Segment, TranscriberFactory, TranscriptionResult
from speech2note.devices import import_sounddevice
from speech2note.exceptions import AudioDeviceError, TranscriptionError
from speech2note.markdown_writer import LiveMarkdownWriter, NoteMetadata, format_timestamp

logger = logging.getLogger(__name__)

BLOCK_MS = 100
RAW_QUEUE_BLOCKS = 600
QUEUE_POLL_SECONDS = 0.2
PUT_TIMEOUT_SECONDS = 1.0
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


class LiveListener:
    """Receives structured events of a live session; the defaults ignore everything.

    Methods are called from the session's threads (``run`` caller and the worker
    thread), never from a GUI thread: implementations must be thread-safe.
    """

    def model_loading(self) -> None:
        """The transcription model is being loaded (may download on first use)."""

    def recording_started(self) -> None:
        """The model is ready and the microphone is open."""

    def level(self, rms: float) -> None:
        """RMS level of the latest audio block."""

    def segment(self, segment: Segment) -> None:
        """A transcribed segment with session-relative timestamps."""


class _TranscriptionWorker:
    """Thread owning its own transcriber; consumes chunks until it receives ``None``."""

    def __init__(
        self,
        factory: TranscriberFactory,
        chunks: "queue.Queue[Optional[Chunk]]",
        on_result: Callable[[Chunk, TranscriptionResult], None],
    ) -> None:
        self._factory = factory
        self._chunks = chunks
        self._on_result = on_result
        self._ready = threading.Event()
        self._load_error: Optional[BaseException] = None
        self._thread = threading.Thread(target=self._run, name="live-worker", daemon=True)

    def start_and_wait_ready(self) -> None:
        """Start the thread and block until the model is loaded; re-raise load errors."""
        self._thread.start()
        while not self._ready.wait(QUEUE_POLL_SECONDS):
            pass
        if self._load_error is not None:
            raise self._load_error

    def is_alive(self) -> bool:
        return self._thread.is_alive()

    def join(self) -> None:
        while self._thread.is_alive():
            self._thread.join(QUEUE_POLL_SECONDS)

    def _run(self) -> None:
        try:
            transcriber = self._factory()
        except Exception as exc:
            self._load_error = exc
            return
        finally:
            self._ready.set()
        while (chunk := self._chunks.get()) is not None:
            try:
                self._on_result(chunk, transcriber.transcribe(chunk.audio))
            except Exception:
                logger.exception("Failed to transcribe a recording chunk (skipped).")


class LiveSession:
    """Records from an audio source and writes a growing Markdown note."""

    def __init__(
        self,
        config: LiveConfig,
        factory: TranscriberFactory,
        model_name: str,
        language: Optional[str] = None,
        source: Optional[AudioSource] = None,
        vad: Optional[VoiceActivityDetector] = None,
        emit: Callable[[str], None] = print,
        listener: Optional[LiveListener] = None,
    ) -> None:
        self._config = config
        self._factory = factory
        self._model_name = model_name
        self._language = language
        self._source = source or SoundDeviceSource(config.sample_rate)
        self._vad = vad or EnergyVad()
        self._emit = emit
        self._listener = listener or LiveListener()
        self._stop_requested = threading.Event()
        self._chunks: "queue.Queue[Optional[Chunk]]" = queue.Queue(maxsize=config.queue_maxsize)
        self._worker: Optional[_TranscriptionWorker] = None

    def stop(self) -> None:
        """Ask a running session to finish; safe to call from any thread."""
        self._stop_requested.set()

    def run(self) -> None:
        """Record until ``stop()`` or Ctrl+C; finish pending work first.

        After ``stop()`` this returns normally; on Ctrl+C it re-raises ``KeyboardInterrupt``.
        """
        meta = NoteMetadata("", datetime.now(), self._model_name, self._language)
        with LiveMarkdownWriter(self._config.output, meta) as writer:
            self._worker = worker = _TranscriptionWorker(
                self._factory, self._chunks, lambda c, r: self._handle_result(writer, c, r)
            )
            self._listener.model_loading()
            worker.start_and_wait_ready()
            segmenter = self._build_segmenter()
            interrupted = False
            try:
                self._source.start()
                self._emit("Recording... (press Ctrl+C to stop)")
                self._listener.recording_started()
                for block in self._source.blocks():
                    self._listener.level(rms_level(block))
                    self._submit(segmenter.feed(block))
                    if self._stop_requested.is_set():
                        break
            except KeyboardInterrupt:
                interrupted = True
            finally:
                self._source.stop()
                self._submit(segmenter.flush())
                self._submit_blocking(None)
                worker.join()
        if interrupted:
            raise KeyboardInterrupt

    def _build_segmenter(self) -> ChunkSegmenter:
        cfg = self._config
        return ChunkSegmenter(
            self._vad, cfg.sample_rate, cfg.max_chunk_seconds, cfg.silence_ms, cfg.min_speech_ms
        )

    def _submit(self, chunk: Optional[Chunk]) -> None:
        if chunk is not None:
            self._submit_blocking(chunk)

    def _submit_blocking(self, item: Optional[Chunk]) -> None:
        while True:
            try:
                self._chunks.put(item, timeout=PUT_TIMEOUT_SECONDS)
                return
            except queue.Full:
                if self._worker is None or not self._worker.is_alive():
                    raise TranscriptionError("The transcription worker stopped unexpectedly.")
                logger.warning("Transcription is falling behind the recording - pausing audio intake.")

    def _handle_result(
        self, writer: LiveMarkdownWriter, chunk: Chunk, result: TranscriptionResult
    ) -> None:
        shifted = [
            Segment(s.start + chunk.start_seconds, s.end + chunk.start_seconds, s.text)
            for s in result.segments
        ]
        for segment in shifted:
            self._emit(f"[{format_timestamp(segment.start)}] {segment.text}")
            self._listener.segment(segment)
        writer.append(shifted)
