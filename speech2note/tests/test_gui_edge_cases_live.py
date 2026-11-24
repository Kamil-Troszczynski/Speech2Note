"""Edge cases of the Live tab: device lookup, microphone sessions, stop/restart, failures."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from speech2note.devices import MISSING_PORTAUDIO_MESSAGE, InputDevice  # noqa: E402
from speech2note.engine import Segment  # noqa: E402
from speech2note.exceptions import AudioDeviceError, DependencyMissingError  # noqa: E402
from speech2note.gui.live_tab import DEFAULT_DEVICE_LABEL, LiveTab  # noqa: E402
from gui_support import SILENCE, SPEECH, Harness  # noqa: E402

DIALOG_TITLE = "Live transcription failed"


@pytest.fixture
def harness(qtbot, tmp_path, monkeypatch, fake_factory):
    monkeypatch.chdir(tmp_path)
    h = Harness(tmp_path, fake_factory)
    yield h
    h.close_all()


@pytest.fixture
def window(harness):
    return harness.window()


def _live_output(window, tmp_path, name="live.md"):
    window.live_tab.output_edit.setText(str(tmp_path / name))
    return tmp_path / name


def _wait_recording(qtbot, window):
    qtbot.waitUntil(lambda: window.live_tab.status_label.text() == "Recording…", timeout=10000)


def _wait_idle(qtbot, window):
    qtbot.waitUntil(lambda: not window.live_tab.is_busy(), timeout=15000)


def _device_names(window):
    combo = window.live_tab.mic_combo
    return [combo.itemText(i) for i in range(combo.count())]




def test_missing_sounddevice_shows_friendly_message_and_disables_start(harness):
    harness.device_error = DependencyMissingError(MISSING_PORTAUDIO_MESSAGE)

    window = harness.window()

    assert window.live_tab.status_label.text() == MISSING_PORTAUDIO_MESSAGE
    assert not window.live_tab.start_button.isEnabled()
    assert not window.live_tab.mic_combo.isEnabled()


def test_audio_device_error_from_lister_is_shown_and_start_stays_disabled(harness):
    harness.device_error = AudioDeviceError("Cannot query audio devices (host API gone).")

    window = harness.window()

    assert "host API gone" in window.live_tab.status_label.text()
    assert not window.live_tab.start_button.isEnabled()


def test_refresh_recovers_when_the_microphone_comes_back(harness):
    harness.device_error = AudioDeviceError("unplugged")
    window = harness.window()
    harness.device_error = None
    harness.devices = [InputDevice(2, "USB headset", False)]

    window.live_tab.refresh_button.click()

    assert window.live_tab.start_button.isEnabled()
    assert window.live_tab.mic_combo.isEnabled()
    assert _device_names(window) == [DEFAULT_DEVICE_LABEL, "USB headset"]


def test_empty_device_list_reports_no_microphone_and_disables_start(harness):
    harness.devices = []

    window = harness.window()

    assert window.live_tab.status_label.text() == "No microphone was found."
    assert not window.live_tab.start_button.isEnabled()


def test_system_default_is_first_entry_and_selected_by_default(harness):
    harness.devices = [InputDevice(3, "Mic A", False), InputDevice(5, "Mic B", True)]

    window = harness.window()

    assert _device_names(window) == [DEFAULT_DEVICE_LABEL, "Mic A", "Mic B"]
    assert window.live_tab.mic_combo.currentText() == DEFAULT_DEVICE_LABEL
    assert window.live_tab.mic_combo.currentData() is None


def test_start_is_refused_when_no_microphone_is_available(harness, tmp_path):
    harness.device_error = DependencyMissingError(MISSING_PORTAUDIO_MESSAGE)
    window = harness.window()
    _live_output(window, tmp_path)

    window.live_tab.start()

    assert harness.source_calls == []
    assert not window.live_tab.is_busy()




def test_speech_appears_in_transcript_and_meter_moves_and_note_is_written(harness, window, qtbot, tmp_path):
    harness.configure_transcriber(segments=[Segment(0.0, 1.0, "Dzień dobry.")])
    harness.use_source(script=[SPEECH] * 10 + [SILENCE] * 10, tail=SILENCE)
    levels = []
    window.live_tab.level_bar.valueChanged.connect(levels.append)
    note = _live_output(window, tmp_path)

    window.live_tab.start()
    qtbot.waitUntil(lambda: "Dzień dobry." in window.live_tab.transcript.toPlainText(), timeout=15000)
    window.live_tab.stop()
    _wait_idle(qtbot, window)

    assert 100 in levels  # speech blocks (RMS 0.5) hit full scale
    assert window.live_tab.level_bar.value() == 0
    text = note.read_text(encoding="utf-8")
    assert text.startswith("# Live transcript")
    assert "Dzień dobry." in text
    assert harness.dialogs.events == []


def test_stop_flushes_the_pending_speech_chunk(harness, window, qtbot, tmp_path):
    harness.use_source(tail=SPEECH)  # speech never pauses, so only the flush can emit a chunk
    note = _live_output(window, tmp_path)

    window.live_tab.start()
    _wait_recording(qtbot, window)
    qtbot.waitUntil(lambda: window.live_tab.level_bar.value() == 100, timeout=10000)
    assert "Test." not in window.live_tab.transcript.toPlainText()
    window.live_tab.stop()
    _wait_idle(qtbot, window)

    assert "Test." in window.live_tab.transcript.toPlainText()
    assert "Test." in note.read_text(encoding="utf-8")
    assert window.live_tab.status_label.text().startswith("Stopped. Note saved to:")


def test_stop_twice_is_safe(harness, window, qtbot, tmp_path):
    harness.use_source(tail=SPEECH)
    note = _live_output(window, tmp_path)

    window.live_tab.start()
    _wait_recording(qtbot, window)
    window.live_tab.stop()
    window.live_tab.stop()
    _wait_idle(qtbot, window)

    assert harness.dialogs.events == []
    assert note.read_text(encoding="utf-8").startswith("# Live transcript")


def test_start_again_after_stop_writes_a_new_file_and_keeps_the_previous_one(harness, window, qtbot, tmp_path):
    harness.use_source(tail=SPEECH)
    first = _live_output(window, tmp_path)
    window.live_tab.start()
    _wait_recording(qtbot, window)
    window.live_tab.stop()
    _wait_idle(qtbot, window)
    first_text = first.read_text(encoding="utf-8")

    window.live_tab.start()
    _wait_recording(qtbot, window)
    window.live_tab.stop()
    _wait_idle(qtbot, window)

    second = tmp_path / "live_1.md"
    assert second.is_file()
    assert first.read_text(encoding="utf-8") == first_text
    assert second.read_text(encoding="utf-8").startswith("# Live transcript")
    assert "live_1.md" in window.live_tab.status_label.text()


def test_existing_output_file_is_never_truncated(harness, window, qtbot, tmp_path):
    existing = tmp_path / "live.md"
    existing.write_text("precious notes\n", encoding="utf-8")
    harness.use_source(tail=SPEECH)
    _live_output(window, tmp_path)

    window.live_tab.start()
    _wait_recording(qtbot, window)
    window.live_tab.stop()
    _wait_idle(qtbot, window)

    assert existing.read_text(encoding="utf-8") == "precious notes\n"
    assert (tmp_path / "live_1.md").is_file()


def test_busy_session_locks_settings_and_toggles_buttons(harness, window, qtbot, tmp_path):
    harness.use_source(tail=SPEECH)
    _live_output(window, tmp_path)
    tab = window.live_tab

    tab.start()
    _wait_recording(qtbot, window)

    assert not tab.start_button.isEnabled()
    assert tab.stop_button.isEnabled()
    assert not tab.settings_widget.isEnabled()
    tab.start()  # a second start while running must not create another session
    assert len(harness.source_calls) == 1

    tab.stop()
    _wait_idle(qtbot, window)

    assert tab.start_button.isEnabled()
    assert not tab.stop_button.isEnabled()
    assert tab.settings_widget.isEnabled()


def test_segments_are_emitted_on_the_gui_thread(harness, window, qtbot, tmp_path, monkeypatch):
    import threading

    seen = []
    original = LiveTab._on_segment

    def recording(self, segment):
        seen.append(threading.current_thread().name)
        original(self, segment)

    monkeypatch.setattr(LiveTab, "_on_segment", recording)
    harness.use_source(script=[SPEECH] * 10 + [SILENCE] * 10, tail=SILENCE)
    _live_output(window, tmp_path)

    window.live_tab.start()
    qtbot.waitUntil(lambda: bool(seen), timeout=15000)
    window.live_tab.stop()
    _wait_idle(qtbot, window)

    assert seen and set(seen) == {"MainThread"}




def test_model_load_failure_shows_error_and_returns_to_idle(harness, window, qtbot, tmp_path):
    def broken_factory():
        raise RuntimeError("model exploded")

    harness.transcriber_factory = broken_factory
    _live_output(window, tmp_path)

    window.live_tab.start()
    _wait_idle(qtbot, window)

    [(title, message)] = harness.dialogs.of("error")
    assert title == DIALOG_TITLE
    assert "model exploded" in message
    assert window.live_tab.start_button.isEnabled()
    assert window.live_tab.status_label.text() == "Live transcription failed."


def test_microphone_that_cannot_open_shows_error_and_returns_to_idle(harness, window, qtbot,
                                                                     tmp_path):
    harness.use_source(start_error=AudioDeviceError("Cannot open the microphone."))
    _live_output(window, tmp_path)

    window.live_tab.start()
    _wait_idle(qtbot, window)

    [(title, message)] = harness.dialogs.of("error")
    assert title == DIALOG_TITLE
    assert "Cannot open the microphone." in message
    assert window.live_tab.start_button.isEnabled()
    assert not window.live_tab.stop_button.isEnabled()


def test_output_path_below_a_regular_file_reports_error(harness, window, qtbot, tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("file, not folder")
    _live_output(window, tmp_path, name="blocker/live.md")
    harness.use_source(tail=SPEECH)

    window.live_tab.start()
    _wait_idle(qtbot, window)

    [(title, message)] = harness.dialogs.of("error")
    assert title == DIALOG_TITLE
    assert "Cannot create output directory" in message
    assert blocker.read_text() == "file, not folder"


def test_window_opens_without_a_sound_server_and_disables_live(harness, monkeypatch):
    """Headless CI: sounddevice raises PortAudioError while being imported; the window must still open."""
    import sys

    from speech2note.devices import list_input_devices

    class PortAudioError(Exception):
        pass

    class NoSoundServer:
        def find_spec(self, name, path=None, target=None):
            if name == "sounddevice":
                raise PortAudioError("PulseAudio_Initialize: Can't connect to server")
            return None

    monkeypatch.delitem(sys.modules, "sounddevice", raising=False)
    monkeypatch.setattr(sys, "meta_path", [NoSoundServer(), *sys.meta_path])
    monkeypatch.setattr(harness, "_list_devices", list_input_devices)

    win = harness.window()

    assert not win.live_tab.start_button.isEnabled()
    assert "Can't connect to server" in win.live_tab.status_label.text()
