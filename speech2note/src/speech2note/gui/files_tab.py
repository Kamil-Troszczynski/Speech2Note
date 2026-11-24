"""Files tab: queue of recordings, batch settings and progress."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from speech2note.audio import MEDIA_EXTENSIONS, discover_inputs
from speech2note.batch import BatchReport, FileResult
from speech2note.config import BatchConfig, EngineConfig, parse_language_list
from speech2note.diarization import DiarizerFactory
from speech2note.exceptions import Speech2NoteError
from speech2note.gui.animations import DropOverlay, FadingLabel, PulseDot, SmoothProgressBar
from speech2note.gui.dialogs import Dialogs
from speech2note.gui.engine_choices import EngineChoices, make_language_combo, select_language
from speech2note.gui.services import Services
from speech2note.gui.settings import MAX_WORKERS, FilesSettings
from speech2note.gui.workers import BatchJob
from speech2note.gui.theme import (
    PRIMARY,
    STATUS_ACTIVE,
    STATUS_DONE,
    STATUS_FAILED,
    STATUS_MUTED,
    set_role,
    style_page,
)
from speech2note.planning import DEFAULT_OUTPUT_DIR, plan_batch

QUEUED, PROCESSING, DONE, FAILED, CANCELLED = "Queued", "Processing", "Done", "Failed", "Cancelled"
COL_FILE, COL_LANGUAGE, COL_STATUS, COL_DETAIL = range(4)
MIN_FILE_COLUMN, MAX_FILE_COLUMN, FILE_COLUMN_PADDING = 120, 380, 16
LOADING_MESSAGE = "Loading model…"
ROW_HEIGHT = 32
TABLE_MIN_HEIGHT = 190
STATUS_COLORS = {DONE: STATUS_DONE, FAILED: STATUS_FAILED, CANCELLED: STATUS_MUTED}


def status_color(status: str) -> Optional[QColor]:
    """Muted colour for a status text (``None`` keeps the default text colour)."""
    if status.startswith(PROCESSING):
        return QColor(STATUS_ACTIVE)
    color = STATUS_COLORS.get(status)
    return QColor(color) if color else None


class FilesTab(QWidget):
    """Thin view over ``BatchJob``; all transcription logic lives in the core."""

    busy_changed = Signal(bool)

    def __init__(self, services: Services, dialogs: Dialogs) -> None:
        super().__init__()
        self._services = services
        self._dialogs = dialogs
        self._job: Optional[BatchJob] = None
        self._finished_count = 0
        self._build_ui()

    def is_busy(self) -> bool:
        return self._job is not None

    def add_paths(self, paths: Sequence[Path]) -> None:
        """Add files and folders (expanded with ``discover_inputs``) to the queue."""
        if not paths:
            return
        try:
            files = discover_inputs(list(paths))
        except Speech2NoteError as exc:
            self._dialogs.error("Cannot add files", str(exc))
            return
        known = {path.resolve() for path in self._queued_paths()}
        for file in files:
            if file.resolve() not in known:
                self._append_row(file)

    def apply_settings(self, s: FilesSettings) -> None:
        self.choices.language = s.language
        self.workers_spin.setValue(s.workers or 0)
        self.output_edit.setText(s.output_dir)
        self.overwrite_check.setChecked(s.overwrite)
        self.multilingual_check.setChecked(s.multilingual)
        self.languages_edit.setText(s.languages)
        self.speakers_check.setChecked(s.speakers)

    def current_settings(self) -> FilesSettings:
        return FilesSettings(
            language=self.choices.language,
            workers=self.workers_spin.value() or None,
            output_dir=self.output_edit.text().strip() or DEFAULT_OUTPUT_DIR,
            overwrite=self.overwrite_check.isChecked(),
            multilingual=self.multilingual_check.isChecked(),
            languages=self.languages_edit.text().strip(),
            speakers=self.speakers_check.isChecked(),
        )

    def start(self) -> None:
        """Start processing every file that is not done yet."""
        if self._job is not None:
            return
        pending = [p for p in self._queued_paths() if self._status_of(p) != DONE]
        if not pending:
            self._dialogs.info("Nothing to do", "Add at least one file that is not done yet.")
            return
        try:
            job = self._build_job(pending)
        except Speech2NoteError as exc:
            self._dialogs.error("Cannot start", str(exc))
            return
        for path in pending:
            self._set_row(path, QUEUED, "")
        self._begin(job, len(pending))

    def set_drop_active(self, active: bool) -> None:
        """Highlight the drop area while files are dragged over the window (never while busy)."""
        self.drop_zone.set_active(active and not self.is_busy())

    def cancel(self) -> None:
        if self._job is not None:
            self._job.cancel()
            self.cancel_button.setEnabled(False)
            self.status_label.setText("Cancelling… files already in progress will finish.")

    def shutdown(self) -> None:
        """Cancel running work and wait for the worker threads (used on close)."""
        if self._job is not None:
            self._job.cancel()
            self._job.wait()

    def _build_ui(self) -> None:
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["File", "Language", "Status", "Output / error"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
        self.table.setShowGrid(False)
        self.drop_zone = DropOverlay(self.table.viewport())
        model = self.table.model()
        for signal in (model.rowsInserted, model.rowsRemoved, model.modelReset):
            signal.connect(self._sync_empty_state)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(COL_FILE, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(COL_LANGUAGE, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(COL_STATUS, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(COL_DETAIL, QHeaderView.ResizeMode.Stretch)
        self.table.cellDoubleClicked.connect(self._open_row)

        self.add_files_button = QPushButton("Add files…")
        self.add_folder_button = QPushButton("Add folder…")
        self.remove_button = QPushButton("Remove selected")
        self.clear_button = QPushButton("Clear")
        self.add_files_button.clicked.connect(self._choose_files)
        self.add_folder_button.clicked.connect(self._choose_folder)
        self.remove_button.clicked.connect(self._remove_selected)
        self.clear_button.clicked.connect(self._clear)
        buttons = QHBoxLayout()
        for widget in (self.add_files_button, self.add_folder_button):
            buttons.addWidget(widget)
        buttons.addStretch(1)
        buttons.addWidget(self.remove_button)
        buttons.addWidget(self.clear_button)

        self.table.setMinimumHeight(TABLE_MIN_HEIGHT)
        layout = QVBoxLayout(self)
        style_page(layout)
        layout.addLayout(buttons)
        layout.addWidget(self.table, 1)
        layout.addWidget(self._build_settings_group())
        layout.addLayout(self._build_run_row())
        self.progress = SmoothProgressBar()
        self.status_label = FadingLabel("Drop files or folders here, or use the buttons above.")
        layout.addWidget(self.progress)
        layout.addWidget(self.status_label)

    def _build_settings_group(self) -> QGroupBox:
        self.choices = EngineChoices()
        self.workers_spin = QSpinBox()
        self.workers_spin.setRange(0, MAX_WORKERS)
        self.workers_spin.setSpecialValueText("Auto")
        self.multilingual_check = QCheckBox("Mixed languages (detect the language of each segment)")
        self.languages_edit = QLineEdit()
        self.languages_edit.setPlaceholderText("optional, e.g. English, Polish (restricts the detection)")
        self.speakers_check = QCheckBox("Identify speakers")
        self.output_edit = QLineEdit(DEFAULT_OUTPUT_DIR)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._choose_output_dir)
        self.overwrite_check = QCheckBox("Overwrite existing notes")
        output_row = QHBoxLayout()
        output_row.addWidget(self.output_edit, 1)
        output_row.addWidget(browse)

        self.settings_group = QGroupBox("Settings")
        form = QFormLayout(self.settings_group)
        self.choices.add_to(form, "Default language:")
        form.addRow("", self.multilingual_check)
        form.addRow("Languages in recording:", self.languages_edit)
        form.addRow("", self.speakers_check)
        form.addRow("Workers:", self.workers_spin)
        form.addRow("Output folder:", output_row)
        form.addRow("", self.overwrite_check)
        return self.settings_group

    def _build_run_row(self) -> QHBoxLayout:
        self.start_button = QPushButton("Start")
        self.cancel_button = QPushButton("Cancel")
        set_role(self.start_button, PRIMARY)
        self.cancel_button.setEnabled(False)
        self.busy_dot = PulseDot()
        self.open_output_button = QPushButton("Open output folder")
        self.start_button.clicked.connect(self.start)
        self.cancel_button.clicked.connect(self.cancel)
        self.open_output_button.clicked.connect(self._open_output_dir)
        row = QHBoxLayout()
        row.addWidget(self.start_button)
        row.addWidget(self.cancel_button)
        row.addWidget(self.busy_dot)
        row.addStretch(1)
        row.addWidget(self.open_output_button)
        return row


    def _build_job(self, pending: List[Path]) -> BatchJob:
        s = self.current_settings()
        # The language lives on each row (it defaults to the combo above), so the engine's own stays unset.
        engine = EngineConfig()
        config = BatchConfig(
            pending, Path(s.output_dir).absolute(), s.workers, s.overwrite,
            file_languages=self._row_languages(pending), multilingual=s.multilingual,
            languages=parse_language_list(s.languages), speakers=s.speakers,
        )
        diarizer_factory = self._diarizer_factory(config)
        plan = plan_batch(engine, config.workers, len(pending), self._services.detect_hardware())
        factory = self._services.make_factory(plan.engine)
        return BatchJob(factory, config, pending, plan.workers, plan.engine.model_size,
                        diarizer_factory)

    def _diarizer_factory(self, config: BatchConfig) -> Optional[DiarizerFactory]:
        if not config.identify_speakers:
            return None
        self._services.check_speakers()
        return self._services.make_diarizer()

    def _row_languages(self, paths: Sequence[Path]) -> Dict[Path, str]:
        """Language chosen in each row's combo, for the rows that have one."""
        languages = {}
        for path in paths:
            code = self._row_combo(self._row_of(path)).currentData()
            if code:
                languages[path] = code
        return languages

    def _row_combo(self, row: int) -> QComboBox:
        return self.table.cellWidget(row, COL_LANGUAGE)

    def _begin(self, job: BatchJob, count: int) -> None:
        self._job = job
        self._finished_count = 0
        self.progress.setRange(0, count)
        self.progress.setValue(0)
        job.model_loading.connect(self._on_model_loading)
        job.file_started.connect(self._on_file_started)
        job.file_finished.connect(self._on_file_finished)
        job.completed.connect(self._on_completed)
        job.failed.connect(self._on_failed)
        self._set_running(True)
        self.status_label.setText(LOADING_MESSAGE)
        job.start()

    def _on_model_loading(self, worker: str) -> None:
        self.status_label.setText(LOADING_MESSAGE)

    def _on_file_started(self, path: str, worker: str) -> None:
        self.status_label.setText("Transcribing…")
        self._set_row(Path(path), f"{PROCESSING} ({worker})", "")

    def _on_file_finished(self, result: FileResult) -> None:
        self._finished_count += 1
        self.progress.setValue(self._finished_count)
        if result.cancelled:
            self._set_row(result.path, CANCELLED, "")
        elif result.ok:
            self._set_row(result.path, DONE, str(result.output_path), output=result.output_path)
        else:
            self._set_row(result.path, FAILED, result.error or "")

    def _on_completed(self, report: BatchReport) -> None:
        self._release_job()
        self.status_label.setText(
            f"Finished: {len(report.successes)} done, {len(report.failures)} failed, "
            f"{len(report.cancelled)} cancelled."
        )

    def _on_failed(self, message: str) -> None:
        for path in self._queued_paths():
            if self._status_of(path) == QUEUED:
                self._set_row(path, FAILED, message)
        self._release_job()
        self.status_label.setText("Failed to run the batch.")
        self._dialogs.error("Transcription failed", message)

    def _release_job(self) -> None:
        job, self._job = self._job, None
        if job is not None:
            job.wait()
            job.deleteLater()
        self._set_running(False)

    def _set_running(self, running: bool) -> None:
        for widget in (self.settings_group, self.add_files_button, self.add_folder_button,
                       self.remove_button, self.clear_button, self.start_button):
            widget.setEnabled(not running)
        for row in range(self.table.rowCount()):
            self._row_combo(row).setEnabled(not running)
        self.cancel_button.setEnabled(running)
        self.busy_dot.set_active(running)
        if running:
            self.drop_zone.set_active(False)
        self.busy_changed.emit(running)

    def _queued_paths(self) -> List[Path]:
        return [Path(self.table.item(row, COL_FILE).data(Qt.ItemDataRole.UserRole))
                for row in range(self.table.rowCount())]

    def _row_of(self, path: Path) -> int:
        return self._queued_paths().index(path)

    def _status_of(self, path: Path) -> str:
        return self.table.item(self._row_of(path), COL_STATUS).text()

    def _append_row(self, path: Path) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        name = QTableWidgetItem(path.name)
        name.setData(Qt.ItemDataRole.UserRole, str(path))
        name.setToolTip(str(path))
        self.table.setItem(row, COL_FILE, name)
        combo = make_language_combo()
        select_language(combo, self.choices.language)
        self.table.setCellWidget(row, COL_LANGUAGE, combo)
        self.table.setItem(row, COL_STATUS, QTableWidgetItem(QUEUED))
        self.table.setItem(row, COL_DETAIL, QTableWidgetItem(""))
        self._fit_file_column()

    def _set_row(self, path: Path, status: str, detail: str, output: Optional[Path] = None) -> None:
        row = self._row_of(path)
        status_item = self.table.item(row, COL_STATUS)
        status_item.setText(status)
        color = status_color(status)
        status_item.setData(Qt.ItemDataRole.ForegroundRole, color)
        detail_item = self.table.item(row, COL_DETAIL)
        detail_item.setText(detail)
        detail_item.setToolTip(detail)
        detail_item.setData(Qt.ItemDataRole.UserRole, str(output) if output else None)

    def _sync_empty_state(self) -> None:
        self.drop_zone.set_empty(self.table.rowCount() == 0)

    def _fit_file_column(self) -> None:
        """Size the File column to its names, within sensible bounds."""
        width = self.table.sizeHintForColumn(COL_FILE) + FILE_COLUMN_PADDING
        self.table.setColumnWidth(COL_FILE, max(MIN_FILE_COLUMN, min(width, MAX_FILE_COLUMN)))

    def _remove_selected(self) -> None:
        for row in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(row)

    def _clear(self) -> None:
        self.table.setRowCount(0)
        self.progress.setValue(0)

    def _choose_files(self) -> None:
        patterns = " ".join(f"*{ext}" for ext in sorted(MEDIA_EXTENSIONS))
        names, _ = QFileDialog.getOpenFileNames(
            self, "Add files", "", f"Audio and video ({patterns});;All files (*)"
        )
        self.add_paths([Path(name) for name in names])

    def _choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Add folder")
        if folder:
            self.add_paths([Path(folder)])

    def _choose_output_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Output folder", self.output_edit.text())
        if folder:
            self.output_edit.setText(folder)

    def _open_row(self, row: int, _column: int) -> None:
        output = self.table.item(row, COL_DETAIL).data(Qt.ItemDataRole.UserRole)
        if output:
            self._services.open_path(Path(output))

    def _open_output_dir(self) -> None:
        folder = Path(self.output_edit.text().strip() or DEFAULT_OUTPUT_DIR)
        if folder.is_dir():
            self._services.open_path(folder)
        else:
            self._dialogs.info("Output folder", "The output folder does not exist yet.")
