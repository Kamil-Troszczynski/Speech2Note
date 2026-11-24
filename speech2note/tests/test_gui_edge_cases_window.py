"""Main window edge cases: closing with/without running work, settings round trips, System tab."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QByteArray  # noqa: E402
from PySide6.QtWidgets import QFormLayout, QPushButton  # noqa: E402

from speech2note.config import DEFAULT_MODEL  # noqa: E402
from speech2note.devices import InputDevice  # noqa: E402
from speech2note.gui.files_tab import CANCELLED, DONE, PROCESSING  # noqa: E402
from speech2note.hardware import HardwareInfo  # noqa: E402
from gui_support import SPEECH, Harness, file_statuses, wait_idle  # noqa: E402


@pytest.fixture
def harness(qtbot, tmp_path, monkeypatch, fake_factory):
    monkeypatch.chdir(tmp_path)
    h = Harness(tmp_path, fake_factory)
    yield h
    h.close_all()




def test_closing_while_idle_does_not_prompt_and_persists_settings(harness, tmp_path):
    win = harness.window()
    win.files_tab.workers_spin.setValue(3)
    win.files_tab.overwrite_check.setChecked(True)
    win.live_tab.output_edit.setText(str(tmp_path / "x.md"))

    assert win.close()

    assert harness.dialogs.of("confirm") == []
    stored = harness.settings()
    stored.sync()
    assert str(stored.value("files/workers")) == "3"
    assert str(stored.value("files/overwrite")).lower() == "true"
    assert str(stored.value("live/output")) == str(tmp_path / "x.md")


def test_close_during_batch_without_confirmation_is_ignored_and_job_keeps_running(harness, qtbot,
                                                                                 audio_factory):
    harness.configure_transcriber(delay=0.3)
    win = harness.window()
    win.files_tab.workers_spin.setValue(1)
    win.files_tab.add_paths([audio_factory.audio(f"f{i}.wav") for i in range(3)])
    win.files_tab.start()
    qtbot.waitUntil(lambda: file_statuses(win)[0].startswith(PROCESSING), timeout=10000)
    harness.dialogs.confirm_answer = False

    assert not win.close()

    assert len(harness.dialogs.of("confirm")) == 1
    assert win.isVisible()
    assert win.files_tab.is_busy()
    wait_idle(qtbot, win)
    assert file_statuses(win) == [DONE, DONE, DONE]


def test_close_during_batch_with_confirmation_cancels_and_joins_the_thread(harness, qtbot,
                                                                          audio_factory):
    harness.configure_transcriber(delay=0.3)
    win = harness.window()
    win.files_tab.workers_spin.setValue(1)
    win.files_tab.add_paths([audio_factory.audio(f"f{i}.wav") for i in range(4)])
    win.files_tab.start()
    qtbot.waitUntil(lambda: file_statuses(win)[0].startswith(PROCESSING), timeout=10000)
    job = win.files_tab._job
    harness.dialogs.confirm_answer = True

    assert win.close()

    assert len(harness.dialogs.of("confirm")) == 1
    assert job.isFinished()  # shutdown() waited for the worker thread
    assert not win.isVisible()
    qtbot.waitUntil(lambda: file_statuses(win)[1:] == [CANCELLED] * 3, timeout=10000)
    assert file_statuses(win)[0] == DONE  # the file in progress was allowed to finish


def test_closing_during_live_session_with_confirmation_stops_and_joins(harness, qtbot, tmp_path):
    harness.use_source(tail=SPEECH)
    win = harness.window()
    win.live_tab.output_edit.setText(str(tmp_path / "live.md"))
    win.live_tab.start()
    qtbot.waitUntil(lambda: win.live_tab.status_label.text() == "Recording…", timeout=10000)
    job = win.live_tab._job

    assert win.close()

    assert len(harness.dialogs.of("confirm")) == 1
    assert job.isFinished()
    assert (tmp_path / "live.md").read_text(encoding="utf-8").startswith("# Live transcript")


def test_closing_during_live_session_without_confirmation_keeps_recording(harness, qtbot, tmp_path):
    harness.use_source(tail=SPEECH)
    win = harness.window()
    win.live_tab.output_edit.setText(str(tmp_path / "live.md"))
    win.live_tab.start()
    qtbot.waitUntil(lambda: win.live_tab.status_label.text() == "Recording…", timeout=10000)
    harness.dialogs.confirm_answer = False

    assert not win.close()

    assert win.live_tab.is_busy()
    assert win.live_tab._job.isRunning()
    win.live_tab.stop()
    wait_idle(qtbot, win)




def test_settings_round_trip_through_a_new_window(harness, tmp_path):
    model_dir = tmp_path / "models" / "my-model"
    model_dir.mkdir(parents=True)
    harness.devices = [InputDevice(1, "Mic A", True), InputDevice(4, "Mic B", False)]
    store = harness.settings()
    first = harness.window(settings=store)
    ft, lt = first.files_tab, first.live_tab
    ft.choices.model = "medium"
    ft.choices.language = "pl"
    ft.workers_spin.setValue(3)
    ft.output_edit.setText(str(tmp_path / "custom"))
    ft.overwrite_check.setChecked(True)
    lt.choices.model = str(model_dir)
    lt.choices.language = "de"
    lt.output_edit.setText(str(tmp_path / "live.md"))
    lt.mic_combo.setCurrentIndex(lt.mic_combo.findText("Mic B"))
    first.close()
    store.sync()

    second = harness.window(settings=harness.settings())

    ft2, lt2 = second.files_tab, second.live_tab
    assert (ft2.choices.model, ft2.choices.language) == ("medium", "pl")
    assert ft2.workers_spin.value() == 3
    assert ft2.output_edit.text() == str(tmp_path / "custom")
    assert ft2.overwrite_check.isChecked()
    assert (lt2.choices.model, lt2.choices.language) == (str(model_dir), "de")
    assert lt2.output_edit.text() == str(tmp_path / "live.md")
    assert lt2.mic_combo.currentText() == "Mic B"


def test_fresh_profile_uses_defaults(harness):
    win = harness.window()

    current = win.files_tab.current_settings()
    assert (current.model, current.language, current.workers) == (DEFAULT_MODEL, None, None)
    assert current.output_dir == "notes" and not current.overwrite
    assert win.live_tab.choices.model == DEFAULT_MODEL
    assert win.live_tab.current_settings().output == ""


@pytest.mark.parametrize(
    "key, value, expected_workers",
    [
        ("files/workers", "abc", None),
        ("files/workers", -5, None),
        ("files/workers", 0, None),
        ("files/workers", 999, None),
        ("files/workers", "3.5", None),
        ("files/workers", 4, 4),
    ],
)
def test_out_of_range_worker_values_fall_back_to_auto(harness, key, value, expected_workers):
    stored = harness.settings()
    stored.setValue(key, value)
    stored.sync()

    win = harness.window(settings=harness.settings())

    assert win.files_tab.current_settings().workers == expected_workers


def test_corrupt_stored_values_fall_back_to_defaults_without_exceptions(harness):
    stored = harness.settings()
    stored.setValue("files/model", "nonexistent")
    stored.setValue("files/language", "xx")
    stored.setValue("files/overwrite", "maybe")
    stored.setValue("live/model", "")
    stored.setValue("live/language", "zz")
    stored.setValue("window/geometry", QByteArray(b"definitely not a geometry blob"))
    stored.sync()

    win = harness.window(settings=harness.settings())

    files = win.files_tab.current_settings()
    assert (files.model, files.language, files.overwrite) == (DEFAULT_MODEL, None, False)
    live = win.live_tab.current_settings()
    assert (live.model, live.language) == (DEFAULT_MODEL, None)


def test_microphone_that_is_no_longer_present_keeps_the_default_entry(harness):
    stored = harness.settings()
    stored.setValue("live/microphone", "Long gone headset")
    stored.sync()

    win = harness.window(settings=harness.settings())

    assert win.live_tab.mic_combo.currentText() == "System default"




def _system_rows(tab):
    form = tab._form
    rows = {}
    for row in range(form.rowCount()):
        label = form.itemAt(row, QFormLayout.ItemRole.LabelRole).widget().text()
        value = form.itemAt(row, QFormLayout.ItemRole.FieldRole).widget().text()
        rows[label] = value
    return rows


def test_system_tab_shows_cpu_only_defaults_from_fake_hardware(harness):
    harness.hardware = HardwareInfo(cpu_cores=4, ram_available_mb=8000)

    win = harness.window()

    rows = _system_rows(win.system_tab)
    assert rows["CPU cores:"] == "4"
    assert rows["CUDA GPUs:"] == "none"
    assert rows["Device:"] == "cpu"
    assert rows["Compute type:"] == "int8"
    assert rows["Workers (auto):"] == "1 (CPU threads per worker: 4)"


def test_system_tab_shows_gpu_settings_and_refresh_rereads_hardware(harness):
    harness.hardware = HardwareInfo(cpu_cores=4, ram_available_mb=8000)
    win = harness.window()
    harness.hardware = HardwareInfo(cpu_cores=8, ram_available_mb=16000,
                                    cuda_devices=1, gpu_free_mb=6000)
    assert _system_rows(win.system_tab)["Device:"] == "cpu"  # stale until refreshed

    refresh = [b for b in win.system_tab.findChildren(QPushButton) if b.text() == "Refresh"][0]
    refresh.click()

    rows = _system_rows(win.system_tab)
    assert rows["CUDA GPUs:"] == "1 (free memory: 6000 MB)"
    assert rows["Device:"] == "cuda"
    assert rows["Compute type:"] == "float16"
    assert len(rows) == 8  # (incl. speaker identification) refresh replaces the table instead of appending to it
