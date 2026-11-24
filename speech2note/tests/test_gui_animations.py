"""Animations: hover lift, tab fade, smooth bars, drop zone and the global switch."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QMimeData, QPointF, QSettings, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QProgressBar,
    QPushButton,
    QWidget,
)

from speech2note.gui import animations  # noqa: E402
from speech2note.gui.animations import (  # noqa: E402
    DropOverlay,
    FadeIn,
    FadingLabel,
    HoverLift,
    PulseDot,
    SmoothProgressBar,
)
from speech2note.gui.files_tab import COL_STATUS, status_color  # noqa: E402
from speech2note.gui.main_window import MainWindow  # noqa: E402
from speech2note.gui.services import Services  # noqa: E402
from speech2note.hardware import HardwareInfo  # noqa: E402
from gui_support import FakeDialogs  # noqa: E402


@pytest.fixture
def animated():
    """Run the test with real (timed) animations."""
    previous = animations.is_enabled()
    animations.set_enabled(True)
    yield
    animations.set_enabled(previous)


@pytest.fixture
def window(qtbot, tmp_path):
    services = Services(detect_hardware=lambda: HardwareInfo(cpu_cores=2, ram_available_mb=4000),
                        list_devices=lambda: [])
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    win = MainWindow(services, settings, FakeDialogs())
    qtbot.addWidget(win)
    win.show()
    return win


class _BusyJob:
    """Stands in for a running ``BatchJob`` (only what shutdown needs)."""

    def cancel(self) -> None: ...

    def wait(self) -> None: ...


def _send(widget: QWidget, kind: QEvent.Type) -> None:
    QApplication.sendEvent(widget, QEvent(kind))


def _button(qtbot) -> QPushButton:
    button = QPushButton("Go")
    qtbot.addWidget(button)
    button.show()
    return button


def _drag_enter(window: MainWindow, tmp_path: Path) -> None:
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(tmp_path))])
    event = QDragEnterEvent(QPointF(1, 1).toPoint(), Qt.DropAction.CopyAction, mime,
                            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    window.dragEnterEvent(event)


def test_switch_makes_durations_instant():
    previous = animations.is_enabled()
    try:
        animations.set_enabled(False)
        assert animations.duration(300) == 0 and not animations.is_enabled()
        animations.set_enabled(True)
        assert animations.duration(300) == 300
    finally:
        animations.set_enabled(previous)


def test_test_suite_runs_with_animations_off():
    assert not animations.is_enabled()


def test_hover_lift_adds_a_shadow_and_removes_it_after_leave(qtbot, animated):
    button = _button(qtbot)
    lift = HoverLift(button)

    _send(button, QEvent.Type.Enter)
    qtbot.waitUntil(lambda: isinstance(button.graphicsEffect(), QGraphicsDropShadowEffect), timeout=2000)
    qtbot.waitUntil(lambda: lift.lift == 1.0, timeout=2000)
    assert button.graphicsEffect().blurRadius() > 0

    _send(button, QEvent.Type.Leave)
    qtbot.waitUntil(lambda: lift.lift == 0.0, timeout=2000)
    assert button.graphicsEffect() is None and not lift.has_shadow


def test_hover_lift_grows_around_the_layout_slot_and_restores_it(qtbot, animated):
    holder = QWidget()
    qtbot.addWidget(holder)
    button = QPushButton("Go")
    layout = QHBoxLayout(holder)
    layout.addWidget(button)
    layout.addWidget(QPushButton("Neighbour"))
    holder.show()
    qtbot.waitExposed(holder)
    slot = button.geometry()
    lift = HoverLift(button, grow=(6, 4))

    _send(button, QEvent.Type.Enter)
    qtbot.waitUntil(lambda: lift.lift == 1.0, timeout=2000)
    grown = button.geometry()
    assert grown.width() == slot.width() + 6 and grown.height() == slot.height() + 4
    assert grown.center() == slot.center()

    _send(button, QEvent.Type.Leave)
    qtbot.waitUntil(lambda: lift.lift == 0.0, timeout=2000)
    assert button.geometry() == slot


def test_hover_lift_is_instant_when_animations_are_off(qtbot):
    button = _button(qtbot)
    lift = HoverLift(button)

    _send(button, QEvent.Type.Enter)
    assert lift.lift == 1.0 and lift.has_shadow
    _send(button, QEvent.Type.Leave)
    assert lift.lift == 0.0 and button.graphicsEffect() is None


def test_disabled_buttons_do_not_lift(qtbot):
    button = _button(qtbot)
    button.setEnabled(False)
    lift = HoverLift(button)

    _send(button, QEvent.Type.Enter)

    assert lift.lift == 0.0 and button.graphicsEffect() is None


def test_main_window_buttons_all_get_one_hover_filter(window):
    buttons = window.findChildren(QPushButton)

    assert buttons
    for button in buttons:
        assert len(button.findChildren(HoverLift, options=Qt.FindChildOption.FindDirectChildrenOnly)) == 1


def test_cards_keep_a_resting_shadow_that_intensifies_on_hover(window):
    card = window.files_tab.settings_group
    effect = card.graphicsEffect()
    assert isinstance(effect, QGraphicsDropShadowEffect)
    resting = effect.blurRadius()

    _send(card, QEvent.Type.Enter)
    assert card.graphicsEffect().blurRadius() > resting
    _send(card, QEvent.Type.Leave)
    assert card.graphicsEffect().blurRadius() == pytest.approx(resting)


def test_fade_in_leaves_no_opacity_effect_behind(qtbot, animated):
    widget = QWidget()
    qtbot.addWidget(widget)
    widget.show()
    fade = FadeIn(widget, ms=60)

    fade.play()
    assert isinstance(widget.graphicsEffect(), QGraphicsOpacityEffect) and fade.active
    qtbot.waitUntil(lambda: widget.graphicsEffect() is None, timeout=2000)
    assert not fade.active


def test_fade_in_can_restart_mid_flight(qtbot, animated):
    widget = QWidget()
    qtbot.addWidget(widget)
    widget.show()
    fade = FadeIn(widget, ms=80)

    fade.play()
    qtbot.wait(20)
    fade.play()

    qtbot.waitUntil(lambda: widget.graphicsEffect() is None, timeout=2000)


def test_tab_change_never_puts_an_effect_on_pages(window, qtbot, animated):
    """Regression: a page-wide opacity fade left stale pixels of the previous tab on screen."""
    for page in (window.live_tab, window.system_tab, window.files_tab):
        window.tabs.setCurrentWidget(page)
        qtbot.wait(30)
        assert all(window.tabs.widget(i).graphicsEffect() is None for i in range(window.tabs.count()))


def test_tab_change_without_animations_adds_no_effect(window):
    window.tabs.setCurrentWidget(window.live_tab)

    assert window.live_tab.graphicsEffect() is None


def test_progress_value_is_the_target_immediately_and_paints_gradually(qtbot, animated):
    bar = SmoothProgressBar(ms=120)
    qtbot.addWidget(bar)
    bar.show()
    bar.setRange(0, 10)

    bar.setValue(8)

    assert bar.value() == 8
    qtbot.waitUntil(lambda: painted_value(bar) == 8, timeout=2000)


def painted_value(bar: SmoothProgressBar) -> int:
    """The value Qt actually paints (``value()`` reports the target)."""
    return QProgressBar.value(bar)


def test_progress_ignores_out_of_range_values_and_resets_on_new_range(qtbot):
    bar = SmoothProgressBar()
    qtbot.addWidget(bar)
    bar.setRange(0, 5)
    bar.setValue(3)

    bar.setValue(9)
    assert bar.value() == 3 and painted_value(bar) == 3

    bar.setRange(0, 2)  # Qt resets a value that falls outside the new range
    assert bar.value() == painted_value(bar)


def test_progress_is_exact_when_animations_are_off(qtbot):
    bar = SmoothProgressBar()
    qtbot.addWidget(bar)
    bar.setRange(0, 4)

    bar.setValue(4)

    assert bar.value() == 4 and painted_value(bar) == 4


def test_status_label_text_is_immediate_and_fade_cleans_up(qtbot, animated):
    label = FadingLabel("one")
    qtbot.addWidget(label)
    label.show()

    label.setText("two")

    assert label.text() == "two"
    assert isinstance(label.graphicsEffect(), QGraphicsOpacityEffect)
    qtbot.waitUntil(lambda: label.graphicsEffect() is None, timeout=2000)


def test_empty_state_shows_for_an_empty_table_and_hides_after_adding_a_file(window, tmp_path):
    zone = window.files_tab.drop_zone
    assert zone.isVisible() and zone.is_empty_state

    sample = tmp_path / "a.wav"
    sample.write_bytes(b"x")
    window.files_tab.add_paths([sample])
    assert not zone.isVisible()

    window.files_tab.table.setRowCount(0)
    assert zone.isVisible()


def test_empty_state_covers_the_table_viewport_and_ignores_the_mouse(window):
    zone = window.files_tab.drop_zone

    assert zone.geometry() == window.files_tab.table.viewport().rect()
    assert zone.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)


def test_drag_over_the_window_highlights_the_drop_area_until_it_leaves(window, tmp_path):
    zone = window.files_tab.drop_zone

    _drag_enter(window, tmp_path)
    assert zone.is_active and zone.highlight == 1.0

    window.dragLeaveEvent(QDragLeaveEvent())
    assert not zone.is_active and zone.highlight == 0.0 and zone.isVisible()


def test_highlight_animates_when_enabled(window, tmp_path, qtbot, animated):
    zone = window.files_tab.drop_zone

    _drag_enter(window, tmp_path)
    assert zone.is_active
    qtbot.waitUntil(lambda: zone.highlight == 1.0, timeout=2000)
    window.dragLeaveEvent(QDragLeaveEvent())
    qtbot.waitUntil(lambda: zone.highlight == 0.0, timeout=2000)


def test_drop_resets_the_highlight_and_hides_the_placeholder_for_new_files(window, tmp_path):
    sample = tmp_path / "a.wav"
    sample.write_bytes(b"x")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(sample))])
    _drag_enter(window, tmp_path)

    event = QDropEvent(QPointF(1, 1), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier)
    window.dropEvent(event)

    zone = window.files_tab.drop_zone
    assert not zone.is_active and not zone.isVisible()


def test_no_highlight_while_busy(window, tmp_path):
    tab = window.files_tab
    tab._job = _BusyJob()  # busy: drops are refused
    try:
        _drag_enter(window, tmp_path)
        assert not tab.drop_zone.is_active
    finally:
        tab._job = None


def test_pulse_dot_runs_only_while_active(qtbot, animated):
    dot = PulseDot()
    qtbot.addWidget(dot)
    assert not dot.isVisible()

    dot.set_active(True)
    assert dot.isVisible() and dot.pulsing
    dot.set_active(False)
    assert not dot.isVisible() and not dot.pulsing


def test_pulse_dot_is_static_without_animations(qtbot):
    dot = PulseDot()
    qtbot.addWidget(dot)

    dot.set_active(True)

    assert dot.isVisible() and not dot.pulsing


def test_busy_indicators_follow_the_running_state(window):
    window.files_tab._set_running(True)
    assert window.files_tab.busy_dot.isVisible()
    window.files_tab._set_running(False)
    assert not window.files_tab.busy_dot.isVisible()


def test_status_column_uses_muted_colours(window, tmp_path):
    sample = tmp_path / "a.wav"
    sample.write_bytes(b"x")
    tab = window.files_tab
    tab.add_paths([sample])

    assert status_color("Queued") is None
    tab._set_row(sample, "Failed", "boom")
    assert tab.table.item(0, COL_STATUS).foreground().color() == status_color("Failed")
    tab._set_row(sample, "Queued", "")
    assert tab.table.item(0, COL_STATUS).data(Qt.ItemDataRole.ForegroundRole) is None
