"""Live tab: microphone transcription with a level meter and a growing transcript."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from speech2note.config import EngineConfig, LiveConfig
from speech2note.devices import InputDevice
from speech2note.engine import Segment
from speech2note.exceptions import Speech2NoteError
from speech2note.gui.animations import LEVEL_MS, FadingLabel, PulseDot, SmoothProgressBar
from speech2note.gui.dialogs import Dialogs
from speech2note.gui.engine_choices import EngineChoices
from speech2note.gui.services import Services
from speech2note.gui.settings import LiveSettings
from speech2note.gui.workers import LiveJob
from speech2note.gui.theme import PRIMARY, set_role, style_page
from speech2note.markdown_writer import format_timestamp
from speech2note.planning import plan_live, resolve_live_output

LEVEL_FULL_SCALE_RMS = 0.25
LEVEL_BAR_HEIGHT = 12
LOADING_MESSAGE = "Loading model…"
DEFAULT_DEVICE_LABEL = "System default"


def level_to_percent(rms: float) -> int:
    """Map an RMS amplitude to a 0-100 meter value (0.25 RMS is full scale)."""
    return max(0, min(100, round(rms / LEVEL_FULL_SCALE_RMS * 100)))


class LiveTab(QWidget):
    """Thin view over ``LiveJob``."""

    busy_changed = Signal(bool)

    def __init__(self, services: Services, dialogs: Dialogs) -> None:
        super().__init__()
        self._services = services
        self._dialogs = dialogs
        self._job: Optional[LiveJob] = None
        self._output: Optional[Path] = None
        self._mic_available = False
        self._build_ui()
        self.refresh_devices()

    def is_busy(self) -> bool:
        return self._job is not None

    def refresh_devices(self, preferred: str = "") -> None:
        """Reload the microphone list; show a friendly message when unavailable."""
        keep = preferred or self.mic_combo.currentText()
        self.mic_combo.clear()
        try:
            devices = self._services.list_devices()
        except Speech2NoteError as exc:
            self._set_unavailable(str(exc))
            return
        if not devices:
            self._set_unavailable("No microphone was found.")
            return
        self._fill_devices(devices, keep)

    def apply_settings(self, s: LiveSettings) -> None:
        self.choices.language = s.language
        self.output_edit.setText(s.output)
        index = self.mic_combo.findText(s.microphone)
        if index >= 0:
            self.mic_combo.setCurrentIndex(index)

    def current_settings(self) -> LiveSettings:
        mic = self.mic_combo.currentText() if self._mic_available else ""
        return LiveSettings(self.choices.language, mic,
                            self.output_edit.text().strip())

    def start(self) -> None:
        if self._job is not None:
            return
        if not self._mic_available:
            self._dialogs.error("Microphone unavailable", self.status_label.text())
            return
        try:
            job = self._build_job()
        except Speech2NoteError as exc:
            self._dialogs.error("Cannot start", str(exc))
            return
        self._job = job
        self.transcript.clear()
        job.model_loading.connect(lambda: self.status_label.setText(LOADING_MESSAGE))
        job.recording_started.connect(lambda: self.status_label.setText("Recording…"))
        job.level.connect(lambda rms: self.level_bar.setValue(level_to_percent(rms)))
        job.segment.connect(self._on_segment)
        job.completed.connect(self._on_completed)
        job.failed.connect(self._on_failed)
        self._set_running(True)
        self.status_label.setText(LOADING_MESSAGE)
        job.start()

    def stop(self) -> None:
        if self._job is not None:
            self._job.stop()
            self.stop_button.setEnabled(False)
            self.status_label.setText("Finishing the last chunk…")

    def shutdown(self) -> None:
        """Stop the session and wait for its threads (used on close)."""
        if self._job is not None:
            self._job.stop()
            self._job.wait()

    def _build_ui(self) -> None:
        self.mic_combo = QComboBox()
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(lambda: self.refresh_devices())
        mic_row = QHBoxLayout()
        mic_row.addWidget(self.mic_combo, 1)
        mic_row.addWidget(self.refresh_button)
        self.choices = EngineChoices()
        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("Default: notes/live_<date>.md")
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._choose_output)
        output_row = QHBoxLayout()
        output_row.addWidget(self.output_edit, 1)
        output_row.addWidget(browse)

        self.settings_widget = QWidget()
        form = QFormLayout(self.settings_widget)
        form.setContentsMargins(0, 0, 0, 0)
        form.addRow("Microphone:", mic_row)
        self.choices.add_to(form)
        form.addRow("Output file:", output_row)

        self.start_button = QPushButton("Start")
        self.stop_button = QPushButton("Stop")
        set_role(self.start_button, PRIMARY)
        self.stop_button.setEnabled(False)
        self.start_button.clicked.connect(self.start)
        self.stop_button.clicked.connect(self.stop)
        run_row = QHBoxLayout()
        run_row.addWidget(self.start_button)
        run_row.addWidget(self.stop_button)
        self.busy_dot = PulseDot()
        run_row.addWidget(self.busy_dot)
        run_row.addStretch(1)

        self.transcript = QPlainTextEdit()
        self.transcript.setReadOnly(True)
        self.level_bar = SmoothProgressBar(ms=LEVEL_MS)
        self.level_bar.setRange(0, 100)
        self.level_bar.setTextVisible(False)
        self.level_bar.setFixedHeight(LEVEL_BAR_HEIGHT)
        self.status_label = FadingLabel("Ready.")

        layout = QVBoxLayout(self)
        style_page(layout)
        layout.addWidget(self.settings_widget)
        layout.addLayout(run_row)
        level_label = QLabel("Input level")
        level_label.setObjectName("sectionLabel")
        layout.addWidget(level_label)
        layout.addWidget(self.level_bar)
        layout.addWidget(self.transcript, 1)
        layout.addWidget(self.status_label)

    def _fill_devices(self, devices: List[InputDevice], keep: str) -> None:
        self._mic_available = True
        self.mic_combo.setEnabled(True)
        self.start_button.setEnabled(True)
        self.mic_combo.addItem(DEFAULT_DEVICE_LABEL, None)
        for device in devices:
            self.mic_combo.addItem(device.name, device.index)
        index = self.mic_combo.findText(keep)
        self.mic_combo.setCurrentIndex(max(index, 0))
        self.status_label.setText("Ready.")

    def _set_unavailable(self, message: str) -> None:
        self._mic_available = False
        self.mic_combo.setEnabled(False)
        self.start_button.setEnabled(False)
        self.status_label.setText(message)

    def _build_job(self) -> LiveJob:
        s = self.current_settings()
        engine = plan_live(EngineConfig(language=s.language),
                           self._services.detect_hardware())
        output = resolve_live_output(Path(s.output) if s.output else None, overwrite=False).absolute()
        config = LiveConfig(output=output)
        source = self._services.make_source(config.sample_rate, self.mic_combo.currentData())
        self._output = output
        return LiveJob(config, self._services.make_factory(engine), engine.model_size,
                       engine.language, source)

    def _on_segment(self, segment: Segment) -> None:
        self.transcript.appendPlainText(f"[{format_timestamp(segment.start)}] {segment.text}")

    def _on_completed(self) -> None:
        self._release_job()
        self.status_label.setText(f"Stopped. Note saved to: {self._output}")

    def _on_failed(self, message: str) -> None:
        self._release_job()
        self.status_label.setText("Live transcription failed.")
        self._dialogs.error("Live transcription failed", message)

    def _release_job(self) -> None:
        job, self._job = self._job, None
        if job is not None:
            job.wait()
            job.deleteLater()
        self.level_bar.setValue(0)
        self._set_running(False)

    def _set_running(self, running: bool) -> None:
        self.settings_widget.setEnabled(not running)
        self.start_button.setEnabled(not running and self._mic_available)
        self.stop_button.setEnabled(running)
        self.busy_dot.set_active(running)
        self.busy_changed.emit(running)

    def _choose_output(self) -> None:
        name, _ = QFileDialog.getSaveFileName(self, "Output file", "", "Markdown (*.md)")
        if name:
            self.output_edit.setText(name)
