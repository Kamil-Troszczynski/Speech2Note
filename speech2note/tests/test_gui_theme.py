"""The orange-on-white theme: assets exist, the style sheet is complete and gets applied."""

from __future__ import annotations

import re

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QLabel

from gui_support import Harness  # noqa: E402
from speech2note.gui import theme


def test_every_referenced_icon_exists():
    urls = re.findall(r"url\(([^)]+)\)", theme.stylesheet())
    assert urls
    for url in urls:
        assert theme.Path(url).is_file(), url


def test_stylesheet_has_no_unfilled_placeholders():
    assert "$" not in theme.stylesheet()


def test_widgets_and_bars_use_different_oranges():
    assert theme.WIDGET != theme.BAR


def test_apply_theme_sets_fusion_and_the_stylesheet(qapp):
    previous = (qapp.styleSheet(), qapp.palette())
    try:
        theme.apply_theme(qapp)
        assert "QProgressBar::chunk" in qapp.styleSheet()
        qapp.setStyleSheet("")  # the style sheet wraps the style in an unnamed proxy
        assert qapp.style().name() == "fusion"
    finally:
        qapp.setStyleSheet(previous[0])
        qapp.setPalette(previous[1])


def test_start_buttons_are_primary_and_header_is_shown(qtbot, tmp_path, fake_factory):
    harness = Harness(tmp_path, fake_factory)
    try:
        window = harness.window()
        assert window.files_tab.start_button.property(theme.ROLE_PROPERTY) == theme.PRIMARY
        assert window.live_tab.start_button.property(theme.ROLE_PROPERTY) == theme.PRIMARY
        assert window.findChild(QLabel, "appHeader") is not None
    finally:
        harness.close_all()
