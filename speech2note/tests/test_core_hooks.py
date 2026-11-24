"""Hooks the GUI relies on: batch listener/cancel, live listener/stop, device listing."""
from __future__ import annotations

import sys
import threading
import types
from pathlib import Path
from typing import List

import numpy as np
import pytest

from speech2note.batch import CANCELLED_MESSAGE, BatchListener, BatchTranscriber, FileResult
from speech2note.config import BatchConfig, LiveConfig
from speech2note.devices import InputDevice, list_input_devices
from speech2note.engine import Segment
from speech2note.exceptions import AudioDeviceError, DependencyMissingError
from speech2note.live import LiveListener, LiveSession

NO_PROBE = lambda path: None  # noqa: E731  (fake files need no decoding)


class RecordingBatchListener(BatchListener):
    def __init__(self) -> None:
        self.events: List[tuple] = []
        self._lock = threading.Lock()

    def model_loading(self, worker: str) -> None:
        with self._lock:
            self.events.append(("loading", worker))

    def file_started(self, path: Path, worker: str) -> None:
        with self._lock:
            self.events.append(("started", path.name, worker))

    def file_finished(self, result: FileResult) -> None:
        with self._lock:
            self.events.append(("finished", result.path.name, result.ok))


def _files(tmp_path: Path, count: int) -> List[Path]:
    files = [tmp_path / f"f{i}.wav" for i in range(count)]
    for file in files:
        file.write_bytes(b"x")
    return files


def _runner(tmp_path, factory, files, listener, workers=1) -> BatchTranscriber:
    config = BatchConfig(files, tmp_path / "out")
    return BatchTranscriber(factory, config, workers, "fake", probe_file=NO_PROBE, listener=listener)


def test_listener_receives_loading_started_and_finished_events(tmp_path, fake_factory):
    listener = RecordingBatchListener()
    files = _files(tmp_path, 2)

    _runner(tmp_path, fake_factory(), files, listener).run(files)

    kinds = [event[0] for event in listener.events]
    assert kinds.count("loading") == 1  # one model per worker thread
    assert kinds.count("started") == kinds.count("finished") == 2
    assert all(event[2].startswith("worker") for event in listener.events if event[0] == "started")


def test_failing_listener_does_not_break_the_batch(tmp_path, fake_factory):
    class Broken(BatchListener):
        def file_finished(self, result: FileResult) -> None:
            raise RuntimeError("boom")

    files = _files(tmp_path, 1)

    report = _runner(tmp_path, fake_factory(), files, Broken()).run(files)

    assert len(report.successes) == 1


def test_cancel_marks_unstarted_files_as_cancelled(tmp_path, fake_factory):
    files = _files(tmp_path, 3)
    holder: List[BatchTranscriber] = []

    class CancelAfterFirst(BatchListener):
        def file_finished(self, result: FileResult) -> None:
            holder[0].cancel()

    runner = _runner(tmp_path, fake_factory(), files, CancelAfterFirst())
    holder.append(runner)

    report = runner.run(files)

    assert [r.ok for r in report.results] == [True, False, False]
    assert len(report.cancelled) == 2 and not report.failures
    assert all(r.error == CANCELLED_MESSAGE and r.output_path is None for r in report.cancelled)



BLOCK = np.full(100, 0.5, dtype=np.float32)


class EndlessSource:
    def start(self) -> None: ...

    def stop(self) -> None: ...

    def blocks(self):
        while True:
            yield BLOCK


class RecordingLiveListener(LiveListener):
    def __init__(self) -> None:
        self.segments: List[Segment] = []
        self.levels: List[float] = []
        self.started = False

    def recording_started(self) -> None:
        self.started = True

    def level(self, rms: float) -> None:
        self.levels.append(rms)

    def segment(self, segment: Segment) -> None:
        self.segments.append(segment)


def test_stop_from_another_thread_ends_run_normally_and_flushes(tmp_path, fake_factory):
    listener = RecordingLiveListener()
    config = LiveConfig(output=tmp_path / "live.md", sample_rate=1000, min_speech_ms=200,
                        max_chunk_seconds=1e6)
    session = LiveSession(config, fake_factory(segments=[Segment(0.0, 1.0, "Hi")]), "fake",
                          source=EndlessSource(), emit=lambda _: None, listener=listener)
    timer = threading.Timer(0.2, session.stop)
    timer.start()

    session.run()  # must return without KeyboardInterrupt

    assert listener.started and listener.levels[0] == pytest.approx(0.5)
    assert [s.text for s in listener.segments] == ["Hi"]
    assert "Hi" in (tmp_path / "live.md").read_text(encoding="utf-8")



def _fake_sounddevice(monkeypatch, devices, default=1):
    module = types.ModuleType("sounddevice")
    module.PortAudioError = type("PortAudioError", (Exception,), {})
    module.query_devices = lambda: devices
    module.default = types.SimpleNamespace(device=(default, 0))
    monkeypatch.setitem(sys.modules, "sounddevice", module)


def test_list_input_devices_filters_outputs_and_flags_default(monkeypatch):
    _fake_sounddevice(monkeypatch, [
        {"name": "Speakers", "max_input_channels": 0},
        {"name": "Mic A", "max_input_channels": 1},
        {"name": "Mic B", "max_input_channels": 2},
    ])

    assert list_input_devices() == [InputDevice(1, "Mic A", True), InputDevice(2, "Mic B", False)]


def test_list_input_devices_without_sounddevice_raises_dependency_error(monkeypatch):
    monkeypatch.setitem(sys.modules, "sounddevice", None)

    with pytest.raises(DependencyMissingError, match="pip install speech2note"):
        list_input_devices()


def test_list_input_devices_wraps_portaudio_errors(monkeypatch):
    _fake_sounddevice(monkeypatch, [])
    module = sys.modules["sounddevice"]

    def failing():
        raise module.PortAudioError("no host api")

    module.query_devices = failing

    with pytest.raises(AudioDeviceError):
        list_input_devices()
