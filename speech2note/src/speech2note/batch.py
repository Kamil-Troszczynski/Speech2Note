"""Parallel batch transcription of files into Markdown transcripts."""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Callable, List, Optional, Sequence, TypeVar

from speech2note.audio import load_audio, probe
from speech2note.config import BatchConfig
from speech2note.diarization import Diarizer, DiarizerFactory
from speech2note.engine import TranscribeOptions, Transcriber, TranscriberFactory
from speech2note.exceptions import ConfigError, Speech2NoteError
from speech2note.output import OutputPathAllocator, ensure_output_dir, write_markdown_atomic
from speech2note.rendering import TranscriptMetadata, render_markdown
from speech2note.speakers import assign_speakers
from speech2note.transcript import TranscriptionResult

logger = logging.getLogger(__name__)

Probe = Callable[[Path], object]
T = TypeVar("T")


CANCELLED_MESSAGE = "Cancelled"


class BatchListener:
    """Receives progress events of a batch run; the defaults ignore everything.

    Methods are called from worker threads, concurrently: implementations must be
    thread-safe. Exceptions raised by a listener are logged and otherwise ignored.
    """

    def model_loading(self, worker: str) -> None:
        """``worker`` starts loading its model (may download it on first use)."""

    def file_started(self, path: Path, worker: str) -> None:
        """``worker`` begins processing ``path``."""

    def file_finished(self, result: "FileResult") -> None:
        """A file finished, failed or was cancelled before it started."""


@dataclass(frozen=True)
class FileResult:
    """Outcome of processing a single input file."""

    path: Path
    output_path: Optional[Path]
    error: Optional[str]
    elapsed: float
    cancelled: bool = False

    @property
    def ok(self) -> bool:
        return self.error is None


@dataclass(frozen=True)
class BatchReport:
    """Results for all files, in input order."""

    results: List[FileResult]

    @property
    def successes(self) -> List[FileResult]:
        return [r for r in self.results if r.ok]

    @property
    def failures(self) -> List[FileResult]:
        """Files that failed (cancelled files are reported separately)."""
        return [r for r in self.results if not r.ok and not r.cancelled]

    @property
    def cancelled(self) -> List[FileResult]:
        return [r for r in self.results if r.cancelled]


class BatchTranscriber:
    """Runs transcription on a thread pool; every worker thread owns one transcriber.

    On KeyboardInterrupt pending files are cancelled; files already being
    transcribed finish their current file before their thread exits, because a
    running transcription cannot be interrupted safely. ``cancel()`` (callable from
    any thread) does the same cooperatively: files not yet started are reported as
    cancelled. An instance is meant for a single ``run``.
    """

    def __init__(
        self,
        factory: TranscriberFactory,
        config: BatchConfig,
        workers: int,
        model_name: str,
        probe_file: Probe = probe,
        listener: Optional[BatchListener] = None,
        diarizer_factory: Optional[DiarizerFactory] = None,
    ) -> None:
        self._factory = factory
        self._config = config
        self._workers = workers
        self._model_name = model_name
        self._probe = probe_file
        if config.speakers and diarizer_factory is None:
            raise ConfigError("Speaker identification needs a diarizer factory.")
        self._diarizer_factory = diarizer_factory if config.speakers else None
        self._listener = listener or BatchListener()
        self._cancelled = threading.Event()
        self._local = threading.local()

    def cancel(self) -> None:
        """Skip all files that have not started yet; running files finish."""
        self._cancelled.set()

    def run(self, files: Sequence[Path]) -> BatchReport:
        """Transcribe ``files`` and return a report; one failure never stops the others."""
        ensure_output_dir(self._config.output_dir)
        allocator = OutputPathAllocator(self._config.output_dir, self._config.overwrite)
        outputs = [allocator.reserve(file) for file in files]
        executor = ThreadPoolExecutor(max_workers=self._workers, thread_name_prefix="worker")
        try:
            futures = [executor.submit(self._process, f, o) for f, o in zip(files, outputs)]
            results = [future.result() for future in futures]
        except KeyboardInterrupt:
            executor.shutdown(wait=False, cancel_futures=True)
            raise
        executor.shutdown()
        return BatchReport(results)

    def _process(self, path: Path, output_path: Path) -> FileResult:
        if self._cancelled.is_set():
            return self._finish(FileResult(path, None, CANCELLED_MESSAGE, 0.0, cancelled=True))
        worker = threading.current_thread().name
        logger.info("[%s] Started: %s", worker, path.name)
        self._notify(self._listener.file_started, path, worker)
        started = time.monotonic()
        error = self._transcribe_to_file(path, output_path)
        elapsed = time.monotonic() - started
        if error is None:
            logger.info("[%s] Done: %s (%.1f s)", worker, path.name, elapsed)
        else:
            logger.error("[%s] Failed: %s: %s", worker, path.name, error)
        return self._finish(FileResult(path, None if error else output_path, error, elapsed))

    def _transcribe_to_file(self, path: Path, output_path: Path) -> Optional[str]:
        """Probe, transcribe and write one file; return the error message, or None on success."""
        try:
            self._probe(path)
            result = self._transcribe(path)
            meta = TranscriptMetadata.from_result(path.name, result, self._model_name, datetime.now())
            write_markdown_atomic(output_path, render_markdown(result, meta))
        except Exception as exc:
            logger.debug("Failed to process %s", path, exc_info=True)
            return _describe_error(exc)
        return None

    def _transcribe(self, path: Path) -> TranscriptionResult:
        """Transcribe ``path`` with its own language, adding speaker labels if requested."""
        options = TranscribeOptions(
            language=self._config.file_languages.get(path),
            multilingual=self._config.mixed_languages,
            languages=tuple(self._config.languages),
            word_timestamps=self._diarizer_factory is not None,
        )
        if self._diarizer_factory is None:
            return self._transcriber().transcribe(path, options)
        audio = load_audio(path)  # decoded once and shared by Whisper and the diarizer
        result = self._transcriber().transcribe(audio, options)
        turns = self._diarizer().diarize(audio)
        if not turns:
            logger.warning("No speech turns found by the diarizer in %s; speakers are not labelled.", path.name)
        return replace(result, segments=assign_speakers(result.segments, turns))

    def _finish(self, result: FileResult) -> FileResult:
        self._notify(self._listener.file_finished, result)
        return result

    @staticmethod
    def _notify(callback: Callable[..., None], *args: object) -> None:
        try:
            callback(*args)
        except Exception:
            logger.exception("Batch listener raised an exception (ignored).")

    def _transcriber(self) -> Transcriber:
        """Return this thread's transcriber, creating it on first use."""
        return self._thread_resource("transcriber", self._load_transcriber)

    def _diarizer(self) -> Diarizer:
        """Return this thread's diarizer, creating it on first use."""
        return self._thread_resource("diarizer", self._load_diarizer)

    def _thread_resource(self, name: str, load: Callable[[], T]) -> T:
        """Models are not thread-safe, so every worker thread keeps its own instance."""
        resource: Optional[T] = getattr(self._local, name, None)
        if resource is None:
            resource = load()
            setattr(self._local, name, resource)
        return resource

    def _load_transcriber(self) -> Transcriber:
        worker = threading.current_thread().name
        logger.info("[%s] Loading model %s...", worker, self._model_name)
        self._notify(self._listener.model_loading, worker)
        return self._factory()

    def _load_diarizer(self) -> Diarizer:
        if self._diarizer_factory is None:
            raise ConfigError("Speaker identification needs a diarizer factory.")
        logger.info("[%s] Loading speaker models...", threading.current_thread().name)
        return self._diarizer_factory()


def _describe_error(exc: Exception) -> str:
    if isinstance(exc, Speech2NoteError):
        return str(exc)
    return f"{type(exc).__name__}: {exc}"
