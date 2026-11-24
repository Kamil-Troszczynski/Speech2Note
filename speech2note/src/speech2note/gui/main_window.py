"""Main window: three tabs, drag & drop, persistent settings, safe closing."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import QMimeData, QSettings
from PySide6.QtGui import QCloseEvent, QDragEnterEvent, QDragLeaveEvent, QDropEvent
from PySide6.QtWidgets import QLabel, QMainWindow, QTabWidget, QVBoxLayout, QWidget

from speech2note.gui.animations import install_button_lift, install_card_lift
from speech2note.gui.dialogs import Dialogs, QtDialogs
from speech2note.gui.files_tab import FilesTab
from speech2note.gui.live_tab import LiveTab
from speech2note.gui.services import Services
from speech2note.gui.settings import SettingsStore
from speech2note.gui.system_tab import SystemTab

WINDOW_TITLE = "Speech2Note"


def paths_from_mime(mime: QMimeData) -> List[Path]:
    """Local file paths carried by a drag & drop payload."""
    return [Path(url.toLocalFile()) for url in mime.urls() if url.isLocalFile()]


class MainWindow(QMainWindow):
    """Hosts the tabs; owns settings persistence and the close confirmation."""

    def __init__(
        self,
        services: Optional[Services] = None,
        settings: Optional[QSettings] = None,
        dialogs: Optional[Dialogs] = None,
    ) -> None:
        super().__init__()
        services = services or Services()
        self._dialogs = dialogs or QtDialogs(self)
        self._store = SettingsStore(settings or QSettings("Speech2Note", "Speech2Note"))
        self.files_tab = FilesTab(services, self._dialogs)
        self.live_tab = LiveTab(services, self._dialogs)
        self.system_tab = SystemTab(services)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.files_tab, "Files")
        self.tabs.addTab(self.live_tab, "Live")
        self.tabs.addTab(self.system_tab, "System")
        self.setCentralWidget(self._build_central())
        self._add_motion()
        self.setWindowTitle(WINDOW_TITLE)
        self.setAcceptDrops(True)
        self.resize(900, 780)
        self._restore()

    def _build_central(self) -> QWidget:
        header = QLabel(WINDOW_TITLE)
        header.setObjectName("appHeader")
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(header)
        layout.addWidget(self.tabs, 1)
        return central

    def _add_motion(self) -> None:
        """Hover lift on buttons and cards.

        Tab pages deliberately get no fade: an opacity effect on a whole page stacks with the
        children's shadow effects and leaves stale pixels of the previous tab on screen (X11).
        """
        install_button_lift(self)
        install_card_lift(self.files_tab.settings_group)
        install_card_lift(self.system_tab.card)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls() and not self._is_busy():
            event.acceptProposedAction()
            self.files_tab.set_drop_active(True)
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self.files_tab.set_drop_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self.files_tab.set_drop_active(False)
        if self._is_busy():
            event.ignore()
            return
        self.tabs.setCurrentWidget(self.files_tab)
        self.files_tab.add_paths(paths_from_mime(event.mimeData()))
        event.acceptProposedAction()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._is_busy() and not self._dialogs.confirm(
            "Work in progress", "Transcription is still running. Cancel it and quit?"
        ):
            event.ignore()
            return
        self.files_tab.shutdown()
        self.live_tab.shutdown()
        self._persist()
        event.accept()

    def _is_busy(self) -> bool:
        return self.files_tab.is_busy() or self.live_tab.is_busy()

    def _restore(self) -> None:
        self.files_tab.apply_settings(self._store.load_files())
        self.live_tab.apply_settings(self._store.load_live())
        geometry = self._store.load_geometry()
        if geometry is not None:
            self.restoreGeometry(geometry)

    def _persist(self) -> None:
        self._store.save_files(self.files_tab.current_settings())
        self._store.save_live(self.live_tab.current_settings())
        self._store.save_geometry(self.saveGeometry())
