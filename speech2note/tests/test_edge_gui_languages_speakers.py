"""GUI edge cases for per-row languages, candidate languages and speaker identification.

Complements test_gui_languages_speakers.py. Everything external is faked through the
Harness in gui_support.py and by replacing Services fields; no model, no sherpa-onnx,
no microphone, no modal dialogs.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import List, Optional

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtWidgets import QCheckBox, QSpinBox  # noqa: E402

from speech2note.diarization import SpeakerTurn  # noqa: E402
from speech2note.engine import Segment, Word  # noqa: E402
from speech2note.exceptions import DependencyMissingError, DiarizationError, ModelDownloadError  # noqa: E402
from speech2note.gui.files_tab import COL_LANGUAGE, FAILED  # noqa: E402
from speech2note.gui.main_window import MainWindow  # noqa: E402
from gui_support import (  # noqa: E402
    Harness,
    file_details,
    file_names,
    file_statuses,
    wait_idle,
)


@pytest.fixture
def harness(qtbot, tmp_path, monkeypatch, fake_factory):
    monkeypatch.chdir(tmp_path)  # the default output folder "notes" lands in tmp_path
    h = Harness(tmp_path, fake_factory)
    yield h
    h.close_all()


def _window(harness, **service_overrides):
    """A window whose services are the harness fakes plus the given replacements."""
    services = replace(harness.services(), **service_overrides)
    window = MainWindow(services, harness.settings(), harness.dialogs)
    harness._windows.append(window)
    window.show()
    window.files_tab.output_edit.setText(str(harness.tmp / "out"))
    return window


def _combo(window, row):
    return window.files_tab.table.cellWidget(row, COL_LANGUAGE)


def _set_row_language(window, row, code):
    combo = _combo(window, row)
    combo.setCurrentIndex(combo.findData(code))


def _row_languages(window):
    return [_combo(window, row).currentData() for row in range(window.files_tab.table.rowCount())]


def _options_by_name(harness):
    return {
        call.name: options
        for instance in harness.transcriber_factory.instances
        for call, options in zip(instance.calls, instance.options)
    }


class FakeDiarizer:
    def __init__(self, turns: List[SpeakerTurn]) -> None:
        self.turns = turns

    def diarize(self, audio, sample_rate=16000):
        return self.turns


def _speaker_services(turns=None, requested=None, check_error=None):
    """Replacements for Services.check_speakers and make_diarizer."""
    turns = turns if turns is not None else [SpeakerTurn(0.0, 1.0, 0), SpeakerTurn(1.0, 2.0, 1)]

    def check() -> None:
        if check_error is not None:
            raise check_error

    def make(num_speakers: Optional[int]):
        if requested is not None:
            requested.append(num_speakers)
        return lambda: FakeDiarizer(turns)

    return {"check_speakers": check, "make_diarizer": make}



def test_row_language_survives_adding_files_and_removing_an_earlier_row(harness, audio_factory):
    window = _window(harness)
    window.files_tab.add_paths([audio_factory.audio("a.wav"), audio_factory.audio("b.wav")])
    _set_row_language(window, 1, "en")

    window.files_tab.add_paths([audio_factory.audio("c.wav")])
    window.files_tab.table.selectRow(0)
    window.files_tab._remove_selected()

    assert file_names(window) == ["b.wav", "c.wav"]
    assert _row_languages(window) == ["en", None]


def test_changing_the_global_language_later_does_not_rewrite_existing_rows(harness, audio_factory):
    window = _window(harness)
    window.files_tab.add_paths([audio_factory.audio("a.wav")])

    window.files_tab.choices.language = "de"
    window.files_tab.add_paths([audio_factory.audio("b.wav")])

    assert _row_languages(window) == [None, "de"]


def test_start_passes_each_rows_own_language_to_the_transcriber(harness, audio_factory, qtbot):
    window = _window(harness)
    window.files_tab.add_paths([audio_factory.audio("a.wav"), audio_factory.audio("b.wav"),
                                audio_factory.audio("c.wav")])
    _set_row_language(window, 1, "en")
    _set_row_language(window, 2, "pl")

    window.files_tab.start()
    wait_idle(qtbot, window)

    languages = {name: options.language for name, options in _options_by_name(harness).items()}
    assert languages == {"a.wav": None, "b.wav": "en", "c.wav": "pl"}
    assert file_statuses(window) == ["Done", "Done", "Done"]


def test_global_language_is_not_sent_as_an_engine_language_when_rows_carry_their_own(harness,
                                                                                     audio_factory, qtbot):
    window = _window(harness)
    window.files_tab.choices.language = "de"
    window.files_tab.add_paths([audio_factory.audio("a.wav")])

    window.files_tab.start()
    wait_idle(qtbot, window)

    [call] = harness.make_factory_calls
    assert call.language is None  # the engine is built without a language; rows carry it
    assert _options_by_name(harness)["a.wav"].language == "de"



def test_candidate_list_with_stray_separators_reaches_the_transcriber(harness, audio_factory, qtbot):
    window = _window(harness)
    window.files_tab.add_paths([audio_factory.audio("a.wav")])
    window.files_tab.multilingual_check.setChecked(True)
    window.files_tab.languages_edit.setText(" en,,pl , ")

    window.files_tab.start()
    wait_idle(qtbot, window)

    options = _options_by_name(harness)["a.wav"]
    assert options.multilingual is True and options.languages == ("en", "pl")


@pytest.mark.parametrize("text", ["en,xx", "en pl", "en;pl"])
def test_invalid_candidate_text_shows_an_error_and_starts_no_job(harness, audio_factory, qtbot, text):
    window = _window(harness)
    window.files_tab.add_paths([audio_factory.audio("a.wav")])
    window.files_tab.languages_edit.setText(text)

    window.files_tab.start()

    assert harness.dialogs.of("error") and harness.dialogs.of("error")[0][0] == "Cannot start"
    assert harness.make_factory_calls == [] and not window.files_tab.is_busy()
    assert file_statuses(window) == ["Queued"]


def test_candidate_list_implies_mixed_mode_even_when_the_checkbox_is_off(harness, audio_factory, qtbot):
    window = _window(harness)
    window.files_tab.add_paths([audio_factory.audio("a.wav")])
    window.files_tab.languages_edit.setText("en, pl")

    window.files_tab.start()
    wait_idle(qtbot, window)

    options = _options_by_name(harness)["a.wav"]
    assert options.multilingual is True and options.languages == ("en", "pl")


def test_empty_candidate_field_leaves_mixed_mode_to_the_checkbox(harness, audio_factory, qtbot):
    window = _window(harness)
    window.files_tab.add_paths([audio_factory.audio("a.wav")])
    window.files_tab.languages_edit.setText("   ")

    window.files_tab.start()
    wait_idle(qtbot, window)

    options = _options_by_name(harness)["a.wav"]
    assert options.multilingual is False and options.languages == ()



def test_unchecked_identify_speakers_never_touches_the_diarizer(harness, audio_factory, qtbot):
    requested: List[Optional[int]] = []
    window = _window(harness, **_speaker_services(requested=requested))
    window.files_tab.add_paths([audio_factory.audio("a.wav")])

    window.files_tab.start()
    wait_idle(qtbot, window)

    assert requested == [] and file_statuses(window) == ["Done"]


def test_speakers_spin_is_enabled_only_with_the_checkbox(harness):
    window = _window(harness)
    spin = window.files_tab.speakers_spin

    assert not spin.isEnabled()
    window.files_tab.speakers_check.setChecked(True)
    assert spin.isEnabled()
    window.files_tab.speakers_check.setChecked(False)
    assert not spin.isEnabled()


def test_speakers_spin_zero_means_auto_and_reaches_the_factory_as_none(harness, audio_factory, qtbot):
    requested: List[Optional[int]] = []
    window = _window(harness, **_speaker_services(requested=requested))
    window.files_tab.add_paths([audio_factory.audio("a.wav")])
    window.files_tab.speakers_check.setChecked(True)
    window.files_tab.speakers_spin.setValue(0)

    assert window.files_tab.current_settings().num_speakers is None
    window.files_tab.start()
    wait_idle(qtbot, window)

    assert requested == [None] and file_statuses(window) == ["Done"]


def test_missing_speaker_extra_is_reported_on_start_with_the_install_hint(harness, audio_factory, qtbot):
    window = _window(harness, **_speaker_services(
        check_error=DependencyMissingError("Speaker identification requires sherpa-onnx. "
                                           "Install: pip install speech2note[speakers]")))
    window.files_tab.add_paths([audio_factory.audio("a.wav")])
    window.files_tab.speakers_check.setChecked(True)

    window.files_tab.start()

    [(title, message)] = harness.dialogs.of("error")
    assert title == "Cannot start" and "speech2note[speakers]" in message
    assert harness.make_factory_calls == [] and not window.files_tab.is_busy()
    assert file_statuses(window) == ["Queued"]


def test_dialogue_numbers_speakers_by_first_appearance_in_the_gui_output(harness, audio_factory, qtbot):
    harness.configure_transcriber(segments=[Segment(0.0, 3.0, "one two three", words=(
        Word(" one", 0.0, 1.0), Word(" two", 1.0, 2.0), Word(" three", 2.0, 3.0)))])
    turns = [SpeakerTurn(0.0, 1.0, 5), SpeakerTurn(1.0, 2.0, 2), SpeakerTurn(2.0, 3.0, 5)]
    window = _window(harness, **_speaker_services(turns=turns))
    window.files_tab.add_paths([audio_factory.audio("a.wav")])
    window.files_tab.speakers_check.setChecked(True)

    window.files_tab.start()
    wait_idle(qtbot, window)

    note = (harness.tmp / "out" / "a.md").read_text(encoding="utf-8")
    assert "**[00:00:00] Speaker 1:** one" in note
    assert "**[00:00:01] Speaker 2:** two" in note
    assert "**[00:00:02] Speaker 1:** three" in note


def test_diarizer_error_fails_one_row_and_keeps_its_message(harness, audio_factory, qtbot):
    calls: List[int] = []

    class Flaky:
        def diarize(self, audio, sample_rate=16000):
            calls.append(1)
            if len(calls) == 2:
                raise DiarizationError("the second recording confused the clustering")
            return [SpeakerTurn(0.0, 10.0, 0)]

    services_fields = {"check_speakers": lambda: None, "make_diarizer": lambda n: Flaky}
    window = _window(harness, **services_fields)
    window.files_tab.add_paths([audio_factory.audio("a.wav"), audio_factory.audio("b.wav")])
    window.files_tab.speakers_check.setChecked(True)
    window.files_tab.speakers_spin.setValue(0)
    window.files_tab.workers_spin.setValue(1)  # one worker: the second file hits the second call

    window.files_tab.start()
    wait_idle(qtbot, window)

    assert file_statuses(window) == ["Done", FAILED]
    assert file_details(window)[1] == "the second recording confused the clustering"


def test_download_failure_for_speaker_models_is_shown_per_row(harness, audio_factory, qtbot):
    def factory_for(_n):
        def build():
            raise ModelDownloadError("speaker model download failed")
        return build

    window = _window(harness, check_speakers=lambda: None, make_diarizer=factory_for)
    window.files_tab.add_paths([audio_factory.audio("a.wav")])
    window.files_tab.speakers_check.setChecked(True)

    window.files_tab.start()
    wait_idle(qtbot, window)

    assert file_statuses(window) == [FAILED]
    assert file_details(window) == ["speaker model download failed"]


def test_speaker_settings_persist_auto_as_zero_and_restore_it(harness, qtbot):
    window = _window(harness)
    window.files_tab.speakers_check.setChecked(True)
    window.files_tab.speakers_spin.setValue(0)
    window.close()

    restored = _window(harness)

    assert restored.files_tab.speakers_check.isChecked()
    assert restored.files_tab.speakers_spin.value() == 0
    assert restored.files_tab.current_settings().num_speakers is None



def test_language_and_speaker_controls_are_locked_during_a_run_and_restored_after(harness,
                                                                                 audio_factory, qtbot):
    harness.configure_transcriber(delay=0.4)
    window = _window(harness, **_speaker_services())
    window.files_tab.add_paths([audio_factory.audio("a.wav")])
    window.files_tab.multilingual_check.setChecked(True)
    window.files_tab.speakers_check.setChecked(True)
    window.files_tab.speakers_spin.setValue(2)

    window.files_tab.start()
    controls = [_combo(window, 0), window.files_tab.multilingual_check,
                window.files_tab.languages_edit, window.files_tab.speakers_check,
                window.files_tab.speakers_spin]
    assert not any(widget.isEnabled() for widget in controls)

    wait_idle(qtbot, window)

    assert all(widget.isEnabled() for widget in controls)



def test_live_tab_has_no_speaker_option(harness):
    window = _window(harness)
    live = window.live_tab

    checkbox_labels = [box.text().lower() for box in live.findChildren(QCheckBox)]
    spins = live.findChildren(QSpinBox)

    assert not any("speaker" in label for label in checkbox_labels)
    assert not any("speaker" in (spin.toolTip() or "").lower() for spin in spins)
    assert not hasattr(live, "speakers_check") and not hasattr(live, "speakers_spin")
