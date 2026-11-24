"""GUI: per-row language combo, mixed-language and speaker options reaching the core."""

from __future__ import annotations

from dataclasses import replace

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from speech2note.engine import Segment, Word  # noqa: E402
from speech2note.diarization import SpeakerTurn  # noqa: E402
from speech2note.gui.files_tab import COL_LANGUAGE  # noqa: E402
from speech2note.gui.main_window import MainWindow  # noqa: E402
from gui_support import Harness, file_names, file_statuses, wait_idle  # noqa: E402


@pytest.fixture
def harness(qtbot, tmp_path, monkeypatch, fake_factory):
    monkeypatch.chdir(tmp_path)
    h = Harness(tmp_path, fake_factory)
    yield h
    h.close_all()


def _combo(window, row):
    return window.files_tab.table.cellWidget(row, COL_LANGUAGE)


def test_new_rows_default_to_the_global_language_and_keep_their_own_value(harness, audio_factory):
    window = harness.window()
    window.files_tab.choices.language = "de"
    window.files_tab.add_paths([audio_factory.audio("a.wav"), audio_factory.audio("b.wav")])
    _combo(window, 1).setCurrentIndex(_combo(window, 1).findData("pl"))

    window.files_tab.table.selectRow(0)
    window.files_tab._remove_selected()
    window.files_tab.add_paths([audio_factory.audio("c.wav")])

    assert file_names(window) == ["b.wav", "c.wav"]
    assert [_combo(window, row).currentData() for row in range(2)] == ["pl", "de"]


def test_row_languages_and_options_reach_the_transcriber(harness, audio_factory, qtbot, tmp_path):
    window = harness.window()
    window.files_tab.output_edit.setText(str(tmp_path / "out"))
    window.files_tab.add_paths([audio_factory.audio("a.wav"), audio_factory.audio("b.wav")])
    _combo(window, 0).setCurrentIndex(_combo(window, 0).findData("pl"))
    window.files_tab.multilingual_check.setChecked(True)

    window.files_tab.start()
    assert not _combo(window, 0).isEnabled()  # locked while running
    wait_idle(qtbot, window)

    options = [o for inst in harness.transcriber_factory.instances for o in inst.options]
    assert sorted((str(o.language), o.multilingual) for o in options) == [("None", True), ("pl", True)]
    assert _combo(window, 0).isEnabled()


def test_identify_speakers_builds_a_dialogue(harness, audio_factory, qtbot, tmp_path):
    class Diarizer:
        def diarize(self, audio, sample_rate=16000):
            return [SpeakerTurn(0.0, 1.0, 0), SpeakerTurn(1.0, 2.0, 1)]

    harness.configure_transcriber(segments=[
        Segment(0.0, 2.0, "Hi there", words=(Word(" Hi", 0.0, 1.0), Word(" there", 1.0, 2.0)))])
    requested = []
    services = replace(
        harness.services(), check_speakers=lambda: None,
        make_diarizer=lambda n: requested.append(n) or (lambda: Diarizer()),
    )
    window = MainWindow(services, harness.settings(), harness.dialogs)
    harness._windows.append(window)
    window.files_tab.output_edit.setText(str(tmp_path / "out"))
    window.files_tab.add_paths([audio_factory.audio("a.wav")])
    window.files_tab.speakers_check.setChecked(True)
    window.files_tab.speakers_spin.setValue(2)

    window.files_tab.start()
    wait_idle(qtbot, window)

    assert file_statuses(window) == ["Done"] and requested == [2]
    assert "Speaker 2:" in (tmp_path / "out" / "a.md").read_text(encoding="utf-8")


def test_speaker_settings_are_persisted_and_the_spin_needs_the_checkbox(harness):
    window = harness.window()
    window.files_tab.speakers_check.setChecked(True)
    window.files_tab.speakers_spin.setValue(3)
    window.close()

    restored = harness.window()

    settings = restored.files_tab.current_settings()
    assert settings.speakers and settings.num_speakers == 3
    restored.files_tab.speakers_check.setChecked(False)
    assert restored.files_tab.current_settings().num_speakers is None


def test_invalid_candidate_languages_show_an_error_and_valid_ones_persist(harness, audio_factory):
    window = harness.window()
    window.files_tab.add_paths([audio_factory.audio("a.wav")])
    window.files_tab.languages_edit.setText("en, xx")

    window.files_tab.start()

    assert harness.dialogs.of("error") and not window.files_tab.is_busy()
    window.files_tab.languages_edit.setText("en, pl")
    window.close()
    assert harness.window().files_tab.languages_edit.text() == "en, pl"
