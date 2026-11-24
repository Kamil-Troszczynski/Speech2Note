"""Model and language selectors shared by the Files and Live tabs."""

from __future__ import annotations

from typing import Optional

from PySide6.QtWidgets import QComboBox, QFormLayout

from speech2note.config import LANGUAGE_NAMES, SUGGESTED_MODELS

AUTO_LANGUAGE_LABEL = "Auto-detect"


def make_language_combo() -> QComboBox:
    """A combo with "Auto-detect" and every Whisper language by full name (``currentData`` = code or None)."""
    combo = QComboBox()
    combo.addItem(AUTO_LANGUAGE_LABEL, None)
    for code, name in sorted(LANGUAGE_NAMES.items(), key=lambda item: item[1]):
        combo.addItem(name, code)
    return combo


def select_language(combo: QComboBox, code: Optional[str]) -> None:
    combo.setCurrentIndex(max(combo.findData(code), 0))


class EngineChoices:
    """A model combo (editable, to allow a local directory) and a language combo."""

    def __init__(self) -> None:
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.addItems(SUGGESTED_MODELS)
        self.language_combo = make_language_combo()

    def add_to(self, form: QFormLayout, language_label: str = "Language:") -> None:
        form.addRow("Model:", self.model_combo)
        form.addRow(language_label, self.language_combo)

    @property
    def model(self) -> str:
        return self.model_combo.currentText().strip()

    @model.setter
    def model(self, value: str) -> None:
        self.model_combo.setCurrentText(value)

    @property
    def language(self) -> Optional[str]:
        return self.language_combo.currentData()

    @language.setter
    def language(self, code: Optional[str]) -> None:
        select_language(self.language_combo, code)

    def set_enabled(self, enabled: bool) -> None:
        self.model_combo.setEnabled(enabled)
        self.language_combo.setEnabled(enabled)
