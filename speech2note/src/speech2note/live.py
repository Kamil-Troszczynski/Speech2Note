"""Live transcription from the microphone.

Pipeline: ``AudioSource`` (microphone.py) -> ``ChunkSegmenter`` (chunking.py) -> bounded
chunk queue -> transcription worker thread -> terminal + ``LiveMarkdownWriter``.

Backpressure choice: when the chunk queue is full the producer (main thread) blocks and
logs a warning instead of silently dropping speech.
"""

from __future__ import annotations

import logging
import queue
import threading
from datetime import datetime
from typing import Callable, Optional

from speech2note.chunking import Chunk, ChunkSegmenter, EnergyVad, VoiceActivityDetector, rms_level
from speech2note.config import LiveConfig
from speech2note.engine import TranscriberFactory
from speech2note.exceptions import TranscriptionError
from speech2note.microphone import QUEUE_POLL_SECONDS, AudioSource, SoundDeviceSource
from speech2note.output import LiveMarkdownWriter
from speech2note.rendering import TranscriptMetadata, format_timestamp
from speech2note.transcript import Segment, TranscriptionResult

logger = logging.getLogger(__name__)

PUT_TIMEOUT_SECONDS = 1.0


class LiveListener:
    """Receives structured events of a live session; the defaults ignore everything.

    Methods are called from the session's threads (``run`` caller and the worker
    thread): implementations must be thread-safe.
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
    """Records from an audio source and writes a growing Markdown transcript."""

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
        meta = TranscriptMetadata("", datetime.now(), self._model_name, self._language)
        with LiveMarkdownWriter(self._config.output, meta) as writer:
            self._worker = worker = _TranscriptionWorker(
                self._factory, self._chunks, lambda c, r: self._handle_result(writer, c, r)
            )
            self._listener.model_loading()
            worker.start_and_wait_ready()
            segmenter = self._build_segmenter()
            interrupted = False
            try:
                self._record(segmenter)
            except KeyboardInterrupt:
                interrupted = True
            finally:
                self._source.stop()
                self._submit(segmenter.flush())
                self._submit_blocking(None)
                worker.join()
        if interrupted:
            raise KeyboardInterrupt

    def _record(self, segmenter: ChunkSegmenter) -> None:
        """Feed microphone blocks to the segmenter until the source ends or ``stop()`` is called."""
        self._source.start()
        self._emit("Recording... (press Ctrl+C to stop)")
        self._listener.recording_started()
        for block in self._source.blocks():
            self._listener.level(rms_level(block))
            self._submit(segmenter.feed(block))
            if self._stop_requested.is_set():
                break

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
                    raise TranscriptionError("The transcription worker stopped unexpectedly.") from None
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
