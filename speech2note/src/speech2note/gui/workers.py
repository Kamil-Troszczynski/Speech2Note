"""Bridges between the core's thread-based API and Qt signals.

Core callbacks arrive on worker threads. Each job re-emits them as Qt signals,
which Qt delivers to GUI-thread slots through queued connections.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Sequence

from PySide6.QtCore import QThread, Signal

from speech2note.batch import BatchListener, BatchTranscriber, FileResult
from speech2note.config import BatchConfig, LiveConfig
from speech2note.diarization import DiarizerFactory
from speech2note.engine import Segment, TranscriberFactory
from speech2note.exceptions import Speech2NoteError
from speech2note.live import AudioSource, LiveListener, LiveSession


def describe_exception(exc: BaseException) -> str:
    """Message shown to the user for an unexpected or expected error."""
    return str(exc) if isinstance(exc, Speech2NoteError) else f"{type(exc).__name__}: {exc}"


class _BatchSignals(BatchListener):
    def __init__(self, job: "BatchJob") -> None:
        self._job = job

    def model_loading(self, worker: str) -> None:
        self._job.model_loading.emit(worker)

    def file_started(self, path: Path, worker: str) -> None:
        self._job.file_started.emit(str(path), worker)

    def file_finished(self, result: FileResult) -> None:
        self._job.file_finished.emit(result)


class BatchJob(QThread):
    """Runs a ``BatchTranscriber`` off the GUI thread."""

    model_loading = Signal(str)
    file_started = Signal(str, str)
    file_finished = Signal(object)
    completed = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        factory: TranscriberFactory,
        config: BatchConfig,
        files: Sequence[Path],
        workers: int,
        model_name: str,
        diarizer_factory: Optional[DiarizerFactory] = None,
    ) -> None:
        super().__init__()
        self._files = list(files)
        self._runner = BatchTranscriber(
            factory, config, workers, model_name, listener=_BatchSignals(self),
            diarizer_factory=diarizer_factory,
        )

    def cancel(self) -> None:
        """Skip files not yet started; files in progress finish."""
        self._runner.cancel()

    def run(self) -> None:
        try:
            self.completed.emit(self._runner.run(self._files))
        except Exception as exc:
            self.failed.emit(describe_exception(exc))


class _LiveSignals(LiveListener):
    def __init__(self, job: "LiveJob") -> None:
        self._job = job

    def model_loading(self) -> None:
        self._job.model_loading.emit()

    def recording_started(self) -> None:
        self._job.recording_started.emit()

    def level(self, rms: float) -> None:
        self._job.level.emit(rms)

    def segment(self, segment: Segment) -> None:
        self._job.segment.emit(segment)


class LiveJob(QThread):
    """Runs a ``LiveSession`` off the GUI thread."""

    model_loading = Signal()
    recording_started = Signal()
    level = Signal(float)
    segment = Signal(object)
    completed = Signal()
    failed = Signal(str)

    def __init__(
        self,
        config: LiveConfig,
        factory: TranscriberFactory,
        model_name: str,
        language: Optional[str],
        source: AudioSource,
    ) -> None:
        super().__init__()
        self._session = LiveSession(
            config, factory, model_name, language, source=source,
            emit=lambda _line: None, listener=_LiveSignals(self),
        )

    def stop(self) -> None:
        """Ask the session to finish; pending speech is still transcribed."""
        self._session.stop()

    def run(self) -> None:
        try:
            self._session.run()
            self.completed.emit()
        except Exception as exc:
            self.failed.emit(describe_exception(exc))
