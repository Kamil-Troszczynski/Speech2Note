"""Shared fakes for the GUI edge-case tests.

Everything the GUI touches from the outside world is injected here: hardware,
device listing, transcriber factory, audio source, path opener, dialogs and
settings. Nothing loads a model, opens a microphone, shows a modal box or writes
the user's real QSettings. Tests run with the working directory set to tmp_path.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Callable, List, Optional, Sequence, Tuple

import numpy as np
from PySide6.QtCore import QSettings

from speech2note.devices import InputDevice
from speech2note.gui.files_tab import COL_DETAIL, COL_FILE, COL_STATUS
from speech2note.gui.main_window import MainWindow
from speech2note.gui.services import Services
from speech2note.hardware import HardwareInfo

BLOCK_SAMPLES = 1600  # 100 ms at 16 kHz, the live capture block size
SPEECH = np.full(BLOCK_SAMPLES, 0.5, dtype=np.float32)  # RMS 0.5 -> meter at 100 %
SILENCE = np.zeros(BLOCK_SAMPLES, dtype=np.float32)


class FakeDialogs:
    def __init__(self, confirm_answer: bool = True) -> None:
        self.confirm_answer = confirm_answer
        self.events: List[Tuple[str, str, str]] = []

    def error(self, title: str, message: str) -> None:
        self.events.append(("error", title, message))

    def info(self, title: str, message: str) -> None:
        self.events.append(("info", title, message))

    def confirm(self, title: str, message: str) -> bool:
        self.events.append(("confirm", title, message))
        return self.confirm_answer

    def of(self, kind: str) -> List[Tuple[str, str]]:
        return [(title, message) for k, title, message in self.events if k == kind]


class ScriptedSource:
    def __init__(self, script: Sequence[np.ndarray] = (), tail: Optional[np.ndarray] = None, 
                 start_error: Optional[BaseException] = None, pace: float = 0.01) -> None:
        self.script = list(script)
        self.tail = tail
        self.start_error = start_error
        self.pace = pace
        self.started = False
        self.stopped = False
        self._stop = threading.Event()

    def start(self) -> None:
        if self.start_error is not None:
            raise self.start_error
        self.started = True

    def stop(self) -> None:
        self.stopped = True
        self._stop.set()

    def blocks(self):
        yield from self.script
        while self.tail is not None and not self._stop.is_set():
            time.sleep(self.pace)
            yield self.tail


class Harness:
    def __init__(self, tmp_path: Path, transcriber_factory_cls: Callable[..., Any]) -> None:
        self.tmp = tmp_path
        self.dialogs = FakeDialogs()
        self.opened: List[Path] = []
        self.hardware = HardwareInfo(cpu_cores=4, ram_available_mb=8000)
        self.devices: List[InputDevice] = [InputDevice(0, "Test microphone", True)]
        self.device_error: Optional[BaseException] = None
        self._factory_cls = transcriber_factory_cls
        self.transcriber_factory: Callable[[], Any] = transcriber_factory_cls()
        self.make_factory_calls: List[Any] = []
        self.source_factory: Callable[[], Any] = ScriptedSource
        self.source_calls: List[Tuple[int, Optional[int]]] = []
        self.sources: List[Any] = []
        self.settings_file = tmp_path / "settings.ini"
        self._windows: List[MainWindow] = []

    def configure_transcriber(self, **kwargs: Any) -> None:
        """Replace the transcriber factory (kwargs go to ``FakeTranscriber``)."""
        self.transcriber_factory = self._factory_cls(**kwargs)

    def use_source(self, **kwargs: Any) -> None:
        """Make every microphone request return a ``ScriptedSource(**kwargs)``."""
        self.source_factory = lambda: ScriptedSource(**kwargs)

    def services(self) -> Services:
        return Services(
            detect_hardware=lambda: self.hardware,
            make_factory=self._make_factory,
            list_devices=self._list_devices,
            make_source=self._make_source,
            open_path=self.opened.append,
        )

    def _make_factory(self, config: Any) -> Callable[[], Any]:
        self.make_factory_calls.append(config)
        return self.transcriber_factory

    def _list_devices(self) -> List[InputDevice]:
        if self.device_error is not None:
            raise self.device_error
        return list(self.devices)

    def _make_source(self, rate: int, device: Optional[int]) -> Any:
        self.source_calls.append((rate, device))
        source = self.source_factory()
        self.sources.append(source)
        return source

    def settings(self, path: Optional[Path] = None) -> QSettings:
        return QSettings(str(path or self.settings_file), QSettings.Format.IniFormat)

    def window(self, settings: Optional[QSettings] = None) -> MainWindow:
        win = MainWindow(self.services(), settings or self.settings(), self.dialogs)
        self._windows.append(win)
        win.show()
        return win

    def close_all(self) -> None:
        self.dialogs.confirm_answer = True
        for win in self._windows:
            win.close()
            win.files_tab.shutdown()
            win.live_tab.shutdown()

            


def wait_idle(qtbot, win: MainWindow, timeout: int = 15000) -> None:
    qtbot.waitUntil(lambda: not win.files_tab.is_busy() and not win.live_tab.is_busy(),
                    timeout=timeout)


def file_names(win: MainWindow) -> List[str]:
    table = win.files_tab.table
    return [table.item(row, COL_FILE).text() for row in range(table.rowCount())]


def file_statuses(win: MainWindow) -> List[str]:
    table = win.files_tab.table
    return [table.item(row, COL_STATUS).text() for row in range(table.rowCount())]


def file_details(win: MainWindow) -> List[str]:
    table = win.files_tab.table
    return [table.item(row, COL_DETAIL).text() for row in range(table.rowCount())]
