"""Visual theme: white surfaces with muted orange accents.

Two orange families keep the hierarchy readable: a deeper burnt orange for interactive
widgets (buttons, check boxes, focus rings) and a softer amber for bars (header, tabs,
progress and level bars, table header, scroll bars).
"""

from __future__ import annotations

from pathlib import Path
from string import Template

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QLayout, QPushButton

ASSETS_DIR = Path(__file__).with_name("assets")

# Widgets: buttons, check boxes, focus.
WIDGET = "#C8622A"
WIDGET_HOVER = "#B2551F"
WIDGET_PRESSED = "#954619"
# Bars: header, tab indicator, progress, table header, scroll bars.
BAR = "#E8964F"
BAR_SOFT = "#FBE8D6"
BAR_TRACK = "#FDF4EC"
# Neutrals.
WHITE = "#FFFFFF"
SURFACE = "#FFFBF7"
BORDER = "#EBDACB"
SELECTION = "#FCE3CC"
TEXT = "#3B2F28"
MUTED = "#8C7B6F"
DISABLED_BG = "#F1E6DC"
DISABLED_TEXT = "#B4A497"
# Muted status colours (table status column).
STATUS_DONE = "#6E8B6B"
STATUS_FAILED = "#B4544B"
STATUS_ACTIVE = WIDGET
STATUS_MUTED = MUTED

PAGE_MARGIN, PAGE_SPACING = 16, 10

ROLE_PROPERTY = "role"
PRIMARY = "primary"
SECONDARY = "secondary"

_STYLESHEET = Template("""
QWidget { color: $text; font-size: 10pt; }
QMainWindow, QDialog, QTabWidget > QWidget { background: $white; }

QLabel#appHeader {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 $bar, stop:1 $widget);
    color: $white; font-size: 15pt; font-weight: 600; padding: 12px 18px;
}
QLabel#sectionLabel { color: $muted; font-weight: 600; }

QTabWidget::pane { border: none; border-top: 1px solid $border; }
QTabBar::tab {
    background: $white; color: $muted; padding: 8px 22px; margin-right: 2px;
    border: none; border-bottom: 3px solid transparent;
}
QTabBar::tab:hover { color: $text; background: $bar_track; }
QTabBar::tab:selected { color: $text; font-weight: 600; border-bottom: 3px solid $bar; }

QPushButton {
    background: $white; color: $widget; border: 1px solid $widget;
    border-radius: 6px; padding: 6px 14px;
}
QPushButton:hover { background: $bar_track; }
QPushButton:pressed { background: $selection; }
QPushButton:disabled { color: $disabled_text; border-color: $border; background: $white; }
QPushButton[role="primary"] { background: $widget; color: $white; font-weight: 600; padding: 6px 22px; }
QPushButton[role="primary"]:hover { background: $widget_hover; border-color: $widget_hover; }
QPushButton[role="primary"]:pressed { background: $widget_pressed; border-color: $widget_pressed; }
QPushButton[role="primary"]:disabled { background: $disabled_bg; border-color: $disabled_bg; color: $disabled_text; }

QLineEdit, QSpinBox, QComboBox, QPlainTextEdit {
    background: $white; border: 1px solid $border; border-radius: 5px; padding: 4px 6px;
    selection-background-color: $selection; selection-color: $text;
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus { border-color: $widget; }
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled { background: $surface; color: $disabled_text; }
QComboBox::drop-down, QSpinBox::up-button, QSpinBox::down-button { border: none; width: 18px; }
QComboBox::down-arrow, QSpinBox::down-arrow { image: url($arrow_down); width: 10px; height: 10px; }
QSpinBox::up-arrow { image: url($arrow_up); width: 10px; height: 10px; }
QComboBox QAbstractItemView {
    background: $white; border: 1px solid $border;
    selection-background-color: $selection; selection-color: $text;
}

QCheckBox { spacing: 8px; }
QCheckBox::indicator {
    width: 16px; height: 16px; border: 1px solid $border; border-radius: 4px; background: $white;
}
QCheckBox::indicator:hover { border-color: $widget; }
QCheckBox::indicator:checked { background: $widget; border-color: $widget; image: url($check); }
QCheckBox::indicator:disabled { background: $disabled_bg; border-color: $border; }

QGroupBox {
    background: $surface; border: 1px solid $border; border-radius: 8px;
    margin-top: 14px; padding: 12px 10px 8px 10px;
}
QGroupBox::title {
    subcontrol-origin: margin; left: 12px; padding: 0 6px;
    color: $widget; font-weight: 600;
}

QTableWidget {
    background: $white; border: 1px solid $border; border-radius: 6px;
    gridline-color: $bar_track; alternate-background-color: $surface;
    selection-background-color: $selection; selection-color: $text;
}
QHeaderView::section {
    background: $bar_soft; color: $text; font-weight: 600;
    border: none; border-bottom: 2px solid $bar; padding: 6px 8px;
}
QTableCornerButton::section { background: $bar_soft; border: none; }

QProgressBar {
    background: $bar_track; border: 1px solid $border; border-radius: 6px;
    text-align: center; min-height: 18px;
}
QProgressBar::chunk { background: $bar; border-radius: 5px; }

QScrollBar:vertical { background: $white; width: 10px; margin: 0; }
QScrollBar:horizontal { background: $white; height: 10px; margin: 0; }
QScrollBar::handle { background: $bar_soft; border-radius: 5px; min-height: 24px; min-width: 24px; }
QScrollBar::handle:hover { background: $bar; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }

QToolTip { background: $white; color: $text; border: 1px solid $bar; padding: 4px; }
""")


def stylesheet() -> str:
    """The application style sheet with the palette and icon paths filled in."""
    return _STYLESHEET.substitute(
        widget=WIDGET, widget_hover=WIDGET_HOVER, widget_pressed=WIDGET_PRESSED,
        bar=BAR, bar_soft=BAR_SOFT, bar_track=BAR_TRACK,
        white=WHITE, surface=SURFACE, border=BORDER, selection=SELECTION,
        text=TEXT, muted=MUTED, disabled_bg=DISABLED_BG, disabled_text=DISABLED_TEXT,
        check=_asset_url("check.svg"), arrow_down=_asset_url("arrow-down.svg"),
        arrow_up=_asset_url("arrow-up.svg"),
    )


def apply_theme(app: QApplication) -> None:
    """Use the Fusion style (identical on every OS) with the orange-on-white theme."""
    app.setStyle("Fusion")
    app.setPalette(_palette())
    app.setStyleSheet(stylesheet())


def style_page(layout: QLayout) -> None:
    """Shared margins and spacing of the tab pages."""
    layout.setContentsMargins(PAGE_MARGIN, PAGE_MARGIN - 4, PAGE_MARGIN, PAGE_MARGIN - 4)
    layout.setSpacing(PAGE_SPACING)


def set_role(button: QPushButton, role: str) -> None:
    """Tag a button as ``primary`` (filled) or ``secondary`` (outlined)."""
    button.setProperty(ROLE_PROPERTY, role)


def _asset_url(name: str) -> str:
    # Qt style sheets expect forward slashes, also on Windows.
    return (ASSETS_DIR / name).as_posix()


def _palette() -> QPalette:
    """Light palette so native dark themes do not leak into the white surfaces."""
    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: WHITE,
        QPalette.ColorRole.WindowText: TEXT,
        QPalette.ColorRole.Base: WHITE,
        QPalette.ColorRole.AlternateBase: SURFACE,
        QPalette.ColorRole.Text: TEXT,
        QPalette.ColorRole.Button: WHITE,
        QPalette.ColorRole.ButtonText: TEXT,
        QPalette.ColorRole.Highlight: SELECTION,
        QPalette.ColorRole.HighlightedText: TEXT,
        QPalette.ColorRole.ToolTipBase: WHITE,
        QPalette.ColorRole.ToolTipText: TEXT,
        QPalette.ColorRole.PlaceholderText: MUTED,
        QPalette.ColorRole.Link: WIDGET,
    }
    for role, color in roles.items():
        palette.setColor(role, QColor(color))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(DISABLED_TEXT))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(DISABLED_TEXT))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor(DISABLED_TEXT))
    return palette
