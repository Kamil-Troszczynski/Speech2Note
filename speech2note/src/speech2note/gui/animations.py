"""Subtle, reusable motion for the GUI: hover lift, label fades, smooth bars and a drop zone.

Everything runs through ``Tween`` so one switch controls it all: ``set_enabled(False)`` (or the
``SPEECH2NOTE_NO_ANIMATIONS`` environment variable) makes every transition instant, which keeps
tests deterministic. Helpers never keep more than one animation per widget and always remove
graphics effects they added, because Qt allows a single effect per widget and nested effects can
render badly.
"""

from __future__ import annotations

import os
from typing import Callable, Optional, Tuple

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QRect, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QLabel,
    QProgressBar,
    QPushButton,
    QWidget,
)

from speech2note.gui.theme import BAR, BAR_TRACK, BORDER, DISABLED_TEXT, MUTED, TEXT, WIDGET

NO_ANIMATIONS_ENV = "SPEECH2NOTE_NO_ANIMATIONS"
HOVER_MS = 150
FADE_MS = 200
LABEL_FADE_MS = 220
LABEL_FADE_START = 0.35
PROGRESS_MS = 300
LEVEL_MS = 80
HIGHLIGHT_MS = 180
PULSE_MS = 1000
PULSE_MIN_ALPHA = 0.3
PULSE_DOT_SIZE = 10

BUTTON_GROW = (4, 2)  # extra width / height while hovered, spread evenly around the button
BUTTON_SHADOW = (18.0, 3.0, 110)  # blur radius, vertical offset, alpha at full lift
CARD_SHADOW = (28.0, 4.0, 95)
CARD_REST = 0.5  # share of the full card shadow that is always visible

_enabled = os.environ.get(NO_ANIMATIONS_ENV, "").strip().lower() not in {"1", "true", "yes", "on"}


def is_enabled() -> bool:
    """Whether transitions are animated."""
    return _enabled


def set_enabled(enabled: bool) -> None:
    """Turn every animation on or off; when off all durations are zero."""
    global _enabled
    _enabled = enabled


def duration(ms: int) -> int:
    """``ms`` while animations are on, 0 (instant) otherwise."""
    return ms if _enabled else 0


def blend(start: QColor, end: QColor, t: float) -> QColor:
    """Linear mix of two colours (alpha included); ``t`` of 0 gives ``start``."""
    t = max(0.0, min(1.0, t))
    channels = (
        round(a + (b - a) * t)
        for a, b in zip(start.getRgb(), end.getRgb())
    )
    return QColor(*channels)


class Tween(QObject):
    """A float that glides to a target and reports every step to ``apply``."""

    def __init__(self, parent: QObject, apply: Callable[[float], None], start: float = 0.0,
                 finished: Optional[Callable[[], None]] = None,
                 easing: QEasingCurve.Type = QEasingCurve.Type.OutCubic) -> None:
        super().__init__(parent)
        self.value = start
        self._apply = apply
        self._finished = finished
        self._animation = QVariantAnimation(self)
        self._animation.setEasingCurve(easing)
        self._animation.valueChanged.connect(lambda v: self._set(float(v)))
        self._animation.finished.connect(self._done)

    @property
    def running(self) -> bool:
        return self._animation.state() == QVariantAnimation.State.Running

    def go(self, end: float, ms: int) -> None:
        """Glide to ``end`` in ``ms`` milliseconds (instantly when animations are off)."""
        self._animation.stop()
        ms = duration(ms)
        if ms == 0 or end == self.value:
            self.snap(end)
            return
        self._animation.setDuration(ms)
        self._animation.setStartValue(self.value)
        self._animation.setEndValue(end)
        self._animation.start()

    def snap(self, value: float) -> None:
        """Jump to ``value`` without animating."""
        self._animation.stop()
        self._set(value)
        self._done()

    def _set(self, value: float) -> None:
        self.value = value
        self._apply(value)

    def _done(self) -> None:
        if self._finished is not None:
            self._finished()


class HoverLift(QObject):
    """Event filter: the widget grows a little and gains a soft orange shadow on hover.

    Growth moves the widget's geometry outward around its layout slot, so neighbours never
    shift. ``rest`` is the share of the shadow kept when not hovered (0 = no resting shadow,
    in which case the effect is removed again after the transition).
    """

    def __init__(self, widget: QWidget, grow: Tuple[int, int] = BUTTON_GROW,
                 shadow: Tuple[float, float, int] = BUTTON_SHADOW, rest: float = 0.0,
                 ms: int = HOVER_MS) -> None:
        super().__init__(widget)
        self._widget = widget
        self._grow = grow
        self._blur, self._offset, self._alpha = shadow
        self._rest = rest
        self._ms = ms
        self._effect: Optional[QGraphicsDropShadowEffect] = None
        self._base = widget.geometry()
        self._tween = Tween(self, self._apply)
        widget.installEventFilter(self)
        if rest > 0:
            self._apply(0.0)

    @property
    def lift(self) -> float:
        """Current hover progress, 0 (rest) to 1 (fully lifted)."""
        return self._tween.value

    @property
    def has_shadow(self) -> bool:
        return self._effect is not None

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        kind = event.type()
        if kind == QEvent.Type.Enter and self._widget.isEnabled():
            if self._tween.value == 0:
                self._base = self._widget.geometry()
            self._tween.go(1.0, self._ms)
        elif kind == QEvent.Type.Leave:
            self._tween.go(0.0, self._ms)
        elif kind == QEvent.Type.Hide or (kind == QEvent.Type.EnabledChange
                                          and not self._widget.isEnabled()):
            self._tween.snap(0.0)
        elif kind in (QEvent.Type.Resize, QEvent.Type.Move):
            self._rebase()
        return False

    def _insets(self, lift: float) -> Tuple[int, int]:
        return round(self._grow[0] / 2 * lift), round(self._grow[1] / 2 * lift)

    def _grown(self, lift: float) -> QRect:
        dx, dy = self._insets(lift)
        return self._base.adjusted(-dx, -dy, dx, dy)

    def _rebase(self) -> None:
        """The layout moved the widget: remember its slot, minus any growth in progress."""
        geometry = self._widget.geometry()
        if geometry == self._grown(self._tween.value):
            return  # our own resize
        dx, dy = self._insets(self._tween.value)
        self._base = geometry.adjusted(dx, dy, -dx, -dy)

    def _apply(self, lift: float) -> None:
        self._apply_shadow(lift)
        self._apply_geometry(lift)

    def _apply_shadow(self, lift: float) -> None:
        strength = self._rest + (1.0 - self._rest) * lift
        if strength <= 0:
            if self._effect is not None:
                self._effect = None
                self._widget.setGraphicsEffect(None)
            return
        if self._effect is None:
            self._effect = QGraphicsDropShadowEffect()
            self._widget.setGraphicsEffect(self._effect)
        color = QColor(WIDGET)
        color.setAlpha(round(self._alpha * strength))
        try:
            self._effect.setColor(color)
            self._effect.setBlurRadius(self._blur * strength)
            self._effect.setOffset(0, self._offset * strength)
        except RuntimeError:  # Qt already deleted the effect while the widget was torn down
            self._effect = None

    def _apply_geometry(self, lift: float) -> None:
        if self._grow == (0, 0) or not self._widget.isVisible():
            return
        self._widget.setGeometry(self._grown(lift))


class FadeIn(QObject):
    """Fade a widget in with a temporary opacity effect that is removed when done."""

    def __init__(self, widget: QWidget, ms: int = FADE_MS, start: float = 0.0) -> None:
        super().__init__(widget)
        self._widget = widget
        self._ms = ms
        self._start = start
        self._effect: Optional[QGraphicsOpacityEffect] = None
        self._tween = Tween(self, self._apply, finished=self._clear)

    @property
    def active(self) -> bool:
        return self._effect is not None

    def play(self) -> None:
        """Restart the fade (does nothing while animations are off)."""
        if duration(self._ms) == 0:
            return
        if self._effect is None:
            self._effect = QGraphicsOpacityEffect()
            self._widget.setGraphicsEffect(self._effect)
        self._tween.snap(self._start)  # below 1, so _clear leaves the effect in place
        self._tween.go(1.0, self._ms)

    def _apply(self, opacity: float) -> None:
        if self._effect is not None:
            try:
                self._effect.setOpacity(opacity)
            except RuntimeError:  # deleted together with the widget
                self._effect = None

    def _clear(self) -> None:
        if self._effect is not None and self._tween.value >= 1.0:
            self._effect = None
            self._widget.setGraphicsEffect(None)


class FadingLabel(QLabel):
    """A label whose text briefly fades in whenever it changes."""

    def __init__(self, text: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self._fade = FadeIn(self, LABEL_FADE_MS, LABEL_FADE_START)

    def setText(self, text: str) -> None:
        changed = text != self.text()
        super().setText(text)
        if changed and self.isVisible():
            self._fade.play()


class SmoothProgressBar(QProgressBar):
    """Progress bar that glides to new values; ``value()`` reports the target immediately."""

    def __init__(self, parent: Optional[QWidget] = None, ms: int = PROGRESS_MS) -> None:
        super().__init__(parent)
        self._ms = ms
        self._target = super().value()
        self._tween = Tween(self, self._paint_value, start=float(self._target))

    def value(self) -> int:
        return self._target

    def setValue(self, value: int) -> None:
        if not self.minimum() <= value <= self.maximum():
            return
        self._target = value
        self._tween.go(float(value), self._ms if self.isVisible() else 0)

    def setRange(self, minimum: int, maximum: int) -> None:
        super().setRange(minimum, maximum)
        self._sync()

    def reset(self) -> None:
        super().reset()
        self._sync()

    def _sync(self) -> None:
        self._target = super().value()
        self._tween.snap(float(self._target))

    def _paint_value(self, value: float) -> None:
        super().setValue(round(value))


class PulseDot(QWidget):
    """A small dot that gently pulses while work is running and hides when idle."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._alpha = 1.0
        self.setFixedSize(PULSE_DOT_SIZE + 4, PULSE_DOT_SIZE + 4)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._animation = QVariantAnimation(self)
        self._animation.setDuration(PULSE_MS)
        self._animation.setLoopCount(-1)
        self._animation.setKeyValueAt(0.0, PULSE_MIN_ALPHA)
        self._animation.setKeyValueAt(0.5, 1.0)
        self._animation.setKeyValueAt(1.0, PULSE_MIN_ALPHA)
        self._animation.setEasingCurve(QEasingCurve.Type.InOutSine)
        self._animation.valueChanged.connect(self._set_alpha)
        self.setToolTip("Working…")
        self.hide()

    @property
    def pulsing(self) -> bool:
        return self._animation.state() == QVariantAnimation.State.Running

    def set_active(self, active: bool) -> None:
        """Show and pulse while ``active``; hide and stop otherwise."""
        if active:
            self.show()
            if is_enabled():
                self._animation.start()
        else:
            self._animation.stop()
            self._alpha = 1.0
            self.hide()

    def paintEvent(self, _event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(WIDGET)
        color.setAlphaF(self._alpha)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(self.rect().center(), PULSE_DOT_SIZE // 2, PULSE_DOT_SIZE // 2)

    def _set_alpha(self, value: float) -> None:
        self._alpha = float(value)
        self.update()


class DropOverlay(QWidget):
    """Empty-state / drop-zone illustration drawn over a table viewport.

    Visible while the table is empty or a drag hovers the window; a smooth highlight (amber
    dashed border and tint) shows that a drop will be accepted. It never takes mouse input.
    """

    TITLE = "Drop audio or video files here"
    TITLE_ACTIVE = "Release to add the files"
    HINT = "or use Add files… / Add folder…"
    MARGIN = 12
    GLYPH_SIZE = 44
    MIN_HEIGHT_FOR_GLYPH = 110

    def __init__(self, viewport: QWidget) -> None:
        super().__init__(viewport)
        self._viewport = viewport
        self._empty = True
        self._active = False
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._tween = Tween(self, lambda _v: self.update(), finished=self._sync_visibility)
        viewport.installEventFilter(self)
        self.setGeometry(viewport.rect())
        self._sync_visibility()

    @property
    def highlight(self) -> float:
        return self._tween.value

    @property
    def is_empty_state(self) -> bool:
        return self._empty

    @property
    def is_active(self) -> bool:
        return self._active

    def set_empty(self, empty: bool) -> None:
        """Whether the table has no rows (shows the placeholder)."""
        self._empty = empty
        self._sync_visibility()
        self.update()

    def set_active(self, active: bool) -> None:
        """Highlight the drop area while a drag hovers the window."""
        self._active = active
        self._sync_visibility()
        self._tween.go(1.0 if active else 0.0, HIGHLIGHT_MS)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if obj is self._viewport and event.type() == QEvent.Type.Resize:
            self.setGeometry(self._viewport.rect())
        return False

    def _sync_visibility(self) -> None:
        visible = self._empty or self._active or self._tween.value > 0
        self.setVisible(visible)
        if visible:
            self.raise_()  # row widgets (language combos) are created later and would sit on top

    def paintEvent(self, _event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        h = self._tween.value
        frame = QRectF(self.rect()).adjusted(self.MARGIN, self.MARGIN, -self.MARGIN, -self.MARGIN)
        self._paint_frame(painter, frame, h)
        if frame.height() >= self.MIN_HEIGHT_FOR_GLYPH:
            self._paint_content(painter, frame, h)

    def _paint_frame(self, painter: QPainter, frame: QRectF, h: float) -> None:
        tint = QColor(BAR_TRACK)
        tint.setAlphaF(h * (1.0 if self._empty else 0.92))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(tint)
        painter.drawRoundedRect(frame, 12, 12)
        pen = QPen(blend(QColor(BORDER), QColor(BAR), h), 2)
        pen.setStyle(Qt.PenStyle.CustomDashLine)
        pen.setDashPattern([5, 4])
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(frame, 12, 12)

    def _paint_content(self, painter: QPainter, frame: QRectF, h: float) -> None:
        title_font = self.font()
        title_font.setPointSizeF(title_font.pointSizeF() + 3)
        title_font.setWeight(title_font.Weight.DemiBold)
        hint_font = self.font()
        title_h = round(QFontMetricsF(title_font).height())
        hint_h = round(QFontMetricsF(hint_font).height())
        gap = 12
        total = self.GLYPH_SIZE + gap + title_h + 4 + hint_h
        top = frame.center().y() - total / 2
        self._paint_glyph(painter, frame.center().x(), top, h)
        text_top = top + self.GLYPH_SIZE + gap
        painter.setFont(title_font)
        painter.setPen(blend(QColor(TEXT), QColor(WIDGET), h))
        flags = Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop
        title = self.TITLE_ACTIVE if self._active else self.TITLE
        painter.drawText(QRectF(frame.left(), text_top, frame.width(), title_h), flags, title)
        painter.setFont(hint_font)
        painter.setPen(QColor(MUTED))
        painter.drawText(QRectF(frame.left(), text_top + title_h + 4, frame.width(), hint_h), flags, self.HINT)

    def _paint_glyph(self, painter: QPainter, center_x: float, top: float, h: float) -> None:
        """A tray with a down arrow; the arrow dips as the highlight grows."""
        size = self.GLYPH_SIZE
        left = center_x - size / 2
        color = blend(QColor(DISABLED_TEXT), QColor(BAR), h)
        pen = QPen(color, 3)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        tray = QPainterPath()
        tray.moveTo(left + 2, top + size * 0.62)
        tray.lineTo(left + 2, top + size - 2)
        tray.lineTo(left + size - 2, top + size - 2)
        tray.lineTo(left + size - 2, top + size * 0.62)
        painter.drawPath(tray)
        dip = 4 * h
        arrow = QPainterPath()
        arrow.moveTo(center_x, top + 2 + dip)
        arrow.lineTo(center_x, top + size * 0.62 + dip)
        arrow.moveTo(center_x - 9, top + size * 0.62 - 9 + dip)
        arrow.lineTo(center_x, top + size * 0.62 + dip)
        arrow.lineTo(center_x + 9, top + size * 0.62 - 9 + dip)
        painter.drawPath(arrow)


def install_button_lift(root: QWidget) -> None:
    """Give every push button below ``root`` the hover lift (once per button)."""
    for button in root.findChildren(QPushButton):
        if button.findChild(HoverLift, options=Qt.FindChildOption.FindDirectChildrenOnly) is None:
            HoverLift(button)


def install_card_lift(card: QWidget) -> None:
    """Give a card (group box) a resting soft shadow that intensifies on hover."""
    if card.findChild(HoverLift, options=Qt.FindChildOption.FindDirectChildrenOnly) is None:
        HoverLift(card, grow=(0, 0), shadow=CARD_SHADOW, rest=CARD_REST)
