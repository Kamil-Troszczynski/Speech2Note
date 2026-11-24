"""GUI smoke tests with fake services (no model, no microphone, no modal dialogs)."""

from __future__ import annotations

from pathlib import Path
from typing import List, Tuple

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QSettings  # noqa: E402

from speech2note.devices import InputDevice  # noqa: E402
from speech2note.gui.files_tab import COL_STATUS, DONE  # noqa: E402
from speech2note.gui.main_window import MainWindow  # noqa: E402
from speech2note.gui.live_tab import level_to_percent  # noqa: E402
from speech2note.gui.services import Services  # noqa: E402
from speech2note.hardware import HardwareInfo  # noqa: E402


class RecordingDialogs:
    def __init__(self) -> None:
        self.messages: List[Tuple[str, str, str]] = []

    def error(self, title: str, message: str) -> None:
        self.messages.append(("error", title, message))

    def info(self, title: str, message: str) -> None:
        self.messages.append(("info", title, message))

    def confirm(self, title: str, message: str) -> bool:
        self.messages.append(("confirm", title, message))
        return True


@pytest.fixture
def dialogs() -> RecordingDialogs:
    return RecordingDialogs()


@pytest.fixture
def window(qtbot, tmp_path, fake_factory, dialogs):
    factory = fake_factory()
    services = Services(
        detect_hardware=lambda: HardwareInfo(cpu_cores=4, ram_available_mb=8000),
        make_factory=lambda _config: factory,
        list_devices=lambda: [InputDevice(0, "Test microphone", True)],
    )
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    win = MainWindow(services, settings, dialogs)
    qtbot.addWidget(win)
    win.files_tab.output_edit.setText(str(tmp_path / "out"))
    return win


def statuses(win: MainWindow) -> List[str]:
    table = win.files_tab.table
    return [table.item(row, COL_STATUS).text() for row in range(table.rowCount())]


def test_window_constructs_with_three_tabs(window):
    assert [window.tabs.tabText(i) for i in range(3)] == ["Files", "Live", "System"]
    assert window.live_tab.mic_combo.findText("Test microphone") >= 0


def test_adding_files_fills_the_table_without_duplicates(window, audio_factory):
    files = [audio_factory.audio("a.wav"), audio_factory.audio("b.wav")]

    window.files_tab.add_paths(files)
    window.files_tab.add_paths(files[:1])

    assert window.files_tab.table.rowCount() == 2
    assert statuses(window) == ["Queued", "Queued"]


def test_start_with_empty_list_shows_message(window, dialogs):
    window.files_tab.start()

    assert dialogs.messages and dialogs.messages[0][0] == "info"
    assert not window.files_tab.is_busy()


def test_batch_with_fake_transcriber_marks_rows_done(window, audio_factory, qtbot, tmp_path):
    window.files_tab.add_paths([audio_factory.audio("a.wav"), audio_factory.audio("b.flac")])

    window.files_tab.start()
    qtbot.waitUntil(lambda: not window.files_tab.is_busy(), timeout=15000)

    assert statuses(window) == [DONE, DONE]
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["a.md", "b.md"]
    assert window.files_tab.progress.value() == 2


def test_corrupt_stored_settings_fall_back_to_defaults(qtbot, tmp_path, dialogs):
    settings = QSettings(str(tmp_path / "bad.ini"), QSettings.Format.IniFormat)
    settings.setValue("files/model", "not-a-model")
    settings.setValue("files/workers", "many")
    settings.setValue("files/language", "zz")

    win = MainWindow(Services(), settings, dialogs)
    qtbot.addWidget(win)

    current = win.files_tab.current_settings()
    assert (current.model, current.workers, current.language) == ("small", None, None)


@pytest.mark.parametrize("rms, expected", [(0.0, 0), (0.125, 50), (5.0, 100)])
def test_level_meter_mapping(rms, expected):
    assert level_to_percent(rms) == expected
