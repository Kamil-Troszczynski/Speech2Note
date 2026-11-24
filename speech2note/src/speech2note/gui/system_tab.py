"""System tab: detected hardware and the settings auto-configuration would pick."""

from __future__ import annotations

from PySide6.QtWidgets import QFormLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from speech2note.config import DEFAULT_MODEL
from speech2note.gui.services import Services
from speech2note.gui.theme import style_page
from speech2note.planning import summarize_system


class SystemTab(QWidget):
    """Shows the same data as ``speech2note info``."""

    def __init__(self, services: Services) -> None:
        super().__init__()
        self._services = services
        self.card = card = QGroupBox("Hardware and automatic settings")
        self._form = QFormLayout(card)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh)
        button_row = QHBoxLayout()
        button_row.addWidget(refresh)
        button_row.addStretch(1)
        layout = QVBoxLayout(self)
        style_page(layout)
        layout.addWidget(card)
        layout.addLayout(button_row)
        layout.addStretch(1)
        self.refresh()

    def refresh(self) -> None:
        """Re-detect the hardware and redraw the table."""
        while self._form.rowCount():
            self._form.removeRow(0)
        summary = summarize_system(self._services.detect_hardware(), DEFAULT_MODEL, "auto")
        for label, value in summary.rows():
            self._form.addRow(f"{label}:", QLabel(value))
