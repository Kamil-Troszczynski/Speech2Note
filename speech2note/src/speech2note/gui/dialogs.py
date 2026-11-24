"""Message boxes behind a small interface so tests can avoid modal dialogs."""

from __future__ import annotations

from typing import Optional, Protocol

from PySide6.QtWidgets import QMessageBox, QWidget


class Dialogs(Protocol):
    """User-facing notifications and confirmations."""

    def error(self, title: str, message: str) -> None: ...

    def info(self, title: str, message: str) -> None: ...

    def confirm(self, title: str, message: str) -> bool: ...


class QtDialogs:
    """``Dialogs`` implemented with ``QMessageBox``."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        self._parent = parent

    def error(self, title: str, message: str) -> None:
        QMessageBox.critical(self._parent, title, message)

    def info(self, title: str, message: str) -> None:
        QMessageBox.information(self._parent, title, message)

    def confirm(self, title: str, message: str) -> bool:
        answer = QMessageBox.question(self._parent, title, message)
        return answer == QMessageBox.StandardButton.Yes
