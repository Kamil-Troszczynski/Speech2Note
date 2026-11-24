"""GUI entry point (``speech2note-gui`` / ``python -m speech2note.gui``)."""

from __future__ import annotations

import argparse
import ctypes.util
import os
import sys
import tempfile
from pathlib import Path
from typing import Optional, Sequence

INSTALL_HINT = "The desktop app requires PySide6. Install it with: pip install speech2note[gui]"
XCB_CURSOR_HINT = (
    "The desktop app needs the system library libxcb-cursor0 (required by Qt 6.5+ on X11). "
    "Install it with: sudo apt install libxcb-cursor0 (Fedora: sudo dnf install xcb-util-cursor)"
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="speech2note-gui", description="Speech2Note desktop app.")
    parser.add_argument("--smoke-test", action="store_true",
                        help="open the window, then exit immediately (for CI)")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Start the application; returns the process exit code."""
    args = build_parser().parse_args(argv)
    try:
        from PySide6.QtWidgets import QApplication

        from speech2note.gui.main_window import MainWindow
        from speech2note.gui.theme import apply_theme
    except ImportError:
        print(INSTALL_HINT, file=sys.stderr)
        return 1
    if _missing_xcb_cursor():
        print(XCB_CURSOR_HINT, file=sys.stderr)
        return 1
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("Speech2Note")
    apply_theme(app)
    if args.smoke_test:
        return _smoke_test(MainWindow)
    window = MainWindow()
    window.show()
    return app.exec()


def _missing_xcb_cursor() -> bool:
    """True when Qt would abort on Linux/X11 because libxcb-cursor is not installed.

    Qt fails with a core dump in that case, so we check first and print a hint instead.
    """
    if not sys.platform.startswith("linux"):
        return False
    platform = os.environ.get("QT_QPA_PLATFORM", "")
    uses_xcb = platform.startswith("xcb") or (not platform and not os.environ.get("WAYLAND_DISPLAY"))
    return uses_xcb and ctypes.util.find_library("xcb-cursor") is None


def _smoke_test(window_class: type) -> int:
    """Open the window with throw-away settings, check the engine imports, and close."""
    from PySide6.QtCore import QSettings

    with tempfile.TemporaryDirectory() as scratch:
        settings = QSettings(str(Path(scratch) / "smoke.ini"), QSettings.Format.IniFormat)
        window = window_class(settings=settings)
        window.show()
        _check_engine_imports()
        print("Speech2Note GUI smoke test OK")
        window.close()
    return 0


def _check_engine_imports() -> None:
    """Fail fast if the speech engine cannot be imported (e.g. a broken frozen build)."""
    import ctranslate2  # noqa: F401
    import faster_whisper  # noqa: F401
