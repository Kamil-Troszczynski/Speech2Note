"""Edge cases of the Files tab: adding inputs, drag & drop, batch lifecycle, openers."""

from __future__ import annotations

import shutil
import threading
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QItemSelectionModel, QMimeData, QPointF, QTimer, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QDragEnterEvent, QDropEvent  # noqa: E402

from speech2note.gui import files_tab as files_tab_module  # noqa: E402
from speech2note.gui.files_tab import (  # noqa: E402
    CANCELLED,
    DONE,
    FAILED,
    PROCESSING,
    QUEUED,
    FilesTab,
)
from gui_support import Harness, file_details, file_names, file_statuses, wait_idle  # noqa: E402


@pytest.fixture
def harness(qtbot, tmp_path, monkeypatch, fake_factory):
    monkeypatch.chdir(tmp_path)  # relative default output folder "notes" lands in tmp_path
    h = Harness(tmp_path, fake_factory)
    yield h
    h.close_all()


@pytest.fixture
def window(harness):
    return harness.window()


def _start_and_wait(qtbot, window):
    window.files_tab.start()
    wait_idle(qtbot, window)


def _drop(window, urls):
    mime = QMimeData()
    mime.setUrls(urls)
    event = QDropEvent(QPointF(5, 5), Qt.DropAction.CopyAction, mime,
                       Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    window.dropEvent(event)
    return event




def test_folder_scan_ignores_non_media_and_hidden_files(window, harness, audio_factory):
    folder = audio_factory.directory
    audio_factory.audio("a.wav")
    (folder / "notes.txt").write_text("not audio")
    (folder / "photo.jpg").write_bytes(b"\xff\xd8\xff")
    shutil.copy(folder / "a.wav", folder / ".hidden.wav")

    window.files_tab.add_paths([folder])

    assert file_names(window) == ["a.wav"]
    assert harness.dialogs.events == []


def test_explicit_non_media_file_is_queued_then_fails_in_batch(window, harness, qtbot, tmp_path):
    memo = tmp_path / "memo.txt"
    memo.write_text("hello")

    window.files_tab.add_paths([memo])
    assert file_names(window) == ["memo.txt"]
    assert file_statuses(window) == [QUEUED]

    _start_and_wait(qtbot, window)

    assert file_statuses(window) == [FAILED]
    assert "memo.txt" in file_details(window)[0]
    assert harness.dialogs.events == []  # a per-file failure is a row, not a dialog


def test_same_file_twice_or_via_other_spelling_appears_once(window, audio_factory):
    a = audio_factory.audio("a.wav")
    detour = a.parent / ".." / a.parent.name / "a.wav"

    window.files_tab.add_paths([a, a])
    window.files_tab.add_paths([detour])

    assert file_names(window) == ["a.wav"]


def test_empty_folder_reports_message_and_adds_no_rows(window, harness, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()

    window.files_tab.add_paths([empty])

    assert file_names(window) == []
    [(title, message)] = harness.dialogs.of("error")
    assert title == "Cannot add files"
    assert "No audio/video files found" in message


def test_nonexistent_path_reports_error_without_crashing(window, harness, tmp_path):
    window.files_tab.add_paths([tmp_path / "missing.wav"])

    assert file_names(window) == []
    [(title, message)] = harness.dialogs.of("error")
    assert title == "Cannot add files"
    assert "does not exist" in message


def test_polish_characters_and_spaces_survive_queue_and_output_name(window, harness, qtbot,
                                                                   audio_factory, tmp_path):
    name = "Spotkanie zespołu – 2024 ąęść.wav"
    path = audio_factory.audio(name)

    window.files_tab.add_paths([path])
    assert file_names(window) == [name]

    _start_and_wait(qtbot, window)

    assert file_statuses(window) == [DONE]
    assert (tmp_path / "notes" / "Spotkanie zespołu – 2024 ąęść.md").is_file()


def test_cancelling_add_files_dialog_is_silent(window, harness, monkeypatch):
    """Cancelling the native file picker returns no paths and must not show an error."""

    class CancelledPicker:
        @staticmethod
        def getOpenFileNames(*_args, **_kwargs):
            return ([], "")

    monkeypatch.setattr(files_tab_module, "QFileDialog", CancelledPicker)

    window.files_tab.add_files_button.click()

    assert harness.dialogs.events == []


def test_cancelling_add_folder_dialog_is_silent(window, harness, monkeypatch):
    class CancelledPicker:
        @staticmethod
        def getExistingDirectory(*_args, **_kwargs):
            return ""

    monkeypatch.setattr(files_tab_module, "QFileDialog", CancelledPicker)

    window.files_tab.add_folder_button.click()

    assert harness.dialogs.events == []




def test_drop_adds_local_files_and_folders_and_ignores_web_links(window, harness, audio_factory,
                                                                 tmp_path):
    a = audio_factory.audio("a.wav")
    folder = tmp_path / "more"
    folder.mkdir()
    shutil.copy(a, folder / "c.wav")
    urls = [QUrl.fromLocalFile(str(a)), QUrl.fromLocalFile(str(folder)),
            QUrl("https://example.com/podcast.mp3")]

    _drop(window, urls)

    assert file_names(window) == ["a.wav", "c.wav"]
    assert window.tabs.currentWidget() is window.files_tab
    assert harness.dialogs.events == []


def test_drop_of_only_web_links_adds_nothing_and_shows_no_error(window, harness):
    _drop(window, [QUrl("https://example.com/podcast.mp3")])

    assert file_names(window) == []
    assert harness.dialogs.of("error") == []


def test_drag_enter_accepts_urls_and_rejects_plain_text(window):
    mime = QMimeData()
    mime.setUrls([QUrl("https://example.com/x.mp3")])
    accepted = QDragEnterEvent(QPointF(1, 1).toPoint(), Qt.DropAction.CopyAction, mime,
                               Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    accepted.ignore()
    window.dragEnterEvent(accepted)
    assert accepted.isAccepted()

    text = QMimeData()
    text.setText("just words")
    rejected = QDragEnterEvent(QPointF(1, 1).toPoint(), Qt.DropAction.CopyAction, text,
                               Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    rejected.ignore()
    window.dragEnterEvent(rejected)
    assert not rejected.isAccepted()




def test_start_with_empty_list_shows_info_and_starts_nothing(window, harness):
    window.files_tab.start()

    assert harness.dialogs.of("info") == [("Nothing to do", "Add at least one file that is not done yet.")]
    assert harness.make_factory_calls == []
    assert not window.files_tab.is_busy()


def test_start_when_every_row_is_done_shows_info(window, harness, qtbot, audio_factory):
    window.files_tab.add_paths([audio_factory.audio("a.wav")])
    _start_and_wait(qtbot, window)
    assert file_statuses(window) == [DONE]
    calls_before = len(harness.make_factory_calls)

    window.files_tab.start()

    assert [t for t, _ in harness.dialogs.of("info")] == ["Nothing to do"]
    assert len(harness.make_factory_calls) == calls_before
    assert not window.files_tab.is_busy()


def test_second_start_while_running_is_ignored(window, harness, qtbot, audio_factory):
    harness.configure_transcriber(delay=0.2)
    window.files_tab.add_paths([audio_factory.audio("a.wav"), audio_factory.audio("b.wav")])

    window.files_tab.start()
    window.files_tab.start()
    window.files_tab.start_button.click()  # disabled while running: must not start again

    assert len(harness.make_factory_calls) == 1
    wait_idle(qtbot, window)
    assert file_statuses(window) == [DONE, DONE]


def test_controls_are_locked_while_running_and_restored_afterwards(window, harness, qtbot,
                                                                  audio_factory):
    harness.configure_transcriber(delay=0.3)
    window.files_tab.add_paths([audio_factory.audio("a.wav")])
    window.files_tab.start()
    qtbot.waitUntil(lambda: file_statuses(window)[0].startswith(PROCESSING), timeout=10000)

    tab = window.files_tab
    assert not tab.start_button.isEnabled()
    assert tab.cancel_button.isEnabled()
    assert not tab.settings_group.isEnabled()
    assert not tab.clear_button.isEnabled()
    assert not tab.remove_button.isEnabled()

    wait_idle(qtbot, window)

    assert tab.start_button.isEnabled()
    assert not tab.cancel_button.isEnabled()
    assert tab.settings_group.isEnabled()
    assert tab.clear_button.isEnabled()


def test_cancel_mid_batch_cancels_queued_rows_and_finishes_in_progress_one(window, harness, qtbot,
                                                                          audio_factory):
    harness.configure_transcriber(delay=0.3)
    window.files_tab.workers_spin.setValue(1)
    window.files_tab.add_paths([audio_factory.audio(f"f{i}.wav") for i in range(4)])
    window.files_tab.start()
    qtbot.waitUntil(lambda: file_statuses(window)[0].startswith(PROCESSING), timeout=10000)

    window.files_tab.cancel_button.click()
    wait_idle(qtbot, window)

    assert file_statuses(window) == [DONE, CANCELLED, CANCELLED, CANCELLED]
    assert "3 cancelled" in window.files_tab.status_label.text()
    assert window.files_tab.start_button.isEnabled()
    assert not window.files_tab.cancel_button.isEnabled()


def test_one_failing_file_does_not_stop_the_others(window, harness, qtbot, audio_factory):
    harness.configure_transcriber(fail_for={"b.wav"})
    window.files_tab.add_paths([audio_factory.audio(n) for n in ("a.wav", "b.wav", "c.wav")])

    _start_and_wait(qtbot, window)

    assert file_statuses(window) == [DONE, FAILED, DONE]
    assert "fake failure for b.wav" in file_details(window)[1]
    assert window.files_tab.progress.maximum() == 3
    assert window.files_tab.progress.value() == 3
    assert "2 done, 1 failed" in window.files_tab.status_label.text()


def test_model_load_failure_marks_rows_failed_and_returns_to_idle(window, harness, qtbot,
                                                                 audio_factory):
    def broken_factory():
        raise RuntimeError("no model on disk")

    harness.transcriber_factory = broken_factory
    window.files_tab.add_paths([audio_factory.audio("a.wav"), audio_factory.audio("b.wav")])

    _start_and_wait(qtbot, window)

    assert file_statuses(window) == [FAILED, FAILED]
    assert all("no model on disk" in d for d in file_details(window))
    assert window.files_tab.start_button.isEnabled()
    assert not window.files_tab.is_busy()


def test_output_folder_that_is_a_file_reports_error_and_stays_idle(window, harness, qtbot,
                                                                   audio_factory, tmp_path):
    blocker = tmp_path / "not_a_folder"
    blocker.write_text("I am a file")
    window.files_tab.output_edit.setText(str(blocker))
    window.files_tab.add_paths([audio_factory.audio("a.wav")])

    _start_and_wait(qtbot, window)

    assert harness.dialogs.of("error")[0][0] == "Transcription failed"
    assert "Cannot create output directory" in harness.dialogs.of("error")[0][1]
    assert DONE not in file_statuses(window)
    assert window.files_tab.start_button.isEnabled()
    assert blocker.read_text() == "I am a file"




@pytest.fixture
def job_workers(monkeypatch):
    """Record the worker count each BatchJob is created with."""
    recorded = []
    real_job = files_tab_module.BatchJob

    def spy(*args, **kwargs):
        recorded.append(args[3])
        return real_job(*args, **kwargs)

    monkeypatch.setattr(files_tab_module, "BatchJob", spy)
    return recorded


def test_workers_spin_zero_means_auto_and_plans_one_worker_on_four_cores(window, harness, qtbot, audio_factory, job_workers):
    assert window.files_tab.workers_spin.value() == 0
    assert window.files_tab.current_settings().workers is None
    window.files_tab.add_paths([audio_factory.audio(f"f{i}.wav") for i in range(3)])

    _start_and_wait(qtbot, window)

    assert job_workers == [1]  # 4 cores // 4 per worker
    assert file_statuses(window) == [DONE] * 3


def test_more_workers_than_files_is_clamped_to_file_count(window, harness, qtbot, audio_factory,
                                                          job_workers):
    window.files_tab.workers_spin.setValue(10)
    window.files_tab.add_paths([audio_factory.audio("a.wav"), audio_factory.audio("b.wav")])

    _start_and_wait(qtbot, window)

    assert job_workers == [2]
    assert file_statuses(window) == [DONE, DONE]




def test_remove_selected_and_clear_while_idle(window, harness, audio_factory):
    tab = window.files_tab
    tab.add_paths([audio_factory.audio(n) for n in ("a.wav", "b.wav", "c.wav")])
    table = tab.table
    table.selectRow(0)
    table.selectionModel().select(
        table.model().index(2, 0),
        QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows,
    )

    tab.remove_button.click()
    assert file_names(window) == ["b.wav"]

    tab.clear_button.click()
    assert file_names(window) == []
    assert tab.progress.value() == 0


def test_double_click_on_done_row_opens_its_markdown(window, harness, qtbot, audio_factory,
                                                     tmp_path):
    window.files_tab.add_paths([audio_factory.audio("a.wav")])
    _start_and_wait(qtbot, window)

    window.files_tab.table.cellDoubleClicked.emit(0, 0)

    [opened] = harness.opened
    assert opened.resolve() == (tmp_path / "notes" / "a.md").resolve()


def test_double_click_on_failed_row_opens_nothing(window, harness, qtbot, audio_factory):
    harness.configure_transcriber(fail_for={"a.wav"})
    window.files_tab.add_paths([audio_factory.audio("a.wav")])
    _start_and_wait(qtbot, window)

    window.files_tab.table.cellDoubleClicked.emit(0, 0)

    assert file_statuses(window) == [FAILED]
    assert harness.opened == []


def test_double_click_path_is_absolute_for_the_desktop_opener(window, harness, qtbot,
                                                              audio_factory):
    """The default output folder is relative; the opener must still get an absolute path."""
    window.files_tab.add_paths([audio_factory.audio("a.wav")])
    _start_and_wait(qtbot, window)

    window.files_tab.table.cellDoubleClicked.emit(0, 0)

    assert all(path.is_absolute() for path in harness.opened)


def test_open_output_folder_calls_opener_or_explains_missing_folder(window, harness, qtbot,
                                                                    audio_factory, tmp_path):
    window.files_tab.output_edit.setText(str(tmp_path / "later"))
    window.files_tab.open_output_button.click()
    assert harness.opened == []
    assert harness.dialogs.of("info")[-1][0] == "Output folder"

    (tmp_path / "later").mkdir()
    window.files_tab.open_output_button.click()
    assert harness.opened == [tmp_path / "later"]




def test_gui_thread_keeps_running_timers_during_a_batch(window, harness, qtbot, audio_factory):
    harness.configure_transcriber(delay=0.5)
    window.files_tab.add_paths([audio_factory.audio("a.wav"), audio_factory.audio("b.wav")])
    ticks = []
    timer = QTimer()
    timer.setInterval(50)
    timer.timeout.connect(lambda: ticks.append(1))
    timer.start()

    window.files_tab.start()
    wait_idle(qtbot, window, timeout=20000)
    timer.stop()

    assert len(ticks) >= 5  # roughly one second of batch at 50 ms per tick


def test_widgets_are_updated_on_gui_thread_while_transcription_runs_in_workers(
    window, harness, qtbot, audio_factory, monkeypatch
):
    slot_threads = []
    original = FilesTab._on_file_finished

    def recording(self, result):
        slot_threads.append(threading.current_thread().name)
        original(self, result)

    monkeypatch.setattr(FilesTab, "_on_file_finished", recording)
    window.files_tab.add_paths([audio_factory.audio("a.wav"), audio_factory.audio("b.wav")])

    _start_and_wait(qtbot, window)

    assert slot_threads == ["MainThread", "MainThread"]
    transcribed_on = [name for t in harness.transcriber_factory.instances for name in t.thread_names]
    assert len(transcribed_on) == 2
    assert all(name.startswith("worker") for name in transcribed_on)



def test_open_in_desktop_hands_the_system_an_absolute_file_url(monkeypatch):
    """``open_in_desktop`` receives relative paths from the default output folder ("notes")."""
    from speech2note.gui import services as services_module

    opened_urls = []

    class FakeDesktopServices:
        @staticmethod
        def openUrl(url):
            opened_urls.append(url)
            return True

    monkeypatch.setattr(services_module, "QDesktopServices", FakeDesktopServices)

    services_module.open_in_desktop(Path("notes/a.md"))

    [url] = opened_urls
    assert url.isLocalFile()
    assert url.toString().startswith("file:///")


def test_batch_failing_before_any_file_starts_marks_queued_rows_failed(window, harness, qtbot,
                                                                       audio_factory, tmp_path):
    blocker = tmp_path / "not_a_folder"
    blocker.write_text("x")
    window.files_tab.output_edit.setText(str(blocker))
    window.files_tab.add_paths([audio_factory.audio("a.wav")])

    _start_and_wait(qtbot, window)

    assert file_statuses(window) == [FAILED]
    assert file_details(window)[0]
    assert not window.files_tab.is_busy()


def test_drops_are_rejected_while_a_batch_is_running(window, harness, qtbot, audio_factory):
    harness.configure_transcriber(delay=0.3)
    window.files_tab.add_paths([audio_factory.audio("a.wav")])
    window.files_tab.start()
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(audio_factory.audio("b.wav")))])
    event = QDragEnterEvent(QPointF(1, 1).toPoint(), Qt.DropAction.CopyAction, mime,
                            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)

    window.dragEnterEvent(event)
    _drop(window, mime.urls())
    rejected_while_busy = not event.isAccepted()
    wait_idle(qtbot, window)

    assert rejected_while_busy
    assert file_names(window) == ["a.wav"]


def test_file_column_fits_names_and_cells_have_tooltips(window, audio_factory):
    window.files_tab.add_paths([audio_factory.audio("a_rather_long_recording_name.wav")])
    table = window.files_tab.table

    assert table.columnWidth(0) >= table.sizeHintForColumn(0)
    assert table.item(0, 0).toolTip().endswith("a_rather_long_recording_name.wav")


def test_added_folder_includes_subfolders_and_there_is_no_toggle(harness, audio_factory):
    win = harness.window()
    audio_factory.audio("top.wav")
    (audio_factory.directory / "deep" / "deeper").mkdir(parents=True)
    audio_factory.audio("deep/deeper/inner.flac")

    win.files_tab.add_paths([audio_factory.directory])

    assert sorted(file_names(win)) == ["inner.flac", "top.wav"]
    assert not hasattr(win.files_tab, "recursive_check")


def test_language_combos_show_full_names_but_keep_codes(harness, audio_factory):
    win = harness.window()
    combo = win.files_tab.choices.language_combo
    labels = [combo.itemText(i) for i in range(combo.count())]
    assert labels[0] == "Auto-detect" and "Polish" in labels and "pl" not in labels
    assert labels[1:] == sorted(labels[1:])
    win.files_tab.choices.language = "pl"
    assert combo.currentText() == "Polish" and win.files_tab.choices.language == "pl"

    win.files_tab.add_paths([audio_factory.audio("a.wav")])
    row_combo = win.files_tab.table.cellWidget(0, 1)
    assert row_combo.currentText() == "Polish" and row_combo.currentData() == "pl"
