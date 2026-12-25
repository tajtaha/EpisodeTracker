"""EpisodeTracker - Qt (PySide6) front end.

The original CustomTkinter app (main.py) is kept as a fallback. This module
reuses the database, filename parsing, PotPlayer monitoring and resume logic
through core.py, but paints the interface with native Qt widgets.

Visual design follows the ReelMark dark Material-style mockups (watch log,
libraries and profile) with bundled fonts in assets/fonts.
"""

import calendar
import ctypes
import hashlib
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import (
    QAbstractAnimation,
    QByteArray,
    QAbstractTableModel,
    QEasingCurve,
    QEvent,
    QItemSelectionModel,
    QModelIndex,
    QObject,
    QParallelAnimationGroup,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    QSortFilterProxyModel,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QFont,
    QFontDatabase,
    QFontMetrics,
    QIcon,
    QIconEngine,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

import artwork
import core

APP_NAME = core.APP_NAME
APP_VERSION = core.APP_VERSION
APP_USER_MODEL_ID = "EpisodeTracker"
FROZEN = bool(getattr(sys, "frozen", False))
SOURCE_DIR = Path(__file__).resolve().parent
# Read-only resources (fonts, icon) ship inside the bundle; writable data
# (database, artwork cache, logs) lives beside the script or in the exe's data dir.
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", SOURCE_DIR))
DATA_DIR = core.app_data_dir()
SCRIPT_PATH = Path(sys.executable).resolve() if FROZEN else Path(__file__).resolve()
ICON_PATH = BUNDLE_DIR / "episodetracker.ico"
DB_PATH = DATA_DIR / "episodetracker.db"
FONT_DIR = BUNDLE_DIR / "assets" / "fonts"

# ---------- ReelMark dark palette + accent presets ----------
# Backgrounds and neutral type stay constant so every accent feels like the
# same app. Everything that carries the accent hue (buttons, selected pills,
# outlines, links, tints, focus rings) is refreshed by set_accent_tokens().
BG = "#15121B"
SURFACE_LOW = "#1D1A23"
SURFACE = "#211E27"
SURFACE_HIGH = "#2C2832"
SURFACE_HIGHEST = "#37333D"
SURFACE_LOWEST = "#100D15"
ON_SURFACE = "#E7E0ED"
MUTED = "#B9AAB7"
SECONDARY = "#FFB95F"
SECONDARY_CONTAINER = "#EE9800"
ON_SECONDARY_CONTAINER = "#5B3800"
TERTIARY_CONTAINER = "#00836C"
ON_TERTIARY_CONTAINER = "#EEFFF7"
TERTIARY_TEXT = "#6EE7C8"

# Defaults (Crimson) so function defaults and early paint code are valid before
# the accent table below is applied.
ON_SURFACE_VARIANT = "#E5BDBE"
OUTLINE = "#5C3F40"
OUTLINE_SOFT = "#3B2D37"
OUTLINE_HOVER = "#7A5458"
SEPARATOR = "#3A2B34"
PRIMARY = "#E11D48"
PRIMARY_HOVER = "#F43F5E"
PRIMARY_PRESSED = "#BE123C"
ON_PRIMARY = "#FFFAF9"
LINK = "#FFB3B6"
LINK_HOVER = "#FFD1D3"
CARD_HOVER = "#24202B"
CARD_SELECTED = "#2E2833"
BORDER_SELECTED = "#A84A65"
DISABLED_PRIMARY_BG = "#4A2532"
DISABLED_PRIMARY_FG = "#B99AA3"

DEFAULT_ACCENT = "crimson"

ACCENT_PRESETS = {
    "crimson": {
        "label": "Crimson",
        "primary": "#E11D48", "hover": "#F43F5E", "pressed": "#BE123C",
        "on_primary": "#FFFAF9", "link": "#FFB3B6", "link_hover": "#FFD1D3",
        "variant": "#E5BDBE", "outline": "#5C3F40",
        "outline_soft": "#3B2D37", "outline_hover": "#7A5458",
        "separator": "#3A2B34", "card_hover": "#24202B",
        "selected": "#2E2833", "selected_border": "#A84A65",
        "disabled_bg": "#4A2532", "disabled_fg": "#B99AA3",
        "placeholder": (
            ("#3A1622", "#7B1E3C"), ("#291E3D", "#55327A"),
            ("#133029", "#1C6657"), ("#3A2816", "#8A551B"),
            ("#1C2842", "#375686"), ("#2E1B2E", "#77305C"),
        ),
    },
    "rose": {
        "label": "Rose",
        "primary": "#DB2777", "hover": "#EC4899", "pressed": "#BE185D",
        "on_primary": "#FFF7FB", "link": "#F9A8D4", "link_hover": "#FBCFE8",
        "variant": "#F0C4D8", "outline": "#5C3A50",
        "outline_soft": "#3D2A3B", "outline_hover": "#7E4D6B",
        "separator": "#392A37",
    },
    "violet": {
        "label": "Violet",
        "primary": "#8B5CF6", "hover": "#A78BFA", "pressed": "#7C3AED",
        "on_primary": "#FCFAFF", "link": "#C4B5FD", "link_hover": "#DDD6FE",
        "variant": "#D9C8F2", "outline": "#4E4166",
        "outline_soft": "#342C47", "outline_hover": "#6D5A91",
        "separator": "#322B44",
    },
    "indigo": {
        "label": "Indigo",
        "primary": "#4F7CFF", "hover": "#6B93FF", "pressed": "#3D63E0",
        "on_primary": "#F8FAFF", "link": "#A8C1FF", "link_hover": "#C9D8FF",
        "variant": "#C3CEEE", "outline": "#3D4867",
        "outline_soft": "#2C3348", "outline_hover": "#566591",
        "separator": "#2B3244",
    },
    "sky": {
        "label": "Sky",
        "primary": "#0284C7", "hover": "#0EA5E9", "pressed": "#0369A1",
        "on_primary": "#F7FCFF", "link": "#7DD3FC", "link_hover": "#BAE6FD",
        "variant": "#BBD9EA", "outline": "#355369",
        "outline_soft": "#283B4A", "outline_hover": "#4E7896",
        "separator": "#293A47",
    },
    "teal": {
        "label": "Teal",
        "primary": "#0F766E", "hover": "#14B8A6", "pressed": "#115E59",
        "on_primary": "#F6FFFD", "link": "#5EEAD4", "link_hover": "#99F6E4",
        "variant": "#B9D9D2", "outline": "#355752",
        "outline_soft": "#283D3B", "outline_hover": "#4E7C75",
        "separator": "#293B39",
    },
    "emerald": {
        "label": "Emerald",
        "primary": "#047857", "hover": "#10B981", "pressed": "#065F46",
        "on_primary": "#F5FFFA", "link": "#6EE7B7", "link_hover": "#A7F3D0",
        "variant": "#B9DCCB", "outline": "#345A4A",
        "outline_soft": "#273F35", "outline_hover": "#4D806A",
        "separator": "#283C34",
    },
    "amber": {
        "label": "Amber",
        "primary": "#F59E0B", "hover": "#FBBF24", "pressed": "#D97706",
        "on_primary": "#241500", "link": "#FCD34D", "link_hover": "#FDE68A",
        "variant": "#E2C9A2", "outline": "#5E4A2E",
        "outline_soft": "#3E3222", "outline_hover": "#846940",
        "separator": "#3A3023",
    },
}
ACCENT_NAMES = tuple(ACCENT_PRESETS)
_PLACEHOLDER_COMPANIONS = (
    ("#291E3D", "#55327A"), ("#133029", "#1C6657"), ("#3A2816", "#8A551B"),
    ("#1C2842", "#375686"), ("#2E1B2E", "#77305C"),
)
CURRENT_ACCENT = DEFAULT_ACCENT


def _hex_to_rgb(value):
    text = str(value).lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))


def _mix_hex(color_a, color_b, amount):
    """Blend two hex colors (0 = color_a, 1 = color_b) without Qt."""
    a = _hex_to_rgb(color_a)
    b = _hex_to_rgb(color_b)
    t = max(0.0, min(1.0, float(amount)))
    return "#{:02X}{:02X}{:02X}".format(
        *(int(round(x + (y - x) * t)) for x, y in zip(a, b)))


def normalize_accent(name):
    key = str(name or "").strip().casefold()
    return key if key in ACCENT_PRESETS else DEFAULT_ACCENT


def accent_label(name):
    return ACCENT_PRESETS[normalize_accent(name)]["label"]


def accent_color(name):
    return ACCENT_PRESETS[normalize_accent(name)]["primary"]


def _resolved_accent(key):
    spec = dict(ACCENT_PRESETS[key])
    primary = spec["primary"]
    spec.setdefault("card_hover", _mix_hex(SURFACE_LOW, primary, 0.10))
    spec.setdefault("selected", _mix_hex(SURFACE, primary, 0.22))
    spec.setdefault("selected_border", _mix_hex(primary, ON_SURFACE, 0.18))
    spec.setdefault("disabled_bg", _mix_hex(SURFACE, primary, 0.34))
    spec.setdefault("disabled_fg", _mix_hex(MUTED, primary, 0.12))
    if "placeholder" not in spec:
        spec["placeholder"] = (
            (_mix_hex(BG, primary, 0.30), _mix_hex(BG, primary, 0.64)),
        ) + _PLACEHOLDER_COMPANIONS
    return spec


def set_accent_tokens(name):
    """Switch the module-wide accent tokens; returns the canonical key."""
    global CURRENT_ACCENT, PRIMARY, PRIMARY_HOVER, PRIMARY_PRESSED, ON_PRIMARY
    global LINK, LINK_HOVER, ON_SURFACE_VARIANT, OUTLINE, OUTLINE_SOFT
    global OUTLINE_HOVER, SEPARATOR, CARD_HOVER, CARD_SELECTED, BORDER_SELECTED
    global DISABLED_PRIMARY_BG, DISABLED_PRIMARY_FG, BADGE_STYLES
    global PLACEHOLDER_PALETTES
    key = normalize_accent(name)
    spec = _resolved_accent(key)
    CURRENT_ACCENT = key
    PRIMARY = spec["primary"]
    PRIMARY_HOVER = spec["hover"]
    PRIMARY_PRESSED = spec["pressed"]
    ON_PRIMARY = spec["on_primary"]
    LINK = spec["link"]
    LINK_HOVER = spec["link_hover"]
    ON_SURFACE_VARIANT = spec["variant"]
    OUTLINE = spec["outline"]
    OUTLINE_SOFT = spec["outline_soft"]
    OUTLINE_HOVER = spec["outline_hover"]
    SEPARATOR = spec["separator"]
    CARD_HOVER = spec["card_hover"]
    CARD_SELECTED = spec["selected"]
    BORDER_SELECTED = spec["selected_border"]
    DISABLED_PRIMARY_BG = spec["disabled_bg"]
    DISABLED_PRIMARY_FG = spec["disabled_fg"]
    BADGE_STYLES = {
        "warn": (SECONDARY_CONTAINER, ON_SECONDARY_CONTAINER),
        "ok": (TERTIARY_CONTAINER, ON_TERTIARY_CONTAINER),
        "neutral": (SURFACE_HIGHEST, ON_SURFACE_VARIANT),
        "accent": (PRIMARY, ON_PRIMARY),
        "soft": (SURFACE_HIGH, ON_SURFACE_VARIANT),
    }
    PLACEHOLDER_PALETTES = tuple(spec["placeholder"])
    return key

DISPLAY_FAMILY = "Wix Madefor Display"
BODY_FAMILY = "Radio Canada Big"
MONO_FAMILY = "Spline Sans Mono"
ICON_FAMILY = "Material Symbols Outlined"

BADGE_STYLES = {
    "warn": (SECONDARY_CONTAINER, ON_SECONDARY_CONTAINER),
    "ok": (TERTIARY_CONTAINER, ON_TERTIARY_CONTAINER),
    "neutral": (SURFACE_HIGHEST, ON_SURFACE_VARIANT),
    "accent": (PRIMARY, ON_PRIMARY),
    "soft": (SURFACE_HIGH, ON_SURFACE_VARIANT),
}

PLACEHOLDER_PALETTES = (
    ("#3A1622", "#7B1E3C"),
    ("#291E3D", "#55327A"),
    ("#133029", "#1C6657"),
    ("#3A2816", "#8A551B"),
    ("#1C2842", "#375686"),
    ("#2E1B2E", "#77305C"),
)

set_accent_tokens(DEFAULT_ACCENT)

_FONT_APP = None
_FONTS_LOADED = False
_FONT_CACHE = {}


def load_fonts():
    """Register the bundled design fonts with Qt (idempotent per QApplication)."""
    global _FONT_APP, _FONTS_LOADED
    app = QApplication.instance()
    if _FONTS_LOADED and _FONT_APP is app:
        return
    if FONT_DIR.is_dir():
        for path in sorted(FONT_DIR.glob("*.ttf")):
            QFontDatabase.addApplicationFont(str(path))
    _FONT_APP = app
    _FONTS_LOADED = True
    _FONT_CACHE.clear()


def ui_font(family, px, weight=400, spacing=None):
    key = (family, int(px), int(weight), spacing)
    cached = _FONT_CACHE.get(key)
    if cached is None:
        cached = QFont(family)
        cached.setPixelSize(int(px))
        cached.setWeight(QFont.Weight(weight))
        if spacing is not None:
            cached.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, float(spacing))
        _FONT_CACHE[key] = cached
    return cached


def icon_font(size, fill=False):
    key = ("icon", int(size), bool(fill))
    cached = _FONT_CACHE.get(key)
    if cached is None:
        cached = QFont(ICON_FAMILY)
        cached.setPixelSize(int(size))
        if fill:
            try:
                cached.setVariableAxis(QFont.Tag("FILL"), 1.0)
            except Exception:  # noqa: BLE001
                pass
        _FONT_CACHE[key] = cached
    return cached


# ---------- motion / animation toolkit ----------

MOTION_FAST = 120
MOTION_NORMAL = 180
MOTION_SLOW = 300


def _system_animations_enabled():
    """Honour the Windows "Show animations" switch and test overrides."""
    for name in ("EPISODETRACKER_DISABLE_ANIMATIONS", "EPISODETRACKER_REDUCE_MOTION"):
        value = os.environ.get(name, "").strip().casefold()
        if value and value not in ("0", "false", "no", "off"):
            return False
    if sys.platform == "win32":
        try:
            enabled = ctypes.c_int(1)
            # SPI_GETCLIENTAREAANIMATION = 0x1042
            if ctypes.windll.user32.SystemParametersInfoW(
                    0x1042, 0, ctypes.byref(enabled), 0):
                return bool(enabled.value)
        except Exception:  # noqa: BLE001
            pass
    return True


class _MotionSettings:
    def __init__(self):
        self._enabled = None

    def enabled(self):
        if self._enabled is None:
            self._enabled = _system_animations_enabled()
        return self._enabled

    def refresh(self):
        self._enabled = None
        return self.enabled()


MOTION = _MotionSettings()


def animations_enabled():
    return MOTION.enabled()


def blend_color(color_a, color_b, amount):
    """Interpolate two QColor-compatible values, including alpha."""
    t = max(0.0, min(1.0, float(amount or 0.0)))
    a = QColor(color_a)
    b = QColor(color_b)
    if t <= 0.0:
        return a
    if t >= 1.0:
        return b
    return QColor(
        int(round(a.red() + (b.red() - a.red()) * t)),
        int(round(a.green() + (b.green() - a.green()) * t)),
        int(round(a.blue() + (b.blue() - a.blue()) * t)),
        int(round(a.alpha() + (b.alpha() - a.alpha()) * t)),
    )


class ValueAnimator(QObject):
    """Small reusable float animator with a change callback.

    When motion is disabled (Windows setting, env override, or no event loop)
    it snaps straight to the target, so layout, tests and screenshots never
    depend on animation timing.
    """

    def __init__(self, parent=None, on_change=None, duration=MOTION_NORMAL,
                 easing=QEasingCurve.Type.OutCubic, initial=0.0):
        super().__init__(parent)
        self._value = float(initial)
        self._target = float(initial)
        self._on_change = on_change
        self._duration = int(duration)
        self._animation = QVariantAnimation(self)
        self._animation.setDuration(self._duration)
        self._animation.setEasingCurve(easing)
        self._animation.valueChanged.connect(self._handle)

    @property
    def value(self):
        return self._value

    def _handle(self, value):
        try:
            self._value = float(value)
        except (TypeError, ValueError):
            self._value = 0.0
        if callable(self._on_change):
            self._on_change(self._value)

    def set_value(self, value):
        self._animation.stop()
        self._target = float(value)
        self._value = self._target
        if callable(self._on_change):
            self._on_change(self._value)

    def animate_to(self, target, duration=None):
        target = float(target)
        self._target = target
        if not animations_enabled():
            self.set_value(target)
            return
        if abs(target - self._value) < 0.0005:
            return
        self._animation.stop()
        self._animation.setDuration(int(duration if duration is not None else self._duration))
        self._animation.setStartValue(float(self._value))
        self._animation.setEndValue(target)
        self._animation.start()
        # Kick the first frame out immediately so fast interactions never sit
        # frozen for a frame while Qt's animation timer spins up.
        self._animation.setCurrentTime(1)

    def stop(self):
        self._animation.stop()


class _PageTransitionOverlay(QWidget):
    """Paints a snapshot of the outgoing page while it fades and slides away.

    A plain QPainter blend avoids QGraphicsOpacityEffect on a full-window
    pixmap, which otherwise renders the whole page through an offscreen
    effect surface on every animation frame.
    """

    def __init__(self, parent, snapshot, slide):
        super().__init__(parent)
        self._snapshot = snapshot
        self._slide = int(slide)
        self._progress = 0.0
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setGeometry(parent.rect())

    def set_progress(self, value):
        try:
            progress = float(value)
        except (TypeError, ValueError):
            progress = 0.0
        self._progress = max(0.0, min(1.0, progress))
        self.update()

    def paintEvent(self, event):
        progress = max(0.0, min(1.0, self._progress))
        opacity = 1.0 - progress
        if opacity <= 0.004:
            return
        painter = QPainter(self)
        painter.setOpacity(opacity)
        dx = int(round(-self._slide * progress))
        painter.drawPixmap(dx, 0, self._snapshot)


class AnimatedStackedWidget(QStackedWidget):
    """QStackedWidget with a crisp cross-fade / micro-slide on page changes.

    The new page becomes current immediately (so tests and shortcuts see it at
    once); a snapshot of the old page fades away above it for ~150 ms. The
    snapshot ignores mouse events, so the UI is interactive during the fade.
    """

    DURATION = 150
    SLIDE = 12

    def __init__(self, parent=None):
        super().__init__(parent)
        self._overlay = None
        self._overlay_group = None

    def _finish_overlay(self):
        group = self._overlay_group
        overlay = self._overlay
        self._overlay_group = None
        self._overlay = None
        if group is not None:
            try:
                group.stop()
            except RuntimeError:
                pass
        if overlay is not None:
            try:
                overlay.hide()
                overlay.deleteLater()
            except RuntimeError:
                pass

    def _overlay_done(self, overlay, group):
        if self._overlay is not overlay:
            return
        self._overlay = None
        self._overlay_group = None
        try:
            overlay.hide()
            overlay.deleteLater()
        except RuntimeError:
            pass

    def setCurrentWidget(self, widget):
        target = self.indexOf(widget)
        if target < 0:
            return
        previous = self.currentWidget()
        if previous is widget:
            return
        forward = target >= self.currentIndex()
        animate = (
            animations_enabled()
            and self.isVisible()
            and previous is not None
            and previous.isVisible()
            and self.width() > 100
            and self.height() > 100
            and not self.window().isMinimized()
        )
        self._finish_overlay()
        if not animate:
            super().setCurrentWidget(widget)
            return
        try:
            snapshot = previous.grab()
        except Exception:  # noqa: BLE001
            super().setCurrentWidget(widget)
            return
        super().setCurrentWidget(widget)
        overlay = _PageTransitionOverlay(
            self, snapshot, self.SLIDE if forward else -self.SLIDE)
        overlay.show()
        overlay.raise_()
        animation = QVariantAnimation(overlay)
        animation.setDuration(self.DURATION)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.valueChanged.connect(overlay.set_progress)
        animation.finished.connect(
            lambda o=overlay, g=animation: self._overlay_done(o, g))
        self._overlay = overlay
        self._overlay_group = animation
        animation.start()
        animation.setCurrentTime(1)

    def resizeEvent(self, event):
        self._finish_overlay()
        super().resizeEvent(event)


class HoverTrackingMixin:
    """Smooth per-row hover progress for item views and their delegates.

    Delegates read ``view.hover_amount(index)`` to ease hover tints, borders
    and card lift in and out instead of snapping. With motion disabled it
    returns 1 for the hovered item, matching Qt's instant hover state.
    """

    HOVER_DURATION = 150

    def _init_hover_tracking(self):
        self._hover_row = -1
        self._hover_model = None
        self._hover = ValueAnimator(
            self, self._hover_changed, self.HOVER_DURATION)
        self.entered.connect(self._hover_enter)
        self.viewport().installEventFilter(self)

    def _hover_enter(self, index):
        if index.isValid():
            self._set_hover(index.row(), index.model())
        else:
            self._clear_hover()

    def _set_hover(self, row, model):
        if row == self._hover_row and model is self._hover_model:
            return
        self._hover_row = row
        self._hover_model = model
        if animations_enabled():
            self._hover.set_value(0.0)
            self._hover.animate_to(1.0, self.HOVER_DURATION)
        else:
            self._hover.set_value(1.0)
        self.viewport().update()

    def _clear_hover(self):
        if self._hover_row < 0:
            return
        self._hover_row = -1
        self._hover_model = None
        self._hover.set_value(0.0)
        self.viewport().update()

    def _hover_changed(self, value):
        if self._hover_row >= 0:
            self.viewport().update()

    def hover_amount(self, index=None):
        if not animations_enabled():
            return 1.0
        if index is None:
            return self._hover.value
        if (self._hover_row < 0 or self._hover_model is not index.model()
                or index.row() != self._hover_row):
            return 0.0
        return self._hover.value

    def eventFilter(self, watched, event):
        if watched is self.viewport() and event.type() == QEvent.Type.Leave:
            self._clear_hover()
        return super().eventFilter(watched, event)


def hover_level(view, option, index):
    """Hover progress (0..1) for a delegate paint call."""
    if not (option.state & QStyle.StateFlag.State_MouseOver):
        return 0.0
    if not animations_enabled():
        return 1.0
    if view is None or not hasattr(view, "hover_amount"):
        return 1.0
    return view.hover_amount(index)


class ButtonMotionFilter(QObject):
    """Short press-pulse for ordinary QPushButtons (self-painted pills animate
    themselves). A temporary opacity effect is removed as soon as the pulse
    ends so text stays pixel-crisp at rest."""

    def eventFilter(self, watched, event):
        if (event.type() == QEvent.Type.MouseButtonPress
                and isinstance(watched, QAbstractButton)
                and not getattr(watched, "_self_animated", False)
                and animations_enabled()
                and watched.isEnabled()):
            self.pulse(watched)
        return False

    def pulse(self, button):
        try:
            if getattr(button, "_pulse_effect", None) is not None:
                return
            effect = QGraphicsOpacityEffect(button)
            effect.setOpacity(1.0)
            button._pulse_effect = effect
            button.setGraphicsEffect(effect)
            animation = QPropertyAnimation(effect, b"opacity", button)
            animation.setDuration(170)
            animation.setStartValue(1.0)
            animation.setKeyValueAt(0.35, 0.80)
            animation.setEndValue(1.0)
            animation.setEasingCurve(QEasingCurve.Type.OutCubic)

            def finish():
                try:
                    if button.graphicsEffect() is effect:
                        button.setGraphicsEffect(None)
                    button._pulse_effect = None
                except RuntimeError:
                    pass

            animation.finished.connect(finish)
            animation.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)
        except RuntimeError:
            pass


def install_button_motion(app):
    """Attach the press-pulse event filter once per QApplication."""
    if app is None:
        return None
    existing = getattr(app, "_et_button_motion", None)
    if existing is not None:
        try:
            existing.parent()
            return existing
        except RuntimeError:
            pass
    motion_filter = ButtonMotionFilter(app)
    app.installEventFilter(motion_filter)
    app._et_button_motion = motion_filter
    return motion_filter


class MotionButton(QPushButton):
    """QPushButton with eased hover / press colours painted by the button.

    The stylesheet still controls metrics and colours, but the button paints
    its own pill so hover and press transitions interpolate smoothly (Resume,
    Mark as watched, Back, the gear button and text links alike). Native
    behaviour (clicked, keyboard activation, icons and sizing) is untouched.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._self_animated = True
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._hover = ValueAnimator(self, lambda _v: self.update(), MOTION_FAST)
        self._press = ValueAnimator(self, lambda _v: self.update(), 90)
        self.pressed.connect(lambda: self._press.animate_to(1.0, 70))
        self.released.connect(lambda: self._press.animate_to(0.0, 190))

    def enterEvent(self, event):
        if self.isEnabled():
            self._hover.animate_to(1.0, 130)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover.animate_to(0.0, 170)
        self._press.animate_to(0.0, 140)
        super().leaveEvent(event)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.EnabledChange and not self.isEnabled():
            self._hover.set_value(0.0)
            self._press.set_value(0.0)
            self.update()
        super().changeEvent(event)

    def hideEvent(self, event):
        self._hover.set_value(0.0)
        self._press.set_value(0.0)
        super().hideEvent(event)

    def hover_level(self):
        return self._hover.value

    def press_level(self):
        return self._press.value

    def _paint_link(self):
        hover = self._hover.value
        press = self._press.value
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        if not self.isEnabled():
            color = QColor("#7D7280")
        else:
            color = blend_color(QColor(LINK), QColor(LINK_HOVER), max(hover, press))
            if press > 0.002:
                color = blend_color(color, QColor(ON_SURFACE), 0.20 * press)
        painter.setFont(self.font())
        amount = hover if self.isEnabled() else 0.0
        rect = self.rect()
        flags = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        painter.setPen(color)
        painter.drawText(rect, flags, self.text())
        if amount > 0.01:
            metrics = QFontMetrics(self.font())
            width = metrics.horizontalAdvance(self.text())
            x0 = float(rect.left())
            y = rect.center().y() + metrics.ascent() * 0.55
            pen = QColor(color)
            pen.setAlpha(int(round(190 * amount)))
            painter.setPen(QPen(pen, 1.4))
            painter.drawLine(QPointF(x0, y), QPointF(x0 + width * amount, y))
        painter.end()

    def paintEvent(self, event):
        variant = self.objectName()
        if variant == "linkButton":
            self._paint_link()
            return
        hover = max(0.0, min(1.0, self._hover.value))
        press = max(0.0, min(1.0, self._press.value))
        enabled = self.isEnabled()
        if not enabled:
            hover = press = 0.0
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if rect.width() <= 2 or rect.height() <= 2:
            return
        sink = 0.9 * press
        pill = rect.adjusted(sink, sink, -sink, -sink)
        radius = pill.height() / 2.0
        shape = rounded_path(pill, radius)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        border = None
        text_color = QColor(ON_SURFACE)
        if variant in ("primaryPill", "primaryPillSmall"):
            if enabled:
                fill = blend_color(
                    blend_color(QColor(PRIMARY), QColor(PRIMARY_HOVER), hover),
                    QColor(PRIMARY_PRESSED), press)
                text_color = QColor(ON_PRIMARY)
            else:
                fill = QColor(DISABLED_PRIMARY_BG)
                text_color = QColor(DISABLED_PRIMARY_FG)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fill)
            painter.drawPath(shape)
        elif variant == "secondaryPill":
            fill = QColor(SURFACE_HIGH)
            fill.setAlpha(int(round(255 * hover)))
            if fill.alpha() > 0:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(fill)
                painter.drawPath(shape)
            press_fill = QColor(SURFACE)
            press_fill.setAlpha(int(round(255 * press)))
            if press_fill.alpha() > 0:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(press_fill)
                painter.drawPath(shape)
            border = blend_color(
                QColor(OUTLINE) if enabled else QColor(OUTLINE_SOFT),
                QColor(OUTLINE_HOVER), hover if enabled else 0.0)
            if not enabled:
                text_color = QColor("#7D7280")
        elif variant == "backPill":
            fill = blend_color(
                blend_color(QColor(SURFACE_LOW), QColor(SURFACE_HIGH), hover),
                QColor(SURFACE), press)
            border = blend_color(
                QColor(OUTLINE_SOFT),
                QColor(OUTLINE) if enabled else QColor(OUTLINE_SOFT), hover)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fill)
            painter.drawPath(shape)
            if not enabled:
                text_color = QColor("#7D7280")
        else:
            # iconButton and any future plain pill button.
            fill = QColor(SURFACE_HIGH)
            fill.setAlpha(int(round(255 * hover)))
            if fill.alpha() > 0:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(fill)
                painter.drawPath(shape)
            press_fill = QColor(SURFACE)
            press_fill.setAlpha(int(round(255 * press)))
            if press_fill.alpha() > 0:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(press_fill)
                painter.drawPath(shape)
            border = blend_color(
                QColor(OUTLINE_SOFT),
                QColor(OUTLINE) if enabled else QColor(OUTLINE_SOFT), hover)
            if not enabled:
                text_color = QColor("#7D7280")
        if border is not None:
            painter.setPen(QPen(border, 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(shape)
        if self.hasFocus() and self.focusPolicy() != Qt.FocusPolicy.NoFocus and enabled:
            ring = QColor(LINK)
            ring.setAlpha(140)
            painter.setPen(QPen(ring, 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(rounded_path(pill.adjusted(1.2, 1.2, -1.2, -1.2), max(1.0, radius - 1.2)))

        # Icon + label, centred like the stylesheet did, inside the pill.
        font = self.font()
        painter.setFont(font)
        icon = self.icon()
        icon_size = self.iconSize()
        if icon_size.width() <= 0 or icon_size.height() <= 0:
            icon_size = QSize(18, 18)
        has_icon = not icon.isNull()
        label = self.text() or ""
        has_text = bool(label)
        metrics = QFontMetrics(font)
        gap = 6.0 if (has_icon and has_text) else 0.0
        icon_w = float(icon_size.width()) if has_icon else 0.0
        text_w = float(metrics.horizontalAdvance(label)) if has_text else 0.0
        total = icon_w + gap + text_w
        content = pill.adjusted(10.0, 0.0, -10.0, 0.0)
        x = content.left() + (content.width() - total) / 2.0
        if has_icon:
            iy = content.center().y() - icon_size.height() / 2.0
            icon.paint(
                painter,
                QRect(int(round(x)), int(round(iy)),
                      icon_size.width(), icon_size.height()),
                Qt.AlignmentFlag.AlignCenter,
                QIcon.Mode.Normal if enabled else QIcon.Mode.Disabled,
                QIcon.State.Off)
            x += icon_w + gap
        if has_text:
            painter.setPen(text_color)
            painter.drawText(
                QRectF(x, content.top(), text_w + 6.0, content.height()),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), label)
        painter.end()


class HoverCardFrame(QFrame):
    """A card that eases its hover highlight instead of snapping via QSS."""

    _RADII = {"seasonCard": 16.0, "seriesRow": 14.0}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._hover = ValueAnimator(self, lambda _v: self.update(), MOTION_FAST)

    def enterEvent(self, event):
        if self.isEnabled():
            self._hover.animate_to(1.0, 150)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover.animate_to(0.0, 190)
        super().leaveEvent(event)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.EnabledChange and not self.isEnabled():
            self._hover.set_value(0.0)
            self.update()
        super().changeEvent(event)

    def hover_level(self):
        return self._hover.value

    def paintEvent(self, event):
        super().paintEvent(event)
        level = self._hover.value
        radius = self._RADII.get(self.objectName())
        if level <= 0.003 or radius is None or not self.isEnabled():
            return
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if rect.width() <= 2 or rect.height() <= 2:
            return
        shape = rounded_path(rect, radius)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        fill = QColor(CARD_HOVER)
        fill.setAlpha(int(round(255 * level)))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawPath(shape)
        edge = QColor(OUTLINE)
        edge.setAlpha(int(round(255 * level)))
        painter.setPen(QPen(edge, 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(shape)
        painter.end()


def color_dot_icon(color, size=14, ring=None):
    """Crisp circular color swatch for menus (rendered at 2x for HiDPI)."""
    ratio = 2.0
    pixels = max(8, int(round(size * ratio)))
    pixmap = QPixmap(pixels, pixels)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    if ring:
        painter.setPen(QPen(QColor(ring), 2.0))
    else:
        painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    radius = pixels / 2.0 - (2.0 if ring else 1.0)
    painter.drawEllipse(QPointF(pixels / 2.0, pixels / 2.0), radius, radius)
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    return QIcon(pixmap)


def profile_bar_colors():
    """Accent-aware palette for the Profile page progress rows."""
    return (PRIMARY, TERTIARY_TEXT, SECONDARY, LINK, "#B79CFF", "#7FB2FF")


class GlyphIconEngine(QIconEngine):
    """Paints a single Material Symbols glyph as a crisp, DPR-aware QIcon."""

    def __init__(self, glyph, color=ON_SURFACE, size=18, fill=False):
        super().__init__()
        self.glyph = glyph
        self.color = QColor(color)
        self.size = int(size)
        self.fill = bool(fill)

    def clone(self):
        return GlyphIconEngine(self.glyph, QColor(self.color), self.size, self.fill)

    def _color_for(self, mode):
        color = QColor(self.color)
        if mode == QIcon.Mode.Disabled:
            color.setAlpha(92)
        elif mode in (QIcon.Mode.Active, QIcon.Mode.Selected):
            color = color.lighter(118)
        return color

    def _render(self, logical_size, scale, mode):
        width = max(1, int(round(logical_size.width() * scale)))
        height = max(1, int(round(logical_size.height() * scale)))
        pixmap = QPixmap(width, height)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.scale(scale, scale)
        painter.setPen(self._color_for(mode))
        painter.setFont(icon_font(self.size, self.fill))
        painter.drawText(
            QRectF(0, 0, logical_size.width(), logical_size.height()),
            int(Qt.AlignmentFlag.AlignCenter), self.glyph)
        painter.end()
        pixmap.setDevicePixelRatio(scale)
        return pixmap

    def pixmap(self, size, mode=QIcon.Mode.Normal, state=QIcon.State.Off):
        return self._render(QSize(size), 1.0, mode)

    def scaledPixmap(self, size, mode, state, scale=1.0):
        return self._render(QSize(size), max(0.5, float(scale or 1.0)), mode)

    def paint(self, painter, rect, mode, state):
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setPen(self._color_for(mode))
        painter.setFont(icon_font(self.size, self.fill))
        painter.drawText(QRectF(rect), int(Qt.AlignmentFlag.AlignCenter), self.glyph)
        painter.restore()


def glyph_icon(name, color=ON_SURFACE, size=18, fill=False):
    return QIcon(GlyphIconEngine(name, color, size, fill))


def clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.deleteLater()
            continue
        child = item.layout()
        if child is not None:
            clear_layout(child)


def _seed_number(seed, count):
    digest = hashlib.sha1(str(seed).encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % count


def initials(text):
    words = [word for word in re.split(r"[\s._-]+", str(text)) if word]
    letters = "".join(word[0].upper() for word in words[:2])
    return letters or "?"


RELEASE_TAGS = {
    "720p", "1080p", "2160p", "480p", "bluray", "brrip", "bdrip", "webrip",
    "webdl", "web", "x264", "x265", "h264", "h265", "hevc", "aac", "ac3",
    "eac3", "10bit", "8bit", "softsub", "hardsub", "donyayeserial", "pahe",
    "yts", "rarbg", "multi", "dual", "ddp", "dd",
}
QUALITY_LABELS = {
    "480p": "480p", "720p": "720p", "1080p": "1080p", "2160p": "2160p",
    "bluray": "BluRay", "brrip": "BRRip", "bdrip": "BDRip",
    "webrip": "WEBRip", "webdl": "WEB-DL", "web": "WEB",
    "x264": "x264", "h264": "x264", "x265": "x265", "h265": "x265",
    "hevc": "HEVC", "10bit": "10-bit",
}


def episode_caption(row):
    """Turn a release-style file name into a short, readable caption."""
    text = str(row.get("title") or "")
    series_words = [
        re.escape(word) for word in re.split(r"[\s._-]+", str(row.get("series") or ""))
        if word
    ]
    if series_words:
        text = re.sub(
            r"[\s._-]*".join(series_words), " ", text, flags=re.IGNORECASE)
    text = core.EPISODE_RE.sub(" ", text)
    title_words = []
    tags = []
    for token in (token for token in re.split(r"[\s._-]+", text) if token):
        lowered = token.casefold()
        if (lowered in RELEASE_TAGS
                or re.fullmatch(r"\d{3,4}p", lowered)
                or re.fullmatch(r"(?:x|h)26[45]", lowered)):
            quality = QUALITY_LABELS.get(lowered)
            if quality and quality not in tags:
                tags.append(quality)
        elif lowered not in {"sub", "eng", "jpn"}:
            title_words.append(token)
    if title_words:
        return " ".join(title_words)
    if tags:
        return " · ".join(tags)
    season = row.get("season")
    return f"Season {season}" if season is not None else "Episode"


def count_word(count, word, suffix="s"):
    return f"{count} {word}{'' if count == 1 else suffix}"


def format_span(milliseconds):
    """Compact human duration such as '1h 14m' or '32m'."""
    seconds = max(0, int((milliseconds or 0) // 1000))
    minutes = seconds // 60
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def compact_duration(milliseconds):
    seconds = max(0, int((milliseconds or 0) // 1000))
    minutes = seconds // 60
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h {minutes:02d}m"
    return f"{minutes}m"


def series_status(watched, total, in_progress=False):
    if total > 0 and watched >= total:
        return "watched"
    if watched > 0 or in_progress:
        return "watching"
    return "unwatched"


def status_badge_kind(status):
    return {"watching": "warn", "watched": "ok"}.get(status, "neutral")


def status_badge_text(status):
    return {"watching": "Watching", "watched": "Watched"}.get(status, "Not watched")


def rounded_path(rect, radius=12):
    path = QPainterPath()
    path.addRoundedRect(QRectF(rect), float(radius), float(radius))
    return path


def top_rounded_path(rect, radius=16):
    rect = QRectF(rect)
    r = float(radius)
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    path = QPainterPath()
    path.moveTo(x, y + h)
    path.lineTo(x, y + r)
    path.quadTo(x, y, x + r, y)
    path.lineTo(x + w - r, y)
    path.quadTo(x + w, y, x + w, y + r)
    path.lineTo(x + w, y + h)
    path.closeSubpath()
    return path


def paint_placeholder(painter, rect, seed, radius=12, text=""):
    """Paint a stable, on-theme gradient placeholder when art is missing."""
    rect = QRectF(rect)
    start, end = PLACEHOLDER_PALETTES[_seed_number(seed, len(PLACEHOLDER_PALETTES))]
    gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
    gradient.setColorAt(0.0, QColor(start))
    gradient.setColorAt(1.0, QColor(end))
    path = rounded_path(rect, radius)
    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.fillPath(path, QBrush(gradient))
    glare = QLinearGradient(rect.topLeft(), rect.topRight())
    glare.setColorAt(0.0, QColor(255, 255, 255, 26))
    glare.setColorAt(1.0, QColor(255, 255, 255, 0))
    painter.fillPath(path, QBrush(glare))
    if text:
        size = max(14, int(min(rect.width(), rect.height()) * 0.26))
        painter.setFont(ui_font(DISPLAY_FAMILY, size, 700))
        painter.setPen(QColor(255, 255, 255, 62))
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), text)
    painter.setPen(QPen(QColor(255, 255, 255, 20), 1))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(path)
    painter.restore()


def draw_cover(painter, pixmap, rect, radius=12, border=True):
    """Draw a pixmap cropped to fill a rounded rectangle.

    ``pixmap`` is expected to be tagged with the screen's device pixel ratio
    (as returned by ArtworkService.scaled), so when it already matches the
    rectangle it is blitted 1:1 without another resampling pass.
    """
    rect = QRectF(rect)
    path = rounded_path(rect, radius)
    painter.save()
    painter.setClipPath(path)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    logical = pixmap.deviceIndependentSize()
    if logical.width() > 0 and logical.height() > 0:
        scale = max(
            rect.width() / logical.width(),
            rect.height() / logical.height())
        painter.translate(rect.center())
        if abs(scale - 1.0) > 0.001:
            painter.scale(scale, scale)
        painter.drawPixmap(
            QPointF(-logical.width() / 2, -logical.height() / 2), pixmap)
    painter.restore()
    if border:
        painter.save()
        painter.setPen(QPen(QColor(255, 255, 255, 18), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        painter.restore()


def pill_width(text, font_obj, pad_x=11):
    return QFontMetrics(font_obj).horizontalAdvance(text) + pad_x * 2


def paint_pill(painter, rect, text, bg, fg, font_obj=None, pad_x=11):
    rect = QRectF(rect)
    font_obj = font_obj or ui_font(BODY_FAMILY, 12, 700)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(bg))
    radius = rect.height() / 2
    painter.drawRoundedRect(rect, radius, radius)
    painter.setFont(font_obj)
    painter.setPen(QColor(fg))
    painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), text)
    painter.restore()


def draw_status_badge(painter, right_x, top_y, status, height=24, pad_x=11,
                      font_obj=None):
    """Draw a status pill whose right edge sits at ``right_x``."""
    font_obj = font_obj or ui_font(BODY_FAMILY, 12, 700)
    text = status_badge_text(status)
    bg, fg = BADGE_STYLES[status_badge_kind(status)]
    width = pill_width(text, font_obj, pad_x)
    rect = QRectF(right_x - width, top_y, width, height)
    paint_pill(painter, rect, text, bg, fg, font_obj, pad_x)
    return rect


def paint_progress_bar(painter, rect, fraction, fill_color, track_color=SURFACE_HIGHEST):
    rect = QRectF(rect)
    if rect.width() <= 0 or rect.height() <= 0:
        return
    radius = rect.height() / 2
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(track_color))
    painter.drawRoundedRect(rect, radius, radius)
    fraction = max(0.0, min(1.0, float(fraction or 0.0)))
    if fraction > 0:
        width = min(rect.width(), max(rect.height(), rect.width() * fraction))
        fill = QRectF(rect.left(), rect.top(), width, rect.height())
        painter.setBrush(QColor(fill_color))
        painter.drawRoundedRect(fill, radius, radius)
    painter.restore()


class PillBadge(QWidget):
    """Rounded status badge with an optional leading dot."""

    def __init__(self, text="", kind="warn", dot=False, parent=None):
        super().__init__(parent)
        self._text = text or ""
        self._kind = kind
        self._dot = bool(dot)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._sync()

    def set_badge(self, text, kind="warn", dot=False):
        self._text = text or ""
        self._kind = kind
        self._dot = bool(dot)
        self._sync()

    @staticmethod
    def _font():
        return ui_font(BODY_FAMILY, 12, 700)

    def _sync(self):
        width = QFontMetrics(self._font()).horizontalAdvance(self._text) + 24
        if self._dot:
            width += 12
        self.setFixedSize(int(width), 24)
        self.updateGeometry()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect())
        bg, fg = BADGE_STYLES.get(self._kind, BADGE_STYLES["warn"])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(bg))
        painter.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        font_obj = self._font()
        painter.setFont(font_obj)
        x = 12.0
        if self._dot:
            painter.setBrush(QColor(fg))
            painter.drawEllipse(QPointF(x + 4, rect.center().y()), 4.0, 4.0)
            x += 12.0
        painter.setPen(QColor(fg))
        text_rect = QRectF(x, 0, rect.width() - x - 12, rect.height())
        painter.drawText(
            text_rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self._text)


class BrandBadge(QWidget):
    """Round mark used for the app brand and the profile avatar."""

    def __init__(self, glyph="movie", size=40, parent=None):
        super().__init__(parent)
        self.glyph = glyph
        self.radius_scale = 0.52
        self.setFixedSize(size, size)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(PRIMARY))
        painter.drawEllipse(rect)
        painter.setPen(QColor(ON_PRIMARY))
        painter.setFont(icon_font(int(rect.width() * self.radius_scale), fill=True))
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), self.glyph)


class ElidedLabel(QLabel):
    """Single-line label that elides its stored text to the available width."""

    def __init__(self, text="", mode=Qt.TextElideMode.ElideRight, parent=None):
        super().__init__(text, parent)
        self._full_text = text or ""
        self._mode = mode
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setToolTip(self._full_text)

    def setText(self, text):
        self._full_text = text or ""
        super().setText(self._full_text)
        self.setToolTip(self._full_text)

    def fullText(self):
        return self._full_text

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        rect = self.contentsRect()
        metrics = QFontMetrics(self.font())
        elided = metrics.elidedText(self._full_text, self._mode, rect.width())
        painter.setFont(self.font())
        painter.setPen(self.palette().color(self.foregroundRole()))
        align = self.alignment()
        if not (align & (Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignRight
                         | Qt.AlignmentFlag.AlignHCenter)):
            align |= Qt.AlignmentFlag.AlignLeft
        painter.drawText(rect, int(align | Qt.AlignmentFlag.AlignVCenter), elided)


class ArtworkLabel(QWidget):
    """Small image widget that paints cached artwork, or a gradient fallback."""

    def __init__(self, service, key=None, radius=12, seed="", parent=None):
        super().__init__(parent)
        self.service = service
        self.key = key
        self.radius = radius
        self.seed = seed or ""
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def set_key(self, key):
        self.key = key
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if rect.width() <= 1 or rect.height() <= 1:
            return
        pixmap = None
        if self.key:
            pixmap = self.service.scaled(
                self.key, max(1, self.width()), max(1, self.height()),
                self.devicePixelRatioF())
        if pixmap is None:
            paint_placeholder(
                painter, rect, self.seed or self.key or "", self.radius,
                initials(self.seed) if self.seed else "")
        else:
            draw_cover(painter, pixmap, rect, self.radius)


class AnimatedProgressBar(QProgressBar):
    """Hero progress track that eases its painted fill while value() stays exact.

    Callers and tests read the real QProgressBar value; only the painted chunk
    animates, so timing never affects logic or screenshots taken after settling.
    """

    def __init__(self, parent=None, color=SECONDARY_CONTAINER, duration=340):
        super().__init__(parent)
        self._color = QColor(color)
        self._duration = int(duration)
        self._shown_fraction = 0.0
        self._target_fraction = 0.0
        self._animator = ValueAnimator(
            self, self._on_animated, self._duration, initial=0.0)
        self.setRange(0, 1)
        self.setValue(0)

    def _on_animated(self, value):
        self._shown_fraction = max(0.0, min(1.0, float(value)))
        self.update()

    def setValue(self, value):
        super().setValue(value)
        maximum = max(1, self.maximum())
        target = max(0.0, min(1.0, float(self.value()) / maximum))
        self._target_fraction = target
        if (animations_enabled() and self.isVisible()
                and abs(target - self._shown_fraction) > 0.002):
            self._animator.animate_to(target, self._duration)
        else:
            self._animator.set_value(target)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect())
        radius = rect.height() / 2.0
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(SURFACE_HIGHEST))
        painter.drawRoundedRect(rect, radius, radius)
        fraction = max(0.0, min(1.0, self._shown_fraction))
        if fraction <= 0.0005:
            return
        painter.setClipPath(rounded_path(rect, radius))
        painter.setBrush(self._color)
        painter.drawRoundedRect(
            QRectF(rect.left(), rect.top(),
                   max(rect.height() * 0.9, rect.width() * fraction), rect.height()),
            radius, radius)


class HeroBanner(QFrame):
    """ReelMark-style hero: backdrop, scrim, badge, progress track and actions."""

    def __init__(self, service, compact=False, parent=None):
        super().__init__(parent)
        self.service = service
        self.compact = compact
        self._backdrop_key = None
        self._seed = ""
        self._primary = None
        self._secondary = None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        height = 252 if compact else 360
        self.setFixedHeight(height)

        outer = QVBoxLayout(self)
        margin_x = 26 if compact else 34
        outer.setContentsMargins(margin_x, 14, margin_x, 14)
        outer.setSpacing(0)
        outer.addStretch(1)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)

        content = QWidget()
        content.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        content.setFixedWidth(680 if compact else 660)
        col = QVBoxLayout(content)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)

        badge_row = QHBoxLayout()
        badge_row.setContentsMargins(0, 0, 0, 0)
        badge_row.setSpacing(10)
        self.badge = PillBadge("Jump back in", "warn", dot=True)
        self.meta_label = QLabel("")
        self.meta_label.setObjectName("heroMeta")
        self.meta_label.setFont(ui_font(MONO_FAMILY, 12, 500))
        badge_row.addWidget(self.badge)
        badge_row.addWidget(self.meta_label)
        badge_row.addStretch(1)
        col.addLayout(badge_row)
        col.addSpacing(8 if compact else 12)

        self.title_label = ElidedLabel("", Qt.TextElideMode.ElideRight)
        self.title_label.setObjectName("heroTitleCompact" if compact else "heroTitle")
        self.title_label.setFont(ui_font(
            DISPLAY_FAMILY, 34 if compact else 44, 700, -0.25 if compact else -0.5))
        col.addWidget(self.title_label)
        col.addSpacing(4 if compact else 6)

        self.desc_label = QLabel("")
        self.desc_label.setObjectName("heroDescCompact" if compact else "heroDesc")
        self.desc_label.setFont(ui_font(BODY_FAMILY, 14 if compact else 16, 400))
        self.desc_label.setWordWrap(True)
        self.desc_label.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        col.addWidget(self.desc_label)
        col.addSpacing(10 if compact else 14)

        self.progress_box = QWidget()
        self.progress_box.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.progress_box.setFixedWidth(390 if compact else 440)
        pcol = QVBoxLayout(self.progress_box)
        pcol.setContentsMargins(0, 0, 0, 0)
        pcol.setSpacing(7)
        progress_labels = QHBoxLayout()
        progress_labels.setContentsMargins(0, 0, 0, 0)
        progress_labels.setSpacing(10)
        self.progress_left = QLabel("")
        self.progress_left.setObjectName("heroCaption")
        self.progress_left.setFont(ui_font(MONO_FAMILY, 12, 500))
        self.progress_caption = QLabel("")
        self.progress_caption.setObjectName("heroCaption")
        self.progress_caption.setFont(ui_font(MONO_FAMILY, 12, 500))
        self.progress_caption.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        progress_labels.addWidget(self.progress_left)
        progress_labels.addStretch(1)
        progress_labels.addWidget(self.progress_caption)
        pcol.addLayout(progress_labels)

        self.progress = AnimatedProgressBar()
        self.progress.setObjectName("heroBar")
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(7)
        self.progress.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        pcol.addWidget(self.progress)
        col.addWidget(self.progress_box)
        col.addSpacing(12 if compact else 16)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(12)
        self.primary_button = MotionButton("Resume")
        self.primary_button.setObjectName("primaryPill")
        self.primary_button.setFont(ui_font(BODY_FAMILY, 14, 700))
        self.primary_button.setFixedHeight(38)
        self.primary_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.primary_button.setIconSize(QSize(18, 18))
        self.primary_button.clicked.connect(self._trigger_primary)
        buttons.addWidget(self.primary_button)

        self.secondary_button = MotionButton("Mark as watched")
        self.secondary_button.setObjectName("secondaryPill")
        self.secondary_button.setFont(ui_font(BODY_FAMILY, 14, 600))
        self.secondary_button.setFixedHeight(38)
        self.secondary_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.secondary_button.setIconSize(QSize(17, 17))
        self.secondary_button.clicked.connect(self._trigger_secondary)
        buttons.addWidget(self.secondary_button)
        buttons.addStretch(1)
        col.addLayout(buttons)

        row.addWidget(content, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        outer.addLayout(row)
        outer.addStretch(1)

    def _trigger_primary(self):
        if callable(self._primary):
            self._primary()

    def _trigger_secondary(self):
        if callable(self._secondary):
            self._secondary()

    def set_content(self, title, subtitle, progress_value, progress_max,
                    backdrop_key,
                    primary_text=None, primary=None,
                    secondary_text=None, secondary=None, seed=None,
                    progress_caption=None, badge_text=None, badge_kind="warn",
                    description="", progress_left=None, primary_icon="play_arrow",
                    secondary_icon="check_circle", show_badge=True):
        self.title_label.setText(title)
        self.meta_label.setText(subtitle)
        self.meta_label.setVisible(bool(subtitle))
        has_badge = bool(show_badge and (badge_text or badge_kind == "warn"))
        self.badge.set_badge(
            badge_text or "Jump back in", badge_kind,
            dot=(badge_kind in ("warn", "ok")))
        self.badge.setVisible(has_badge)
        self.desc_label.setText(description or "")
        self.desc_label.setVisible(bool(description))
        maximum = max(int(progress_max), 1)
        value = min(max(int(progress_value), 0), maximum)
        self.progress.setMaximum(maximum)
        self.progress.setValue(value)
        self.progress_caption.setText(progress_caption or "")
        self.progress_caption.setVisible(bool(progress_caption))
        self.progress_left.setText(progress_left or "")
        self.progress_left.setVisible(bool(progress_left))
        self._backdrop_key = backdrop_key
        self._seed = seed or title
        self._primary = primary
        self._secondary = secondary
        self.primary_button.setText(primary_text or "Resume")
        self.primary_button.setIcon(
            glyph_icon(primary_icon, ON_PRIMARY, 18, fill=(primary_icon == "play_arrow")))
        self.primary_button.setVisible(bool(primary_text and primary))
        self.secondary_button.setText(secondary_text or "Mark as watched")
        if secondary_icon:
            self.secondary_button.setIcon(glyph_icon(secondary_icon, ON_SURFACE, 17))
        self.secondary_button.setVisible(bool(secondary_text and secondary))
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = 24
        path = rounded_path(rect, radius)
        painter.setClipPath(path)

        pixmap = (self.service.scaled(
            self._backdrop_key, max(1, self.width()), max(1, self.height()),
            self.devicePixelRatioF())
            if self._backdrop_key else None)
        if pixmap is not None and not pixmap.isNull():
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            logical = pixmap.deviceIndependentSize()
            x = rect.left() + (rect.width() - logical.width()) / 2
            y = rect.top() + (rect.height() - logical.height()) / 2
            painter.drawPixmap(QPointF(x, y), pixmap)
        else:
            paint_placeholder(painter, rect, self._seed, radius)

        horizontal = QLinearGradient(rect.left(), 0, rect.right(), 0)
        horizontal.setColorAt(0.0, QColor(16, 13, 21, 250))
        horizontal.setColorAt(0.42, QColor(16, 13, 21, 232))
        horizontal.setColorAt(0.64, QColor(16, 13, 21, 168))
        horizontal.setColorAt(0.84, QColor(16, 13, 21, 74))
        horizontal.setColorAt(1.0, QColor(16, 13, 21, 26))
        painter.fillRect(rect, QBrush(horizontal))

        vertical = QLinearGradient(0, rect.top(), 0, rect.bottom())
        vertical.setColorAt(0.0, QColor(16, 13, 21, 16))
        vertical.setColorAt(1.0, QColor(16, 13, 21, 150))
        painter.fillRect(rect, QBrush(vertical))

        painter.setClipping(False)
        painter.setPen(QPen(QColor(OUTLINE), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)


class SeriesCardDelegate(QStyledItemDelegate):
    """Paints a series shelf card with backdrop art, status, progress and actions."""

    GAP = 24
    CARD_H = 356
    RADIUS = 16
    PAD = 20
    open_requested = Signal(str)
    play_requested = Signal(object)

    def __init__(self, service, parent=None):
        super().__init__(parent)
        self.service = service

    def sizeHint(self, option, index):
        return QSize(360, self.CARD_H + self.GAP)

    @classmethod
    def _card_rect(cls, cell_rect, lift=0.0):
        r = QRectF(cell_rect)
        return QRectF(
            r.left(), r.top() - float(lift),
            max(1.0, r.width() - cls.GAP), max(1.0, r.height() - cls.GAP))

    @classmethod
    def _footer_layout(cls, card, row):
        """Return (open_rect, resume_rect, text_rect) for the card footer."""
        height = 28.0
        y = card.bottom() - 14.0 - height
        font_obj = ui_font(BODY_FAMILY, 11, 700)
        metrics = QFontMetrics(font_obj)
        right = card.right() - cls.PAD
        resume_rect = None
        episode = row.get("next_episode")
        if episode is not None:
            label = "Resume" if (row.get("resume") and row["resume"].get("position_ms")) else "Play"
            width = 8 + 14 + 4 + metrics.horizontalAdvance(label) + 12
            resume_rect = QRectF(right - width, y, width, height)
            right -= width + 8
        open_width = metrics.horizontalAdvance("Open") + 24
        open_rect = QRectF(right - open_width, y, open_width, height)
        right -= open_width + 12
        text_rect = QRectF(
            card.left() + cls.PAD, y,
            max(10.0, right - (card.left() + cls.PAD)), height)
        return open_rect, resume_rect, text_rect

    def paint(self, painter, option, index):
        row = index.data(Qt.ItemDataRole.UserRole)
        if not row:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        level = hover_level(self.parent(), option, index)
        card = self._card_rect(option.rect, lift=3.0 * level)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(SURFACE_LOW))
        painter.drawRoundedRect(card, self.RADIUS, self.RADIUS)

        series = row["series"]
        painter.save()
        painter.setClipPath(rounded_path(card, self.RADIUS))
        image_height = 230.0
        image_rect = QRectF(card.left(), card.top(), card.width(), image_height)
        key = self.service.backdrop_key(series)
        pixmap = self.service.scaled(
            key, max(1, int(round(card.width()))), max(1, int(round(image_height))),
            painter.device().devicePixelRatioF())
        if pixmap is None:
            self.service.request_backdrop(series)
            paint_placeholder(painter, image_rect, series, self.RADIUS, initials(series))
        else:
            draw_cover(painter, pixmap, image_rect, self.RADIUS, border=False)

        top_shade = QLinearGradient(0, card.top(), 0, card.top() + 86)
        top_shade.setColorAt(0.0, QColor(16, 13, 21, 118))
        top_shade.setColorAt(1.0, QColor(16, 13, 21, 0))
        painter.fillRect(
            QRectF(card.left(), card.top(), card.width(), 86), QBrush(top_shade))

        fade_top = image_height - 128
        fade = QLinearGradient(0, fade_top, 0, image_height)
        fade.setColorAt(0.0, QColor(29, 26, 35, 0))
        fade.setColorAt(0.52, QColor(29, 26, 35, 168))
        fade.setColorAt(1.0, QColor(29, 26, 35, 255))
        painter.fillRect(
            QRectF(card.left(), fade_top, card.width(), image_height - fade_top),
            QBrush(fade))

        if level > 0.01:
            painter.fillRect(card, QColor(255, 255, 255, int(round(13 * level))))
        painter.restore()

        outline = blend_color(QColor(OUTLINE_SOFT), QColor(OUTLINE_HOVER), level)
        painter.setPen(QPen(outline, 1.0 + 0.3 * level))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(
            card.adjusted(0.5, 0.5, -0.5, -0.5), self.RADIUS, self.RADIUS)

        # Status badge (top-right over the artwork).
        draw_status_badge(
            painter, card.right() - 16, card.top() + 16, row["status"],
            height=24, pad_x=11)

        left = card.left() + self.PAD
        text_width = max(20.0, card.width() - self.PAD * 2)
        top = card.top()

        # Title
        title_font = ui_font(BODY_FAMILY, 18, 700)
        painter.setFont(title_font)
        painter.setPen(QColor(ON_SURFACE))
        title = QFontMetrics(title_font).elidedText(
            series, Qt.TextElideMode.ElideRight, int(text_width))
        painter.drawText(
            QRectF(left, top + 228, text_width, 24),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), title)

        # Meta: seasons and episodes
        meta_font = ui_font(MONO_FAMILY, 12, 500)
        painter.setFont(meta_font)
        painter.setPen(QColor(MUTED))
        meta = (
            f"{count_word(int(row.get('seasons', 0)), 'season')} · "
            f"{count_word(int(row.get('total', 0)), 'episode')}")
        painter.drawText(
            QRectF(left, top + 255, text_width, 16),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            QFontMetrics(meta_font).elidedText(
                meta, Qt.TextElideMode.ElideRight, int(text_width)))

        # Note: what is happening with this series right now
        note_font = ui_font(BODY_FAMILY, 12, 400)
        painter.setFont(note_font)
        painter.setPen(QColor(ON_SURFACE_VARIANT))
        note = QFontMetrics(note_font).elidedText(
            row.get("blurb", ""), Qt.TextElideMode.ElideRight, int(text_width))
        painter.drawText(
            QRectF(left, top + 274, text_width, 16),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), note)

        # Progress bar
        total = int(row.get("total") or 0)
        watched = int(row.get("watched") or 0)
        fraction = (watched / total) if total else 0.0
        paint_progress_bar(
            painter, QRectF(left, top + 298, text_width, 4), fraction,
            SECONDARY, SURFACE_HIGHEST)

        # Footer: context line + Open + Play/Resume buttons
        open_rect, resume_rect, text_rect = self._footer_layout(card, row)
        body_font = ui_font(BODY_FAMILY, 11, 700)
        label = row.get("next_label") or ""
        painter.setFont(body_font)
        painter.setPen(QColor("#D9CCD7"))
        painter.drawText(
            text_rect,
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            QFontMetrics(body_font).elidedText(
                label, Qt.TextElideMode.ElideRight, int(text_rect.width())))

        paint_pill(
            painter, open_rect, "Open", SURFACE_HIGH, "#E3D6E0", body_font, pad_x=12)
        if resume_rect is not None:
            painter.save()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(PRIMARY))
            radius = resume_rect.height() / 2
            painter.drawRoundedRect(resume_rect, radius, radius)
            painter.setPen(QColor(ON_PRIMARY))
            painter.setFont(icon_font(15, fill=True))
            painter.drawText(
                QRectF(resume_rect.left() + 8, resume_rect.top(), 14, resume_rect.height()),
                int(Qt.AlignmentFlag.AlignCenter), "play_arrow")
            resume_label = "Resume" if (row.get("resume") and row["resume"].get("position_ms")) else "Play"
            painter.setFont(body_font)
            painter.drawText(
                QRectF(
                    resume_rect.left() + 8 + 14 + 4, resume_rect.top(),
                    resume_rect.width() - 8 - 14 - 4 - 8, resume_rect.height()),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                resume_label)
            painter.restore()
        painter.restore()

    def editorEvent(self, event, model, option, index):
        if (event.type() == QEvent.Type.MouseButtonRelease
                and event.button() == Qt.MouseButton.LeftButton):
            row = index.data(Qt.ItemDataRole.UserRole)
            if row:
                level = hover_level(self.parent(), option, index)
                card = self._card_rect(option.rect, lift=3.0 * level)
                open_rect, resume_rect, _ = self._footer_layout(card, row)
                position = QPointF(event.position())
                if resume_rect is not None and resume_rect.contains(position):
                    episode = row.get("next_episode")
                    if episode is not None:
                        self.play_requested.emit(episode)
                    return True
                if open_rect.contains(position):
                    self.open_requested.emit(row["series"])
                    return True
        return super().editorEvent(event, model, option, index)


class ShelfView(HoverTrackingMixin, QListView):
    """Icon-mode grid sized from a clipped width that bleeds one gutter right."""

    def __init__(self, gap=24, card_h=356, columns=3, parent=None):
        super().__init__(parent)
        self.gap = gap
        self.card_h = card_h
        self.columns = columns
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setUniformItemSizes(True)
        self.setSpacing(0)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.viewport().setAutoFillBackground(False)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setStyleSheet(
            "QListView { background: transparent; border: none; outline: none; }"
            "QListView::item { background: transparent; border: none; }"
            "QListView::item:selected { background: transparent; }")
        self._init_hover_tracking()

    def refresh_grid(self):
        if self.width() <= 0:
            return
        cell_width = max(180, self.width() // max(1, self.columns))
        self.setGridSize(QSize(cell_width, self.card_h + self.gap))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refresh_grid()

    def wheelEvent(self, event):
        event.ignore()


class ShelfClip(QWidget):
    """Clips a ShelfView that is deliberately one gutter wider than the page."""

    def __init__(self, view, bleed=24, parent=None):
        super().__init__(parent)
        self.view = view
        self.bleed = bleed
        view.setParent(self)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def _sync(self):
        self.view.setGeometry(0, 0, self.width() + self.bleed, max(0, self.height()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._sync()

    def showEvent(self, event):
        super().showEvent(event)
        self._sync()

    def setFixedHeight(self, height):
        super().setFixedHeight(height)
        self._sync()


# ---------- small custom-painted controls ----------

class GlyphBox(QWidget):
    """A tiny static icon painted from the Material Symbols font."""

    def __init__(self, glyph, color=ON_SURFACE_VARIANT, size=16, fill=False, parent=None):
        super().__init__(parent)
        self.glyph = glyph
        self.color = QColor(color)
        self.size = int(size)
        self.fill = bool(fill)
        self.setFixedSize(self.size, self.size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setPen(self.color)
        painter.setFont(icon_font(self.size, self.fill))
        painter.drawText(QRectF(self.rect()), int(Qt.AlignmentFlag.AlignCenter), self.glyph)


class ClickableFrame(HoverCardFrame):
    """A frame that behaves like one large clickable target."""

    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and animations_enabled():
            motion = getattr(QApplication.instance(), "_et_button_motion", None)
            if motion is not None:
                motion.pulse(self)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
                event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class _AnimatedPillMixin:
    """Shared hover / press / checked animation for self-painted pills."""

    def _init_pill_motion(self, checked=False):
        self._self_animated = True
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._hover = ValueAnimator(self, lambda _v: self.update(), MOTION_FAST)
        self._press = ValueAnimator(self, lambda _v: self.update(), MOTION_FAST)
        self._check = ValueAnimator(
            self, lambda _v: self.update(), MOTION_NORMAL,
            initial=1.0 if checked else 0.0)
        self.toggled.connect(
            lambda checked=False: self._check.animate_to(1.0 if checked else 0.0))

    def enterEvent(self, event):
        if self.isEnabled():
            self._hover.animate_to(1.0, MOTION_FAST)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover.animate_to(0.0, MOTION_FAST)
        self._press.animate_to(0.0, MOTION_FAST)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self._press.animate_to(1.0, 80)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        self._press.animate_to(0.0, 140)
        super().mouseReleaseEvent(event)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.EnabledChange and not self.isEnabled():
            self._hover.set_value(0.0)
            self._press.set_value(0.0)
        super().changeEvent(event)


class NavButton(_AnimatedPillMixin, QPushButton):
    """Pill navigation button that paints its own glyph + label."""

    def __init__(self, text, glyph, parent=None):
        super().__init__(text, parent)
        self.glyph = glyph
        self._font = ui_font(BODY_FAMILY, 14, 700)
        self._glyph_font = icon_font(18)
        self._bold_glyph_font = icon_font(18, fill=True)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(36)
        metrics = QFontMetrics(self._font)
        width = 15 + 18 + 7 + metrics.horizontalAdvance(text) + 17
        self.setFixedWidth(width)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._init_pill_motion(self.isChecked())

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        rect = QRectF(self.rect())
        check = self._check.value
        hover = self._hover.value
        press = self._press.value

        rest_bg = blend_color(QColor(0, 0, 0, 0), QColor(SURFACE_HIGH), hover)
        rest_bg = blend_color(rest_bg, QColor(SURFACE), press)
        checked_bg = blend_color(QColor(PRIMARY), QColor(PRIMARY_HOVER), hover)
        checked_bg = blend_color(checked_bg, QColor(PRIMARY_PRESSED), press)
        bg = blend_color(rest_bg, checked_bg, check)
        rest_fg = blend_color(
            QColor(ON_SURFACE_VARIANT), QColor(ON_SURFACE), max(hover, press))
        fg = blend_color(rest_fg, QColor(ON_PRIMARY), check)
        if not self.isEnabled():
            fg = blend_color(rest_fg, QColor(MUTED), 0.55)
            fg.setAlpha(150)

        pill = rect.adjusted(2.0 * press, 1.0 * press, -2.0 * press, -1.0 * press)
        if bg.alpha() > 0:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bg)
            painter.drawRoundedRect(pill, pill.height() / 2, pill.height() / 2)
        glyph_font = self._bold_glyph_font if check > 0.5 else self._glyph_font
        painter.setPen(fg)
        painter.setFont(glyph_font)
        painter.drawText(
            QRectF(15, 0, 18, rect.height()), int(Qt.AlignmentFlag.AlignCenter), self.glyph)
        painter.setFont(self._font)
        painter.drawText(
            QRectF(15 + 18 + 7, 0, rect.width() - 40, rect.height()),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.text())


class FilterButton(_AnimatedPillMixin, QPushButton):
    """Small pill used for the shelf and watchlist filter rows."""

    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(32)
        self._font = ui_font(BODY_FAMILY, 13, 700)
        self._init_pill_motion(self.isChecked())
        self._sync_size()

    def setText(self, text):
        if text == self.text():
            return
        super().setText(text)
        self._sync_size()

    def _sync_size(self):
        width = QFontMetrics(self._font).horizontalAdvance(self.text()) + 26
        self.setFixedWidth(width)
        self.updateGeometry()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        rect = QRectF(self.rect())
        check = self._check.value
        hover = self._hover.value
        press = self._press.value

        rest_bg = blend_color(QColor(0, 0, 0, 0), QColor(SURFACE_HIGH), hover)
        rest_bg = blend_color(rest_bg, QColor(SURFACE), press)
        checked_bg = blend_color(QColor(PRIMARY), QColor(PRIMARY_HOVER), hover)
        checked_bg = blend_color(checked_bg, QColor(PRIMARY_PRESSED), press)
        bg = blend_color(rest_bg, checked_bg, check)
        rest_fg = blend_color(
            QColor(ON_SURFACE_VARIANT), QColor(ON_SURFACE), max(hover, press))
        fg = blend_color(rest_fg, QColor(ON_PRIMARY), check)
        if not self.isEnabled():
            fg = blend_color(rest_fg, QColor(MUTED), 0.55)
            fg.setAlpha(150)

        pill = rect.adjusted(1.5 * press, 0.8 * press, -1.5 * press, -0.8 * press)
        if bg.alpha() > 0:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bg)
            painter.drawRoundedRect(pill, pill.height() / 2, pill.height() / 2)
        painter.setFont(self._font)
        painter.setPen(fg)
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), self.text())


class AccentSwatch(_AnimatedPillMixin, QPushButton):
    """Accent-color choice pill with a live color dot and soft selection."""

    def __init__(self, accent_key, parent=None):
        key = normalize_accent(accent_key)
        super().__init__(accent_label(key), parent)
        self.accent_key = key
        self.setObjectName("accentSwatch")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setFixedHeight(36)
        self.setToolTip(f"Use the {accent_label(key)} accent")
        self._font = ui_font(BODY_FAMILY, 12, 700)
        self._dot = QColor(accent_color(key))
        metrics = QFontMetrics(self._font)
        self.setFixedWidth(14 + 10 + 8 + metrics.horizontalAdvance(self.text()) + 14)
        self._init_pill_motion(self.isChecked())

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        check = self._check.value
        hover = self._hover.value
        press = self._press.value

        rest_bg = blend_color(QColor(SURFACE_LOW), QColor(SURFACE_HIGH), hover)
        rest_bg = blend_color(rest_bg, QColor(SURFACE), press)
        selected_bg = blend_color(QColor(CARD_SELECTED), QColor(CARD_HOVER), hover)
        selected_bg = blend_color(selected_bg, QColor(SURFACE), press)
        bg = blend_color(rest_bg, selected_bg, check)
        rest_border = blend_color(QColor(OUTLINE_SOFT), QColor(OUTLINE), hover)
        border = blend_color(rest_border, QColor(PRIMARY), check)
        rest_text = blend_color(
            QColor(ON_SURFACE_VARIANT), QColor(ON_SURFACE), hover)
        text_color = blend_color(rest_text, QColor(ON_SURFACE), check)

        pill = rect.adjusted(0.8 * press, 0.8 * press, -0.8 * press, -0.8 * press)
        painter.setPen(QPen(border, 1.0 + 0.6 * check))
        painter.setBrush(bg)
        painter.drawRoundedRect(pill, pill.height() / 2, pill.height() / 2)

        # Swatch dot, always in the accent's true color.
        dot_center = QPointF(19.0, rect.center().y())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(blend_color(self._dot, QColor(255, 255, 255), 0.18 * check))
        painter.drawEllipse(dot_center, 5.0, 5.0)
        if check > 0.05:
            ring = QColor(ON_SURFACE)
            ring.setAlpha(int(70 * check))
            painter.setPen(QPen(ring, 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(dot_center, 6.4, 6.4)

        painter.setFont(self._font)
        painter.setPen(text_color)
        painter.drawText(
            QRectF(32, 0, rect.width() - 32 - 10, rect.height()),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self.text())


def make_empty_note(text):
    label = QLabel(text)
    label.setObjectName("emptyNote")
    label.setFont(ui_font(BODY_FAMILY, 14, 400))
    label.setWordWrap(True)
    label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    return label


def make_separator():
    line = QFrame()
    line.setObjectName("separator")
    line.setFixedHeight(1)
    line.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return line


# ---------- models / proxies ----------

class RowsModel(QAbstractTableModel):
    """Simple one-column list model whose rows are plain dicts."""

    KEY = "series"

    def __init__(self):
        super().__init__()
        self.rows = []

    def set_rows(self, rows):
        new_rows = [dict(row) for row in rows]
        same = len(new_rows) == len(self.rows) and all(
            str(old.get(self.KEY)) == str(new.get(self.KEY))
            for old, new in zip(self.rows, new_rows))
        if same:
            self.rows = new_rows
            if new_rows:
                self.dataChanged.emit(
                    self.index(0, 0), self.index(len(new_rows) - 1, 0))
        else:
            self.beginResetModel()
            self.rows = new_rows
            self.endResetModel()

    def row_at(self, row):
        return self.rows[row]

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else 1

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= len(self.rows):
            return None
        row = self.rows[index.row()]
        if role == Qt.ItemDataRole.UserRole:
            return row
        if role == Qt.ItemDataRole.DisplayRole:
            return row.get("series") or row.get("title") or row.get("path") or ""
        if role == Qt.ItemDataRole.ToolTipRole:
            return row.get("series") or row.get("title") or row.get("path")
        return None


class SeriesModel(RowsModel):
    KEY = "series"


class SeasonModel(RowsModel):
    KEY = "season"

    @staticmethod
    def season_label(season):
        return "Unsorted" if season is None else f"Season {season}"


class EpisodeModel(RowsModel):
    KEY = "path"

    @staticmethod
    def status_text(row):
        if row["watched"]:
            return "Watched"
        if row["position_ms"]:
            return f"Resume at {core.format_time(row['position_ms'])}"
        return "Not watched"

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and index.isValid():
            row = self.rows[index.row()]
            return core.episode_text(
                None, row["episode"], row["title"], include_season=False)
        return super().data(index, role)


class SeriesFilterProxy(QSortFilterProxyModel):
    """Case-insensitive title filter for the libraries page."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._query = ""

    def set_query(self, text):
        query = (text or "").strip().casefold()
        if query != self._query:
            self._query = query
            self.invalidateFilter()

    def filterAcceptsRow(self, source_row, source_parent):
        if not self._query:
            return True
        model = self.sourceModel()
        if model is None or source_row >= len(model.rows):
            return False
        row = model.rows[source_row]
        return self._query in str(row.get("series", "")).casefold()


class InkListView(HoverTrackingMixin, QListView):
    """Flat list view embedded in a scrolling page (the page owns the wheel)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setUniformItemSizes(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setMouseTracking(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet(
            "QListView { background: transparent; border: none; outline: none; }"
            "QListView::item { background: transparent; border: none; }"
            "QListView::item:selected { background: transparent; border: none; }")
        self.viewport().setAutoFillBackground(False)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._init_hover_tracking()

    def wheelEvent(self, event):
        event.ignore()


class AppSignals(QObject):
    status = Signal(str)
    progress = Signal()
    scan_done = Signal(int)
    show = Signal()
    exit = Signal()
    artwork = Signal(str)


# ---------- lightweight painted widgets ----------

class ProgressLine(QWidget):
    """Thin rounded progress track used on cards and profile pages."""

    def __init__(self, fraction=0.0, color=SECONDARY, parent=None):
        super().__init__(parent)
        self._fraction = max(0.0, min(1.0, float(fraction or 0.0)))
        self._color = QColor(color)
        self.setFixedHeight(6)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._animator = ValueAnimator(
            self, self._on_animated, 360, initial=self._fraction)

    def _on_animated(self, value):
        self._fraction = max(0.0, min(1.0, float(value)))
        self.update()

    def set_progress(self, fraction, color=None, animate=True):
        target = max(0.0, min(1.0, float(fraction or 0.0)))
        immediate_color = color is not None
        if color is not None:
            self._color = QColor(color)
        if animate and animations_enabled():
            self._animator.animate_to(target, 360)
        else:
            self._fraction = target
            self._animator.set_value(target)
            self.update()
        if immediate_color:
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        paint_progress_bar(
            painter, QRectF(self.rect()), self._fraction, self._color, SURFACE_HIGHEST)


class StackedStatusBar(QWidget):
    """One bar split into watched / in-progress / not-started episode counts."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._parts = (0, 0, 0)
        self._shown = (0.0, 0.0, 0.0)
        self.setFixedHeight(10)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._animator = ValueAnimator(self, self._on_animated, 380, initial=0.0)

    def _on_animated(self, value):
        t = max(0.0, min(1.0, float(value)))
        self._shown = tuple(float(part) * t for part in self._parts)
        self.update()

    def set_parts(self, watched, in_progress, not_started):
        self._parts = (
            max(0, int(watched or 0)),
            max(0, int(in_progress or 0)),
            max(0, int(not_started or 0)))
        if animations_enabled():
            self._animator.set_value(0.0)
            self._shown = (0.0, 0.0, 0.0)
            self._animator.animate_to(1.0, 380)
        else:
            self._animator.set_value(1.0)
            self._on_animated(1.0)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(SURFACE_HIGHEST))
        painter.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        total = sum(self._shown)
        if total <= 0:
            return
        painter.setClipPath(rounded_path(rect, rect.height() / 2))
        x = rect.left()
        for value, color in zip(self._shown, (TERTIARY_TEXT, SECONDARY, SURFACE_HIGHEST)):
            width = rect.width() * value / total
            if width > 0:
                painter.fillRect(
                    QRectF(x, rect.top(), width + 0.5, rect.height()), QColor(color))
                x += width
        painter.setClipping(False)


class MonthlyRhythmChart(QWidget):
    """Six rounded columns counting finished episodes per month."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._months = []
        self.setFixedHeight(160)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._growth = ValueAnimator(
            self, lambda _v: self.update(), 420, initial=0.0)

    def set_months(self, months):
        self._months = [
            (int(year), int(month), int(count)) for year, month, count in months]
        if animations_enabled():
            self._growth.set_value(0.0)
            self._growth.animate_to(1.0, 420)
        else:
            self._growth.set_value(1.0)
        self.update()

    def paintEvent(self, event):
        if not self._months:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        width = float(self.width())
        count = len(self._months)
        gap = 12.0
        slot = max(24.0, (width - gap * (count - 1)) / count)
        counts = [item[2] for item in self._months]
        peak_value = max(counts) if counts else 0
        today = date.today()
        peak_index = None
        for index, (year, month, value) in enumerate(self._months):
            if (year, month) == (today.year, today.month):
                continue
            if value > 0 and (peak_index is None or value > counts[peak_index]):
                peak_index = index
        bottom = 126.0
        top = 28.0
        growth = max(0.0, min(1.0, self._growth.value))
        for index, (year, month, value) in enumerate(self._months):
            x = index * (slot + gap)
            is_current = (year, month) == (today.year, today.month)
            is_peak = index == peak_index
            if peak_value > 0:
                height = max(22.0, (bottom - top) * value / peak_value)
            else:
                height = 22.0
            height = max(4.0, height * growth)
            bar = QRectF(round(x), round(bottom - height), round(slot), round(height))
            height_ratio = height / max(1.0, bottom - top)
            height_ratio = max(0.0, min(1.0, height_ratio))
            if is_current:
                color = PRIMARY
            elif is_peak:
                color = TERTIARY_TEXT
            else:
                color = SURFACE_HIGHEST
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(color))
            painter.drawRoundedRect(bar, 12, 12)

            number_color = (
                LINK if is_current else (TERTIARY_TEXT if is_peak else ON_SURFACE_VARIANT))
            painter.setFont(ui_font(MONO_FAMILY, 12, 500))
            painter.setPen(QColor(number_color))
            label_rect = QRectF(x, min(bar.top(), bottom - 22.0) - 24, slot, 18)
            painter.drawText(
                label_rect,
                int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
                str(value))

            painter.setFont(ui_font(MONO_FAMILY, 11, 500))
            painter.setPen(QColor(ON_SURFACE if is_current else ON_SURFACE_VARIANT))
            painter.drawText(
                QRectF(x, bottom + 8, slot, 18),
                int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
                calendar.month_abbr[month])


# ---------- pure helpers ----------

def pick_resume_episode(episodes):
    """Return (in_progress, next_episode) for episodes in watch order."""
    in_progress = None
    next_unwatched = None
    for episode in episodes:
        if episode["watched"]:
            continue
        if next_unwatched is None:
            next_unwatched = episode
        if not episode["position_ms"]:
            continue
        if in_progress is None or (
                (episode["last_watched"] or "") > (in_progress["last_watched"] or "")):
            in_progress = episode
    if in_progress is not None:
        return in_progress, in_progress
    if next_unwatched is not None:
        return None, next_unwatched
    return None, (episodes[0] if episodes else None)


def episode_label(row, include_season=True):
    if row.get("episode") is None:
        # Unnumbered entries (for example a movie in its own folder) have no
        # episode code; show their cleaned title instead of the raw file stem.
        return episode_caption(row)
    return core.episode_text(
        row.get("season") if include_season else None,
        row.get("episode"), row.get("title") or "", include_season=include_season)


def inline_folder(path):
    return core.fold_path(path).replace("\n", "  ›  ")


def parse_watched_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def compute_streak(dates, today=None):
    """Consecutive watched days ending today or yesterday."""
    today = today or date.today()
    days = {day for day in dates if day is not None}
    if today in days:
        cursor = today
    elif (today - timedelta(days=1)) in days:
        cursor = today - timedelta(days=1)
    else:
        return 0
    streak = 0
    while cursor in days:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def recent_months(today, count=6):
    """Return [(year, month), ...] oldest first, ending with today's month."""
    months = []
    year, month = today.year, today.month
    for _ in range(count):
        months.append((year, month))
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    months.reverse()
    return months


def percent_of(watched, total):
    if not total:
        return 0
    return int(round(100.0 * float(watched or 0) / float(total)))


# ---------- item delegates ----------

CARD_NORMAL = SURFACE_LOW
CARD_HOVER = "#24202B"
CARD_SELECTED = "#2E2833"
BORDER_SELECTED = "#A84A65"


class LibrarySeriesDelegate(QStyledItemDelegate):
    """Paints one series entry in the libraries page left column."""

    ROW_H = 124
    CARD_H = 112
    PAD = 18

    def __init__(self, service, parent=None):
        super().__init__(parent)
        self.service = service

    def sizeHint(self, option, index):
        return QSize(320, self.ROW_H)

    def paint(self, painter, option, index):
        row = index.data(Qt.ItemDataRole.UserRole)
        if not row:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        cell = QRectF(option.rect)
        card = QRectF(
            cell.left() + 0.5, cell.top() + 0.5,
            max(1.0, cell.width() - 1.0), self.CARD_H - 1.0)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        level = 0.0 if selected else hover_level(self.parent(), option, index)

        if selected:
            fill, border = QColor(CARD_SELECTED), QColor(BORDER_SELECTED)
        else:
            fill = blend_color(QColor(CARD_NORMAL), QColor(CARD_HOVER), level)
            border = blend_color(QColor(OUTLINE_SOFT), QColor(OUTLINE), level)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(card, 16, 16)
        painter.setPen(QPen(border, 1.0 + 0.3 * (1.0 if selected else level)))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(card, 16, 16)

        left = card.left() + self.PAD
        inner_w = max(40.0, card.width() - self.PAD * 2)
        top = card.top()

        total = int(row.get("total") or 0)
        watched = int(row.get("watched") or 0)
        stat = f"{watched}/{total} seen"

        title_font = ui_font(BODY_FAMILY, 17, 700)
        stat_font = ui_font(MONO_FAMILY, 12, 500)
        stat_w = QFontMetrics(stat_font).horizontalAdvance(stat) + 2
        painter.setFont(stat_font)
        painter.setPen(QColor(SECONDARY))
        painter.drawText(
            QRectF(card.right() - self.PAD - stat_w, top + 13, stat_w, 22),
            int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), stat)

        painter.setFont(title_font)
        painter.setPen(QColor(ON_SURFACE))
        title = QFontMetrics(title_font).elidedText(
            row["series"], Qt.TextElideMode.ElideRight,
            max(20, int(inner_w - stat_w - 14)))
        painter.drawText(
            QRectF(left, top + 12, inner_w - stat_w - 14, 24),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), title)

        desc_font = ui_font(BODY_FAMILY, 12, 400)
        painter.setFont(desc_font)
        painter.setPen(QColor(ON_SURFACE_VARIANT))
        desc = QFontMetrics(desc_font).elidedText(
            row.get("list_desc", ""), Qt.TextElideMode.ElideRight, int(inner_w))
        painter.drawText(
            QRectF(left, top + 40, inner_w, 18),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), desc)

        fraction = (watched / total) if total else 0.0
        paint_progress_bar(
            painter, QRectF(left, top + 68, inner_w, 6), fraction,
            SECONDARY, SURFACE_HIGHEST)
        painter.restore()


class EpisodeDelegate(QStyledItemDelegate):
    """Paints one episode row: thumbnail, label, caption, progress and badge."""

    ROW_H = 116
    CARD_H = 104
    THUMB_W = 148
    THUMB_H = 83

    def __init__(self, service, parent=None):
        super().__init__(parent)
        self.service = service

    def sizeHint(self, option, index):
        return QSize(320, self.ROW_H)

    def paint(self, painter, option, index):
        row = index.data(Qt.ItemDataRole.UserRole)
        if not row:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        cell = QRectF(option.rect)
        card = QRectF(
            cell.left() + 0.5, cell.top() + 0.5,
            max(1.0, cell.width() - 1.0), self.CARD_H - 1.0)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        level = 0.0 if selected else hover_level(self.parent(), option, index)
        hovered = level > 0.02
        if selected:
            fill, border = QColor(CARD_SELECTED), QColor(BORDER_SELECTED)
        else:
            fill = blend_color(QColor(CARD_NORMAL), QColor(CARD_HOVER), level)
            border = blend_color(QColor(OUTLINE_SOFT), QColor(OUTLINE), level)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(card, 16, 16)
        painter.setPen(QPen(border, 1.0 + 0.3 * (1.0 if selected else level)))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(card, 16, 16)

        # Thumbnail
        thumb = QRectF(cell.left() + 10.0, cell.top() + 10.0, self.THUMB_W, self.THUMB_H)
        key = self.service.frame_key(row["path"])
        pixmap = self.service.scaled(
            key, self.THUMB_W, self.THUMB_H, painter.device().devicePixelRatioF())
        if pixmap is None:
            self.service.request_frame(row["path"])
            paint_placeholder(painter, thumb, row["path"], 10, "")
        else:
            draw_cover(painter, pixmap, thumb, 10)
        if hovered:
            center = thumb.center()
            painter.save()
            if level < 0.999:
                painter.setOpacity(max(0.0, min(1.0, level)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(16, 13, 21, 170))
            painter.drawEllipse(center, 17.0, 17.0)
            glyph = QPainterPath()
            glyph.moveTo(center.x() - 4.5, center.y() - 7.5)
            glyph.lineTo(center.x() - 4.5, center.y() + 7.5)
            glyph.lineTo(center.x() + 8.0, center.y())
            glyph.closeSubpath()
            painter.setBrush(QColor("#FFFFFF"))
            painter.drawPath(glyph)
            painter.restore()

        # Text block
        text_left = thumb.right() + 16.0
        watched = bool(row["watched"])
        position = int(row["position_ms"] or 0)
        duration = int(row["duration_ms"] or 0)
        if watched:
            status = "watched"
        elif position:
            status = "watching"
        else:
            status = "unwatched"
        badge_font = ui_font(BODY_FAMILY, 12, 700)
        badge_w = pill_width(status_badge_text(status), badge_font, 11)
        text_right = card.right() - 16.0 - badge_w - 18.0
        text_w = max(80.0, text_right - text_left)
        in_progress = (not watched) and position > 0 and duration > 0

        code = episode_label(row, include_season=False)
        caption = episode_caption(row)
        if caption == code:
            caption = ""
        if duration:
            caption = f"{caption} · {format_span(duration)}" if caption else format_span(duration)
        code_font = ui_font(BODY_FAMILY, 16, 700)
        code_text = QFontMetrics(code_font).elidedText(
            code, Qt.TextElideMode.ElideRight, int(text_w))
        line_y = card.top() + (18.0 if in_progress else 38.0)
        painter.setFont(code_font)
        painter.setPen(QColor(ON_SURFACE))
        painter.drawText(
            QRectF(text_left, line_y, text_w, 24),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), code_text)
        code_w = QFontMetrics(code_font).horizontalAdvance(code_text)
        caption_x = text_left + code_w + 10.0
        caption_w = text_w - code_w - 10.0
        if caption_w > 24:
            caption_font = ui_font(BODY_FAMILY, 12, 400)
            painter.setFont(caption_font)
            painter.setPen(QColor(MUTED))
            painter.drawText(
                QRectF(caption_x, line_y, caption_w, 24),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                QFontMetrics(caption_font).elidedText(
                    caption, Qt.TextElideMode.ElideRight, int(caption_w)))

        if in_progress:
            bar_w = max(80.0, min(300.0, text_w - 150.0))
            bar_y = card.top() + 58.0
            paint_progress_bar(
                painter, QRectF(text_left, bar_y, bar_w, 6),
                position / duration, SECONDARY, SURFACE_HIGHEST)
            mono_font = ui_font(MONO_FAMILY, 11, 500)
            painter.setFont(mono_font)
            painter.setPen(QColor(SECONDARY))
            progress_text = (
                f"{core.format_time(position)} / {core.format_time(duration)}")
            painter.drawText(
                QRectF(text_left + bar_w + 10.0, bar_y - 6.0,
                       max(40.0, text_w - bar_w - 10.0), 18.0),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                progress_text)

        draw_status_badge(
            painter, card.right() - 16.0, card.center().y() - 12.0, status,
            height=24, pad_x=11)
        painter.restore()


class SeasonStill(QWidget):
    """16:9 still for a season card with a status badge overlay."""

    def __init__(self, service, key, seed, status, height=150, radius=12, parent=None):
        super().__init__(parent)
        self.service = service
        self.key = key
        self.seed = seed or ""
        self.status = status
        self.radius = radius
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.0, 0.0, -0.5, -0.5)
        if rect.width() <= 1 or rect.height() <= 1:
            return
        pixmap = None
        if self.key:
            pixmap = self.service.scaled(
                self.key, max(1, int(rect.width())), max(1, int(rect.height())),
                self.devicePixelRatioF())
        if pixmap is None:
            paint_placeholder(
                painter, rect, self.seed or self.key or "", self.radius,
                initials(self.seed) if self.seed else "")
        else:
            draw_cover(painter, pixmap, rect, self.radius)
        draw_status_badge(
            painter, rect.right() - 9.0, rect.top() + 9.0, self.status,
            height=24, pad_x=11)


class SeasonCard(ClickableFrame):
    """Season tile in the library detail panel; opens the season when clicked."""

    resume_requested = Signal(object)

    def __init__(self, series, season_row, still, active_episode=None, parent=None):
        super().__init__(parent)
        self.setObjectName("seasonCard")
        self.setFixedHeight(274)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        label = SeasonModel.season_label(season_row["season"])
        self.setToolTip(f"{series} · {label}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 14)
        layout.setSpacing(6)
        layout.addWidget(still)

        title = ElidedLabel(label)
        title.setFont(ui_font(BODY_FAMILY, 17, 700))
        title.setStyleSheet("color: #E7E0ED;")
        title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(title)

        meta = QLabel(
            f"{count_word(int(season_row['total']), 'episode')} · "
            f"{int(season_row['watched'])} watched")
        meta.setFont(ui_font(MONO_FAMILY, 12, 500))
        meta.setStyleSheet("color: #B9AAB7;")
        meta.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(meta)
        layout.addStretch(1)

        if active_episode is not None:
            button = MotionButton("Resume watching")
            button.setObjectName("primaryPillSmall")
            button.setFixedHeight(34)
            button.setIcon(glyph_icon("play_arrow", ON_PRIMARY, 16, fill=True))
            button.setIconSize(QSize(16, 16))
            button.setFont(ui_font(BODY_FAMILY, 13, 700))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(
                lambda _=False, episode=active_episode:
                self.resume_requested.emit(episode))
            layout.addWidget(button)


class SeriesProgressRow(ClickableFrame):
    """Compact clickable series row used on the profile page."""

    def __init__(self, service, row, parent=None):
        super().__init__(parent)
        self.setObjectName("seriesRow")
        self.series = row["series"]
        self.setFixedHeight(72)
        self.setToolTip(f"Open {row['series']} in the library")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 8, 12, 8)
        layout.setSpacing(12)

        key = service.poster_key(row["series"])
        service.request_poster(row["series"])
        poster = ArtworkLabel(service, key, radius=8, seed=row["series"])
        poster.setFixedSize(40, 56)
        poster.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(poster)

        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(2)
        column.addStretch(1)
        title = ElidedLabel(row["series"])
        title.setFont(ui_font(BODY_FAMILY, 14, 700))
        title.setStyleSheet("color: #E7E0ED;")
        title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        column.addWidget(title)
        stats = ElidedLabel(
            f"{int(row['watched'])} of {int(row['total'])} watched · "
            f"{count_word(int(row['seasons']), 'season')}")
        stats.setFont(ui_font(MONO_FAMILY, 11, 500))
        stats.setStyleSheet("color: #B9AAB7;")
        stats.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        column.addWidget(stats)
        column.addStretch(1)
        layout.addLayout(column, 1)

        pill = PillBadge(f"{int(row['percent'])}%", "ok")
        pill.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(pill, 0, Qt.AlignmentFlag.AlignVCenter)


class MiniSeasonCard(ClickableFrame):
    """Compact season tile used by the dashboard's 'Seasons of ...' strip."""

    def __init__(self, label, watched, total, note, fraction, parent=None):
        super().__init__(parent)
        self.setObjectName("seasonCard")
        self.setFixedHeight(106)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip(f"{label} · {watched} of {total} watched · {note}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 13, 16, 13)
        layout.setSpacing(0)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(10)
        title = ElidedLabel(label)
        title.setFont(ui_font(BODY_FAMILY, 16, 700))
        title.setStyleSheet(f"color: {ON_SURFACE}; background: transparent;")
        title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        stat = QLabel(f"{int(watched)}/{int(total)}")
        stat.setFont(ui_font(MONO_FAMILY, 12, 500))
        stat.setStyleSheet(f"color: {SECONDARY}; background: transparent;")
        stat.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        top.addWidget(title, 1, Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(stat, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(top)
        layout.addSpacing(3)

        desc = ElidedLabel(note)
        desc.setFont(ui_font(BODY_FAMILY, 12, 400))
        desc.setStyleSheet(f"color: {MUTED}; background: transparent;")
        desc.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(desc)
        layout.addSpacing(10)

        bar = ProgressLine(fraction, SECONDARY)
        bar.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(bar)


def windows_display_name():
    """Friendly Windows account name, falling back to the login name."""
    try:
        size = ctypes.c_ulong(257)
        buffer = ctypes.create_unicode_buffer(257)
        if ctypes.windll.secur32.GetUserNameExW(3, buffer, ctypes.byref(size)):
            name = buffer.value.strip()
            if name:
                return name
    except Exception:  # noqa: BLE001
        pass
    for key in ("USERNAME", "USER", "LOGNAME"):
        value = os.environ.get(key)
        if value:
            return value
    return "Viewer"


def season_group_state(group):
    """Return (status, in-progress episode or None, note) for a season group."""
    total = int(group["total"])
    watched = int(group["watched"])
    episodes = group["episodes"]
    in_progress = None
    for episode in episodes:
        if episode["watched"] or not episode["position_ms"]:
            continue
        if (in_progress is None
                or (episode.get("last_watched") or "")
                > (in_progress.get("last_watched") or "")):
            in_progress = episode
    status = series_status(watched, total, in_progress is not None)
    if total > 0 and watched >= total:
        note = "Every episode watched" if total == 1 else f"All {total} episodes watched"
    elif in_progress is not None:
        note = (
            f"Paused at {core.format_time(in_progress['position_ms'])} · "
            f"{core.episode_text(None, in_progress['episode'], in_progress['title'], include_season=False)}")
    elif watched > 0:
        remaining = total - watched
        note = f"{watched} watched · {count_word(remaining, 'episode')} left"
    else:
        note = f"{count_word(total, 'episode')} · not started"
    return status, in_progress, note


class MovieModel(RowsModel):
    """Watchlist rows; identity is the database id so watched toggles repaint."""

    KEY = "id"

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= len(self.rows):
            return None
        row = self.rows[index.row()]
        if role == Qt.ItemDataRole.ToolTipRole:
            title = row.get("title") or ""
            year = row.get("year")
            label = f"{title} ({year})" if year else title
            action = "mark unwatched" if row.get("watched") else "mark watched"
            return f"{label}\nClick to {action}"
        return super().data(index, role)


class MovieCardDelegate(QStyledItemDelegate):
    """Paints a 2:3 poster card with title, meta line and watched state."""

    MIN_WIDTH = 172
    TARGET_W = 180
    GAP_X = 24
    GAP_Y = 26
    META_H = 62
    RADIUS = 16

    def __init__(self, service, parent=None):
        super().__init__(parent)
        self.service = service
        self.series_keys = {}
        self.cell_size = QSize()
        self._pulses = {}

    def _repaint(self, _value):
        view = self.parent()
        if view is not None:
            try:
                view.viewport().update()
            except RuntimeError:
                pass

    def pulse_movie(self, movie_id, duration=280):
        """Flash a soft accent wash over a poster after its state changes."""
        if movie_id is None or not animations_enabled():
            return
        animator = self._pulses.get(movie_id)
        if animator is None:
            animator = ValueAnimator(self, self._repaint, duration)
            self._pulses[movie_id] = animator
        animator.set_value(1.0)
        animator.animate_to(0.0, duration)

    def pulse_amount(self, movie_id):
        animator = self._pulses.get(movie_id)
        return animator.value if animator is not None else 0.0

    def sizeHint(self, option, index):
        # Match the view's grid cell exactly so option.rect is the whole card
        # (without this Qt centres a tiny text-sized rect inside each cell).
        if self.cell_size.isValid() and not self.cell_size.isEmpty():
            return QSize(self.cell_size)
        width = self.TARGET_W + self.GAP_X
        return QSize(width, self.cell_height(width))

    @classmethod
    def poster_rect(cls, cell_rect):
        cell = QRectF(cell_rect)
        width = max(1.0, cell.width() - cls.GAP_X)
        return QRectF(cell.left(), cell.top(), width, round(width * 1.5))

    @classmethod
    def cell_height(cls, grid_width):
        width = max(1.0, float(grid_width) - cls.GAP_X)
        return int(round(round(width * 1.5) + cls.META_H + cls.GAP_Y))

    def key_for(self, row):
        title = row.get("title") or ""
        borrowed = self.series_keys.get(core.normalize_title(title))
        if borrowed:
            return borrowed[1]
        return self.service.movie_key(title)

    def paint(self, painter, option, index):
        row = index.data(Qt.ItemDataRole.UserRole)
        if not row:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        poster = self.poster_rect(option.rect)
        if poster.width() < 10 or poster.height() < 10:
            painter.restore()
            return
        watched = bool(row.get("watched"))
        focused = bool(option.state & QStyle.StateFlag.State_HasFocus)
        level = hover_level(self.parent(), option, index)
        hovered = level > 0.02
        pulse = self.pulse_amount(row.get("id"))
        title = row.get("title") or ""
        year = row.get("year")

        key = self.key_for(row)
        pixmap = self.service.scaled(
            key, max(1, int(poster.width())), max(1, int(poster.height())),
            painter.device().devicePixelRatioF())
        if pixmap is None:
            if core.normalize_title(title) not in self.series_keys:
                self.service.request_movie_poster(
                    title, row.get("query") or title, year)
            paint_placeholder(
                painter, poster, title, self.RADIUS, initials(title))
        else:
            draw_cover(painter, pixmap, poster, self.RADIUS, border=False)

        # State overlays, clipped to the poster's rounded corners.
        painter.save()
        painter.setClipPath(rounded_path(poster, self.RADIUS))
        if watched:
            painter.fillRect(poster, QColor(16, 13, 21, 112))
        if level > 0.01:
            painter.fillRect(
                poster, QColor(255, 255, 255,
                               int(round((12 if watched else 20) * level))))
        if pulse > 0.01:
            flash = QColor(PRIMARY)
            flash.setAlpha(int(round(70 * pulse)))
            painter.fillRect(poster, flash)
        painter.restore()

        # Outline ring: teal for watched, bright for hover / keyboard focus.
        if watched:
            ring = QPen(QColor(110, 231, 200, 170), 1.4)
        elif focused:
            ring = QPen(QColor(LINK), 1.6)
        elif level > 0.01:
            ring = QPen(
                blend_color(QColor(255, 255, 255, 20), QColor(OUTLINE_HOVER), level),
                1.0 + 0.4 * level)
        else:
            ring = QPen(QColor(255, 255, 255, 20), 1.0)
        painter.setPen(ring)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(
            rounded_path(poster.adjusted(0.5, 0.5, -0.5, -0.5), self.RADIUS - 0.5))

        if watched:
            self._paint_watched_badge(painter, poster, pulse)
        elif hovered or focused:
            self._paint_hover_hint(painter, poster, level if hovered else 1.0)

        # Title and meta line sit below the poster on the page background.
        left = poster.left() + 2.0
        width = max(10.0, poster.width() - 4.0)
        title_font = ui_font(BODY_FAMILY, 14, 700)
        painter.setFont(title_font)
        painter.setPen(QColor(ON_SURFACE))
        elided = QFontMetrics(title_font).elidedText(
            title, Qt.TextElideMode.ElideRight, int(width))
        painter.drawText(
            QRectF(left, poster.bottom() + 9, width, 20),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), elided)

        meta_font = ui_font(MONO_FAMILY, 11, 500)
        metrics = QFontMetrics(meta_font)
        painter.setFont(meta_font)
        meta_y = poster.bottom() + 30
        x = left
        if year:
            year_text = str(year)
            painter.setPen(QColor(MUTED))
            painter.drawText(
                QRectF(x, meta_y, width, 16),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                year_text)
            x += metrics.horizontalAdvance(year_text)
            status_text = "  ·  " + ("Watched" if watched else "To watch")
        else:
            status_text = "Watched" if watched else "To watch"
        remaining = max(0.0, left + width - x)
        painter.setPen(QColor(TERTIARY_TEXT if watched else MUTED))
        painter.drawText(
            QRectF(x, meta_y, remaining, 16),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            metrics.elidedText(status_text, Qt.TextElideMode.ElideRight, int(remaining)))
        painter.restore()

    def _paint_watched_badge(self, painter, poster, pulse=0.0):
        font_obj = ui_font(BODY_FAMILY, 11, 700)
        label = "Watched"
        glyph = 14.0
        width = 8 + glyph + 4 + QFontMetrics(font_obj).horizontalAdvance(label) + 10
        height = 24.0
        rect = QRectF(poster.right() - 10 - width, poster.top() + 10, width, height)
        if pulse > 0.01:
            grow = 1.6 * pulse
            rect = rect.adjusted(-grow, -grow, grow, grow)
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(TERTIARY_CONTAINER))
        painter.drawRoundedRect(rect, height / 2, height / 2)
        painter.setPen(QColor(ON_TERTIARY_CONTAINER))
        painter.setFont(icon_font(glyph, fill=True))
        painter.drawText(
            QRectF(rect.left() + 8, rect.top(), glyph, rect.height()),
            int(Qt.AlignmentFlag.AlignCenter), "check_circle")
        painter.setFont(font_obj)
        painter.drawText(
            QRectF(rect.left() + 8 + glyph + 4, rect.top(),
                   width - 8 - glyph - 4 - 8, rect.height()),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), label)
        painter.restore()

    def _paint_hover_hint(self, painter, poster, opacity=1.0):
        diameter = 28.0
        rect = QRectF(
            poster.right() - 10 - diameter, poster.top() + 10, diameter, diameter)
        painter.save()
        if opacity < 0.999:
            painter.setOpacity(max(0.0, min(1.0, float(opacity))))
        painter.setPen(QPen(QColor(255, 255, 255, 52), 1.0))
        painter.setBrush(QColor(16, 13, 21, 196))
        painter.drawEllipse(rect)
        painter.setPen(QColor("#FFFFFF"))
        painter.setFont(icon_font(17))
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), "check")
        painter.restore()


class MovieGridView(HoverTrackingMixin, QListView):
    """Icon-mode grid of movie poster cards; the page owns the mouse wheel."""

    resized = Signal()
    toggle_requested = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setUniformItemSizes(True)
        self.setSpacing(0)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.viewport().setAutoFillBackground(False)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setStyleSheet(
            "QListView { background: transparent; border: none; outline: none; }"
            "QListView::item { background: transparent; border: none; }"
            "QListView::item:selected { background: transparent; border: none; }")
        self._init_hover_tracking()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resized.emit()

    def wheelEvent(self, event):
        event.ignore()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            index = self.currentIndex()
            if index.isValid():
                self.toggle_requested.emit(index)
                event.accept()
                return
        super().keyPressEvent(event)

from string import Template

# ---------- stylesheet / theme ----------

STYLESHEET_TEMPLATE = """\
QMainWindow, QWidget#root { background-color: $BG; }
QWidget#page, QWidget#pageBody, QWidget#pageViewport, QWidget#plain { background: transparent; }
QLabel { background: transparent; }
QFrame#topBar { background-color: $BG; border-bottom: 1px solid $SEPARATOR; }
QFrame#navPill { background-color: $SURFACE_LOW; border: 1px solid $OUTLINE_SOFT; border-radius: 22px; }
QLabel#accentCaption { color: $MUTED; }
QFrame#footerBar { background-color: $SURFACE_LOWEST; border-top: 1px solid $SEPARATOR; }
QLabel#brandTitle { color: $ON_SURFACE; }
QLabel#footerStatus { color: $MUTED; }
QLabel#footerFolder { color: $MUTED; }
QLabel#countChip {
    background-color: $SURFACE;
    border: 1px solid $OUTLINE;
    border-radius: 14px;
    padding: 5px 12px;
    color: $ON_SURFACE_VARIANT;
}
QPushButton#iconButton {
    background-color: transparent;
    border: 1px solid $OUTLINE_SOFT;
    border-radius: 20px;
    padding: 0;
}
QFrame#filterBar {
    background-color: $SURFACE_LOW;
    border: 1px solid $OUTLINE_SOFT;
    border-radius: 20px;
}
QPushButton#primaryPill, QPushButton#primaryPillSmall {
    background-color: $PRIMARY;
    color: $ON_PRIMARY;
    border: none;
    padding: 0 20px;
}
QPushButton#primaryPill { border-radius: 19px; }
QPushButton#primaryPillSmall { border-radius: 17px; padding: 0 16px; }
QPushButton#primaryPill:disabled, QPushButton#primaryPillSmall:disabled {
    background-color: $DISABLED_PRIMARY_BG;
    color: $DISABLED_PRIMARY_FG;
}
QPushButton#secondaryPill {
    background-color: transparent;
    color: $ON_SURFACE;
    border: 1px solid $OUTLINE;
    border-radius: 19px;
    padding: 0 18px;
}
QPushButton#secondaryPill:disabled { color: $TEXT_DISABLED; border-color: $OUTLINE_SOFT; }
QPushButton#backPill {
    background-color: $SURFACE_LOW;
    color: $ON_SURFACE;
    border: 1px solid $OUTLINE_SOFT;
    border-radius: 18px;
    padding: 0 16px;
}
QPushButton#linkButton {
    background: transparent;
    border: none;
    color: $LINK;
    padding: 0;
    text-align: left;
}
QLabel#heroTitle, QLabel#heroTitleCompact { color: $ON_SURFACE; }
QLabel#heroMeta, QLabel#heroDesc, QLabel#heroDescCompact { color: $ON_SURFACE_VARIANT; }
QLabel#heroCaption { color: $SECONDARY; }
QProgressBar#heroBar {
    background-color: $SURFACE_HIGHEST;
    border: none;
    border-radius: 3px;
}
QProgressBar#heroBar::chunk { background-color: $SECONDARY_CONTAINER; border-radius: 3px; }
QLabel#sectionHeading, QLabel#panelTitle, QLabel#detailTitle { color: $ON_SURFACE; }
QLabel#detailCount { color: $SECONDARY; }
QLabel#detailDesc, QLabel#panelCaption { color: $ON_SURFACE_VARIANT; }
QLabel#mutedLabel { color: $MUTED; }
QLabel#emptyNote {
    color: $MUTED;
    background-color: $SURFACE_LOW;
    border: 1px dashed $OUTLINE;
    border-radius: 16px;
    padding: 22px;
}
QFrame#separator { background-color: $SEPARATOR; border: none; }
QFrame#detailPanel {
    background-color: $SURFACE_LOW;
    border: 1px solid $OUTLINE_SOFT;
    border-radius: 24px;
}
QFrame#seasonCard {
    background-color: $SURFACE;
    border: 1px solid $OUTLINE_SOFT;
    border-radius: 16px;
}
QFrame#profileBanner {
    background-color: $SURFACE_LOW;
    border: 1px solid $OUTLINE_SOFT;
    border-radius: 24px;
}
QFrame#statCard {
    background-color: $SURFACE_LOW;
    border: 1px solid $OUTLINE_SOFT;
    border-radius: 16px;
}
QFrame#panelCard {
    background-color: $SURFACE_LOW;
    border: 1px solid $OUTLINE_SOFT;
    border-radius: 22px;
}
QFrame#seriesRow {
    background-color: $SURFACE;
    border: 1px solid $OUTLINE_SOFT;
    border-radius: 14px;
}
QLineEdit#searchField {
    background-color: $SURFACE_LOW;
    border: 1px solid $OUTLINE_SOFT;
    border-radius: 22px;
    padding: 0 16px 0 8px;
    color: $ON_SURFACE;
    selection-background-color: $PRIMARY;
    selection-color: $ON_PRIMARY;
}
QLineEdit#searchField:focus { border-color: $OUTLINE_HOVER; }
QScrollArea#pageScroll { background: transparent; border: none; }
QScrollArea#pageScroll > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 2px 2px 2px 0; }
QScrollBar::handle:vertical { background: $SCROLL_HANDLE; min-height: 32px; border-radius: 3px; }
QScrollBar::handle:vertical:hover { background: $SCROLL_HANDLE_HOVER; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 8px; }
QScrollBar::handle:horizontal { background: $SCROLL_HANDLE; min-width: 32px; border-radius: 3px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QMenu {
    background-color: $SURFACE_HIGH;
    border: 1px solid $OUTLINE;
    border-radius: 12px;
    padding: 6px;
}
QMenu::item {
    background: transparent;
    color: $ON_SURFACE;
    padding: 8px 22px 8px 12px;
    border-radius: 8px;
}
QMenu::item:selected { background-color: $SURFACE_HIGHEST; }
QMenu::item:disabled { color: $TEXT_DISABLED_SOFT; }
QMenu::separator { height: 1px; background: $SEPARATOR; margin: 6px 8px; }
QMenu::icon { padding-left: 8px; }
QToolTip {
    background-color: $SURFACE_HIGH;
    color: $ON_SURFACE;
    border: 1px solid $OUTLINE;
    padding: 6px 8px;
    font-family: "Radio Canada Big";
    font-size: 12px;
}
"""

_ACCENT_FIELDS = (
    "BG", "SURFACE_LOW", "SURFACE", "SURFACE_HIGH", "SURFACE_HIGHEST",
    "SURFACE_LOWEST", "ON_SURFACE", "ON_SURFACE_VARIANT", "MUTED", "OUTLINE",
    "OUTLINE_SOFT", "OUTLINE_HOVER", "SEPARATOR", "PRIMARY", "PRIMARY_HOVER",
    "PRIMARY_PRESSED", "ON_PRIMARY", "DISABLED_PRIMARY_BG", "DISABLED_PRIMARY_FG",
    "LINK", "LINK_HOVER", "SECONDARY", "SECONDARY_CONTAINER", "CARD_HOVER",
)
_STYLE_CONSTANTS = {
    "SCROLL_HANDLE": "#3D3547",
    "SCROLL_HANDLE_HOVER": "#554862",
    "TEXT_DISABLED": "#7D7280",
    "TEXT_DISABLED_SOFT": "#9C8F9C",
}


def build_stylesheet():
    """Render the application QSS from the active palette tokens."""
    globals_ = globals()
    values = {name: globals_[name] for name in _ACCENT_FIELDS}
    values.update(_STYLE_CONSTANTS)
    return Template(STYLESHEET_TEMPLATE).substitute(values)


STYLESHEET = build_stylesheet()


def apply_theme(app, accent=None):
    """Install the dark theme for ``accent`` and register bundled fonts.

    Calling it again with a different accent (or after ``set_accent_tokens``)
    hot-swaps palette, stylesheet and fonts without recreating widgets.
    """
    if accent is not None:
        set_accent_tokens(accent)
    load_fonts()
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(BG))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(ON_SURFACE))
    palette.setColor(QPalette.ColorRole.Base, QColor(SURFACE_LOW))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(SURFACE))
    palette.setColor(QPalette.ColorRole.Text, QColor(ON_SURFACE))
    palette.setColor(QPalette.ColorRole.Button, QColor(SURFACE_HIGH))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(ON_SURFACE))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(PRIMARY))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(ON_PRIMARY))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(SURFACE_HIGH))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(ON_SURFACE))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(MUTED))
    palette.setColor(QPalette.ColorRole.Link, QColor(LINK))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText,
                 QPalette.ColorRole.WindowText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#7D7280"))
    app.setPalette(palette)
    app.setStyleSheet(build_stylesheet())
    app.setFont(ui_font(BODY_FAMILY, 14, 400))
    app._et_accent = CURRENT_ACCENT
    install_button_motion(app)


# ---------- main window ----------

FILTER_LABELS = (
    ("all", "All"),
    ("watching", "Watching"),
    ("unwatched", "Not watched"),
    ("watched", "Watched"),
)

MOVIE_FILTER_LABELS = (
    ("all", "All"),
    ("to_watch", "To watch"),
    ("watched", "Watched"),
)

PROFILE_BAR_COLORS = (PRIMARY, TERTIARY_TEXT, SECONDARY, LINK, "#B79CFF", "#7FB2FF")


def group_seasons(episodes):
    """Group ordered episode rows into ordered season groups."""
    groups = {}
    for episode in episodes:
        key = episode["season"]
        group = groups.get(key)
        if group is None:
            group = {"season": key, "total": 0, "watched": 0, "episodes": []}
            groups[key] = group
        group["total"] += 1
        group["watched"] += int(episode["watched"] or 0)
        group["episodes"].append(episode)
    return sorted(groups.values(), key=lambda g: (g["season"] is not None, g["season"] or 0))


def sort_shelf_rows(rows):
    active = sorted(
        (row for row in rows if row["in_progress"]),
        key=lambda row: row["resume"].get("last_watched") or "", reverse=True)
    rest = sorted(
        (row for row in rows if not row["in_progress"]),
        key=lambda row: (-row["percent"], -row["watched"], row["series"].casefold()))
    return active + rest


class EpisodeTracker(QMainWindow):
    def __init__(self, background=False):
        super().__init__()
        self.background = background
        self._window_ready = False
        self._saved_geometry = None
        self._saved_maximized = False
        self.db = core.Database(DB_PATH)
        self.root_folder = self.db.setting("media_root", r"C:\Users\tajpr\Downloads\Movie")
        self.current_path = None
        self.last_position = None
        self.last_duration = None
        self.last_saved_at = 0.0
        self.monitor_running = True
        self.exiting = False
        self._exited = False
        self._scanning = False
        self._pending_refresh = True
        self._hide_notified = False

        self.current_view = "dashboard"
        self.current_series = None
        self.current_season = None
        self.shelf_filter = "all"
        self.movies_filter = "all"
        self._movies_sig = None
        self._movies_layout_sig = None
        self._dashboard_sig = None
        self._movie_keys_cache = None
        self._movie_clicks = {}
        self._movie_click_guard = (None, 0.0)
        self.library_selected = None
        self._detail_sig = None
        self._library_sig = None
        self._library_rows_sig = None
        self._profile_sig = None
        self._series_sig = None
        self._series_cache = None
        self._artwork_flush_scheduled = False
        self._last_status = None
        self._reset_view_on_show = False
        self._season_path = None
        self._season_episodes = []
        self._season_syncing = False
        self._library_syncing = False
        self._page_layouts = []
        self._accent_buttons = {}

        # Restore the saved accent before any widget is constructed so every
        # first paint already uses the chosen palette.
        self.accent = normalize_accent(self.db.setting("accent", DEFAULT_ACCENT))
        app = QApplication.instance()
        if app is not None:
            set_accent_tokens(self.accent)
            apply_theme(app, self.accent)

        self.signals = AppSignals()
        self.signals.status.connect(self.set_status)
        self.signals.progress.connect(self.on_progress)
        self.signals.scan_done.connect(self.on_scan_done)
        self.signals.show.connect(self.show_window)
        self.signals.exit.connect(self.exit_application)
        self.signals.artwork.connect(self.on_artwork_ready)
        self.artwork = artwork.ArtworkService(self.signals.artwork.emit)

        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(1000, 660)
        self.resize(1280, 800)
        self.setWindowIcon(self.load_icon())

        self.build_ui()
        self.apply_dark_title_bar()
        self.center_on_screen()
        self._geometry_timer = QTimer(self)
        self._geometry_timer.setSingleShot(True)
        self._geometry_timer.timeout.connect(self._save_window_state)
        self._restore_window_state()
        self._window_ready = True
        self.start_tray()
        self.start_monitor()
        self.start_show_waiter()
        QTimer.singleShot(0, self.start_scan)

    # ---------- window / shell ----------

    def load_icon(self):
        if ICON_PATH.is_file():
            return QIcon(str(ICON_PATH))
        return self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)

    def center_on_screen(self):
        screen = QApplication.primaryScreen()
        if screen is not None:
            geometry = screen.availableGeometry()
            self.move(
                geometry.center().x() - self.width() // 2,
                geometry.center().y() - self.height() // 2,
            )

    def apply_dark_title_bar(self):
        try:
            hwnd = int(self.winId())
            enabled = ctypes.c_int(1)
            for attribute in (20, 19):
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attribute, ctypes.byref(enabled), ctypes.sizeof(enabled))
        except Exception:  # noqa: BLE001
            pass

    def build_ui(self):
        central = QWidget()
        central.setObjectName("root")
        central.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self.build_header())
        self.stack = AnimatedStackedWidget()
        self.dashboard_page = self.build_dashboard_page()
        self.library_page = self.build_library_page()
        self.movies_page = self.build_movies_page()
        self.profile_page = self.build_profile_page()
        self.season_page = self.build_season_page()
        for page in (self.dashboard_page, self.library_page, self.movies_page,
                     self.profile_page, self.season_page):
            self.stack.addWidget(page)
        root.addWidget(self.stack, 1)
        root.addWidget(self.build_footer())

        self.show_dashboard()

    def build_header(self):
        bar = QFrame()
        bar.setObjectName("topBar")
        bar.setFixedHeight(76)
        self._header_grid = QGridLayout(bar)
        self._header_grid.setContentsMargins(24, 0, 24, 0)
        self._header_grid.setHorizontalSpacing(12)
        self._header_grid.setVerticalSpacing(0)

        brand = QHBoxLayout()
        brand.setContentsMargins(0, 0, 0, 0)
        brand.setSpacing(10)
        brand.addWidget(BrandBadge("movie", 38), 0, Qt.AlignmentFlag.AlignVCenter)
        title = QLabel("EpisodeTracker")
        title.setObjectName("brandTitle")
        title.setFont(ui_font(DISPLAY_FAMILY, 24, 700, -0.2))
        brand.addWidget(title, 0, Qt.AlignmentFlag.AlignVCenter)
        brand.addStretch(1)

        nav_frame = QFrame()
        nav_frame.setObjectName("navPill")
        nav_layout = QHBoxLayout(nav_frame)
        nav_layout.setContentsMargins(4, 4, 4, 4)
        nav_layout.setSpacing(2)
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.dashboard_button = NavButton("Dashboard", "theaters")
        self.library_button = NavButton("Libraries", "collections_bookmark")
        self.movies_button = NavButton("Movies", "local_movies")
        self.profile_button = NavButton("Profile", "person")
        for button in (self.dashboard_button, self.library_button,
                       self.movies_button, self.profile_button):
            self.nav_group.addButton(button)
            nav_layout.addWidget(button)
        self.dashboard_button.clicked.connect(self.show_dashboard)
        self.library_button.clicked.connect(self.show_library)
        self.movies_button.clicked.connect(self.show_movies)
        self.profile_button.clicked.connect(self.show_profile)

        right = QHBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(12)
        right.addStretch(1)
        self.count_chip = QLabel("")
        self.count_chip.setObjectName("countChip")
        self.count_chip.setFont(ui_font(MONO_FAMILY, 12, 500))
        self.count_chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.count_chip.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        right.addWidget(self.count_chip, 0, Qt.AlignmentFlag.AlignVCenter)

        self.settings_button = MotionButton()
        self.settings_button.setObjectName("iconButton")
        self.settings_button.setFixedSize(40, 40)
        self.settings_button.setIcon(glyph_icon("settings", ON_SURFACE_VARIANT, 20))
        self.settings_button.setIconSize(QSize(20, 20))
        self.settings_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_button.setToolTip("Settings")
        self.settings_button.clicked.connect(self.open_settings_menu)
        right.addWidget(self.settings_button, 0, Qt.AlignmentFlag.AlignVCenter)

        self._header_grid.addLayout(brand, 0, 0)
        self._header_grid.addWidget(nav_frame, 0, 1, Qt.AlignmentFlag.AlignCenter)
        self._header_grid.addLayout(right, 0, 2)
        self._header_grid.setColumnMinimumWidth(0, 240)
        self._header_grid.setColumnMinimumWidth(2, 240)
        self._header_grid.setColumnStretch(0, 1)
        self._header_grid.setColumnStretch(1, 0)
        self._header_grid.setColumnStretch(2, 1)

        self.build_settings_menu()
        return bar

    def build_settings_menu(self):
        self.settings_menu = QMenu(self)
        self.settings_menu.setFont(ui_font(BODY_FAMILY, 13, 600))
        self.settings_menu.setWindowFlags(
            self.settings_menu.windowFlags()
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint)
        self.settings_menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self.folder_action = self.settings_menu.addAction(
            glyph_icon("folder_open", ON_SURFACE_VARIANT, 16), "Choose media folder…")
        self.folder_action.setIconVisibleInMenu(True)
        self.folder_action.triggered.connect(self.choose_folder)

        self.startup_check = QAction("Start with Windows", self)
        self.startup_check.setCheckable(True)
        self.startup_check.setChecked(core.is_startup_enabled(SCRIPT_PATH))
        self.startup_check.triggered.connect(self.toggle_startup)
        self.settings_menu.addAction(self.startup_check)

        self.rescan_action = self.settings_menu.addAction(
            glyph_icon("refresh", ON_SURFACE_VARIANT, 16), "Rescan library")
        self.rescan_action.triggered.connect(self.start_scan)

        self.settings_menu.addSeparator()
        self.accent_action = QWidgetAction(self.settings_menu)
        self.accent_action.setDefaultWidget(self.build_accent_picker())
        self.settings_menu.addAction(self.accent_action)
        self.settings_menu.addSeparator()
        self.exit_action = self.settings_menu.addAction(
            glyph_icon("close", ON_SURFACE_VARIANT, 16), "Exit EpisodeTracker")
        self.exit_action.triggered.connect(self.request_exit)
        self._sync_startup_action()

    def build_accent_picker(self):
        holder = QWidget(self.settings_menu)
        holder.setObjectName("accentPicker")
        holder.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(12, 8, 12, 10)
        layout.setSpacing(8)
        caption = QLabel("Accent color")
        caption.setObjectName("accentCaption")
        caption.setFont(ui_font(MONO_FAMILY, 11, 500))
        layout.addWidget(caption)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)
        self.accent_group = QButtonGroup(self)
        self.accent_group.setExclusive(True)
        for index, key in enumerate(ACCENT_NAMES):
            button = AccentSwatch(key)
            button.setChecked(key == CURRENT_ACCENT)
            button.clicked.connect(lambda _=False, name=key: self.set_accent(name))
            self.accent_group.addButton(button)
            self._accent_buttons[key] = button
            grid.addWidget(button, index // 4, index % 4)
        layout.addLayout(grid)
        return holder

    def set_accent(self, key, persist=True):
        """Switch the whole UI to an accent preset and remember the choice."""
        key = normalize_accent(key)
        self.accent = key
        if persist:
            try:
                self.db.set_setting("accent", key)
            except Exception:  # noqa: BLE001
                pass
        set_accent_tokens(key)
        app = QApplication.instance()
        if app is not None:
            apply_theme(app, key)
        self._sync_accent_buttons()
        self._refresh_accent_widgets()

    def _sync_accent_buttons(self):
        target = self._accent_buttons.get(CURRENT_ACCENT)
        if target is not None:
            target.setChecked(True)

    def _refresh_accent_widgets(self):
        """Repaint/refresh every widget that captured palette colors."""
        self.settings_button.setIcon(glyph_icon("settings", ON_SURFACE_VARIANT, 20))
        self.folder_action.setIcon(glyph_icon("folder_open", ON_SURFACE_VARIANT, 16))
        self.rescan_action.setIcon(glyph_icon("refresh", ON_SURFACE_VARIANT, 16))
        self.exit_action.setIcon(glyph_icon("close", ON_SURFACE_VARIANT, 16))
        self._sync_startup_action()
        self.back_button.setIcon(glyph_icon("arrow_back", ON_SURFACE, 18))
        # Force page builders that captured colors in inline styles to rebuild.
        self._profile_sig = None
        self._library_sig = None
        self._library_rows_sig = None
        self._detail_sig = None
        self._series_sig = None
        self._movies_sig = None
        self._movie_keys_cache = None
        self._movies_layout_sig = None
        self._dashboard_sig = None
        if self.isVisible():
            self.refresh_visible(force=True)
        for widget in (self.shelf_view, self.library_view, self.movies_view,
                       self.episode_view, self.hero, self.season_hero):
            target = widget.viewport() if hasattr(widget, "viewport") else widget
            target.update()

    def _sync_startup_action(self):
        enabled = core.is_startup_enabled(SCRIPT_PATH)
        self.startup_check.blockSignals(True)
        self.startup_check.setChecked(enabled)
        self.startup_check.blockSignals(False)
        self.startup_check.setIcon(
            glyph_icon("check", TERTIARY_TEXT, 16) if enabled else QIcon())

    def open_settings_menu(self):
        self._sync_startup_action()
        menu = self.settings_menu
        menu.ensurePolished()
        menu.adjustSize()
        anchor = self.settings_button.mapToGlobal(
            QPoint(self.settings_button.width(), self.settings_button.height() + 6))
        menu.popup(QPoint(anchor.x() - menu.sizeHint().width(), anchor.y()))

    def build_footer(self):
        bar = QFrame()
        bar.setObjectName("footerBar")
        bar.setFixedHeight(34)
        self._footer_layout = QHBoxLayout(bar)
        self._footer_layout.setContentsMargins(24, 0, 24, 0)
        self._footer_layout.setSpacing(8)
        self.status_label = ElidedLabel("Monitoring PotPlayer", Qt.TextElideMode.ElideRight)
        self.status_label.setObjectName("footerStatus")
        self.status_label.setFont(ui_font(BODY_FAMILY, 12, 400))
        self._footer_layout.addWidget(self.status_label, 1)
        self._footer_layout.addWidget(
            GlyphBox("folder_open", MUTED, 14), 0, Qt.AlignmentFlag.AlignVCenter)
        self.folder_label = ElidedLabel(inline_folder(self.root_folder), Qt.TextElideMode.ElideMiddle)
        self.folder_label.setObjectName("footerFolder")
        self.folder_label.setFont(ui_font(MONO_FAMILY, 11, 500))
        self.folder_label.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self.folder_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.folder_label.setToolTip(str(self.root_folder))
        self._footer_layout.addWidget(
            self.folder_label, 0, Qt.AlignmentFlag.AlignVCenter)
        self._update_folder_label(self.root_folder)
        return bar

    def _update_folder_label(self, folder):
        self.folder_label.setText(inline_folder(folder))
        self.folder_label.setToolTip(str(folder))
        # Hug the text (capped) so the folder glyph sits right beside the path.
        metrics = QFontMetrics(self.folder_label.font())
        width = metrics.horizontalAdvance(self.folder_label.fullText()) + 2
        self.folder_label.setFixedWidth(max(60, min(420, width)))

    def make_scroll_page(self):
        page = QWidget()
        page.setObjectName("page")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QScrollArea()
        scroll.setObjectName("pageScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.viewport().setObjectName("pageViewport")
        scroll.viewport().setAutoFillBackground(False)
        container = QWidget()
        container.setObjectName("pageBody")
        container.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(24, 6, 24, 28)
        layout.setSpacing(0)
        scroll.setWidget(container)
        outer.addWidget(scroll)
        self._page_layouts.append(layout)
        return page, scroll, layout

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_page_margins()

    def _update_page_margins(self):
        margin = max(24, (self.width() - 1240) // 2)
        for layout in getattr(self, "_page_layouts", []):
            layout.setContentsMargins(margin, 6, margin, 28)
        grid = getattr(self, "_header_grid", None)
        if grid is not None:
            grid.setContentsMargins(margin, 0, margin, 0)
        footer = getattr(self, "_footer_layout", None)
        if footer is not None:
            footer.setContentsMargins(margin, 0, margin, 0)

    def section_heading(self, text):
        label = QLabel(text)
        label.setObjectName("sectionHeading")
        label.setFont(ui_font(DISPLAY_FAMILY, 22, 700, -0.15))
        return label


    # ---------- page construction ----------

    def build_dashboard_page(self):
        page, scroll, layout = self.make_scroll_page()
        self.dashboard_scroll = scroll
        self.dashboard_body = layout

        self.hero = HeroBanner(self.artwork)
        layout.addWidget(self.hero)
        layout.addSpacing(26)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(14)
        header.addWidget(
            self.section_heading("Your series shelf"), 0, Qt.AlignmentFlag.AlignVCenter)
        explore = MotionButton("Explore libraries →")
        explore.setObjectName("linkButton")
        explore.setFont(ui_font(BODY_FAMILY, 13, 700))
        explore.setCursor(Qt.CursorShape.PointingHandCursor)
        explore.clicked.connect(self.show_library)
        header.addWidget(explore, 0, Qt.AlignmentFlag.AlignVCenter)
        header.addStretch(1)

        filter_bar = QFrame()
        filter_bar.setObjectName("filterBar")
        filter_layout = QHBoxLayout(filter_bar)
        filter_layout.setContentsMargins(4, 4, 4, 4)
        filter_layout.setSpacing(2)
        self.filter_group = QButtonGroup(self)
        self.filter_group.setExclusive(True)
        self.filter_buttons = {}
        for key, label in FILTER_LABELS:
            button = FilterButton(label)
            self.filter_buttons[key] = button
            self.filter_group.addButton(button)
            filter_layout.addWidget(button)
            button.clicked.connect(
                lambda _=False, selected=key: self.set_shelf_filter(selected))
        header.addWidget(filter_bar, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(header)
        layout.addSpacing(14)

        self.shelf_model = SeriesModel()
        self.shelf_view = ShelfView(
            gap=SeriesCardDelegate.GAP, card_h=SeriesCardDelegate.CARD_H, columns=3)
        self.shelf_delegate = SeriesCardDelegate(self.artwork, self.shelf_view)
        self.shelf_view.setItemDelegate(self.shelf_delegate)
        self.shelf_view.setModel(self.shelf_model)
        self.shelf_delegate.open_requested.connect(self.show_series)
        self.shelf_delegate.play_requested.connect(self.play_episode)
        self.shelf_view.activated.connect(self._on_shelf_activated)
        self.shelf_clip = ShelfClip(self.shelf_view, bleed=24)
        self.shelf_clip.setFixedHeight(
            SeriesCardDelegate.CARD_H + SeriesCardDelegate.GAP)
        layout.addWidget(self.shelf_clip)

        self.shelf_empty = make_empty_note("")
        self.shelf_empty.setVisible(False)
        layout.addWidget(self.shelf_empty)

        self.dash_seasons_host = QWidget()
        self.dash_seasons_host.setObjectName("plain")
        self.dash_seasons_layout = QVBoxLayout(self.dash_seasons_host)
        self.dash_seasons_layout.setContentsMargins(0, 0, 0, 0)
        self.dash_seasons_layout.setSpacing(0)
        layout.addWidget(self.dash_seasons_host)
        layout.addStretch(1)
        return page

    def build_library_page(self):
        page, scroll, layout = self.make_scroll_page()
        self.library_scroll = scroll
        self.library_body = layout

        host = QWidget()
        host.setObjectName("plain")
        columns = QHBoxLayout(host)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(24)

        left = QWidget()
        left.setObjectName("plain")
        left.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)

        heading = QHBoxLayout()
        heading.setContentsMargins(0, 0, 0, 0)
        heading.setSpacing(10)
        heading.addWidget(self.section_heading("Series libraries"))
        heading.addStretch(1)
        self.library_count = QLabel("")
        self.library_count.setObjectName("mutedLabel")
        self.library_count.setFont(ui_font(MONO_FAMILY, 12, 500))
        heading.addWidget(self.library_count, 0, Qt.AlignmentFlag.AlignVCenter)
        left_layout.addLayout(heading)
        left_layout.addSpacing(14)

        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("searchField")
        self.search_edit.setPlaceholderText("Search series…")
        self.search_edit.setFont(ui_font(BODY_FAMILY, 14, 400))
        self.search_edit.setFixedHeight(44)
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.addAction(
            glyph_icon("search", MUTED, 18), QLineEdit.ActionPosition.LeadingPosition)
        self.search_edit.textChanged.connect(self.on_library_search)
        left_layout.addWidget(self.search_edit)
        left_layout.addSpacing(14)

        self.library_model = SeriesModel()
        self.library_proxy = SeriesFilterProxy(self)
        self.library_proxy.setSourceModel(self.library_model)
        self.library_proxy.setDynamicSortFilter(True)
        self.library_view = InkListView()
        self.library_view.setFlow(QListView.Flow.TopToBottom)
        self.library_view.setWrapping(False)
        self.library_view.setResizeMode(QListView.ResizeMode.Adjust)
        self.library_view.setSpacing(0)
        self.library_view.setCursor(Qt.CursorShape.PointingHandCursor)
        self.library_view.setItemDelegate(
            LibrarySeriesDelegate(self.artwork, self.library_view))
        self.library_view.setModel(self.library_proxy)
        self.library_view.setFixedHeight(0)
        self.library_view.selectionModel().selectionChanged.connect(
            self._on_library_selection)
        self.library_proxy.rowsInserted.connect(self._sync_library_list_height)
        self.library_proxy.rowsRemoved.connect(self._sync_library_list_height)
        self.library_proxy.modelReset.connect(self._sync_library_list_height)
        self.library_proxy.layoutChanged.connect(self._sync_library_list_height)
        left_layout.addWidget(self.library_view)

        self.library_empty = make_empty_note(
            "No series match your search. Try a different title.")
        self.library_empty.setVisible(False)
        left_layout.addWidget(self.library_empty)
        left_layout.addStretch(1)

        right = QWidget()
        right.setObjectName("plain")
        right.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)
        self.library_detail_host = QWidget()
        self.library_detail_host.setObjectName("plain")
        self.library_detail_layout = QVBoxLayout(self.library_detail_host)
        self.library_detail_layout.setContentsMargins(0, 0, 0, 0)
        self.library_detail_layout.setSpacing(0)
        right_layout.addWidget(self.library_detail_host)

        columns.addWidget(left, 5)
        columns.addWidget(right, 7)
        layout.addWidget(host)
        layout.addStretch(1)
        return page

    def build_movies_page(self):
        page, scroll, layout = self.make_scroll_page()
        self.movies_scroll = scroll
        self.movies_body = layout

        heading = QHBoxLayout()
        heading.setContentsMargins(0, 0, 0, 0)
        heading.setSpacing(14)
        heading.addWidget(
            self.section_heading("Movie watchlist"), 0,
            Qt.AlignmentFlag.AlignVCenter)
        heading.addStretch(1)
        self.movies_count = QLabel("")
        self.movies_count.setObjectName("mutedLabel")
        self.movies_count.setFont(ui_font(MONO_FAMILY, 12, 500))
        heading.addWidget(self.movies_count, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(heading)
        layout.addSpacing(4)

        subtitle = QLabel(
            "Films and specials to watch, kept alongside your series. "
            "Click a poster to mark it watched.")
        subtitle.setObjectName("mutedLabel")
        subtitle.setFont(ui_font(BODY_FAMILY, 13, 400))
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)
        layout.addSpacing(16)

        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(0, 0, 0, 0)
        toolbar.setSpacing(14)
        filter_bar = QFrame()
        filter_bar.setObjectName("filterBar")
        filter_layout = QHBoxLayout(filter_bar)
        filter_layout.setContentsMargins(4, 4, 4, 4)
        filter_layout.setSpacing(2)
        self.movie_filter_group = QButtonGroup(self)
        self.movie_filter_group.setExclusive(True)
        self.movie_filter_buttons = {}
        for key, label in MOVIE_FILTER_LABELS:
            button = FilterButton(label)
            self.movie_filter_buttons[key] = button
            self.movie_filter_group.addButton(button)
            filter_layout.addWidget(button)
            button.clicked.connect(
                lambda _=False, selected=key: self.set_movies_filter(selected))
        toolbar.addWidget(filter_bar, 0, Qt.AlignmentFlag.AlignVCenter)
        toolbar.addStretch(1)

        self.movies_search = QLineEdit()
        self.movies_search.setObjectName("searchField")
        self.movies_search.setPlaceholderText("Search movies…")
        self.movies_search.setFont(ui_font(BODY_FAMILY, 13, 400))
        self.movies_search.setFixedSize(280, 40)
        self.movies_search.setClearButtonEnabled(True)
        self.movies_search.addAction(
            glyph_icon("search", MUTED, 17),
            QLineEdit.ActionPosition.LeadingPosition)
        self.movies_search.textChanged.connect(self.on_movies_search)
        toolbar.addWidget(self.movies_search, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(toolbar)
        layout.addSpacing(20)

        self.movies_model = MovieModel()
        self.movies_view = MovieGridView()
        self.movies_delegate = MovieCardDelegate(self.artwork, self.movies_view)
        self.movies_view.setItemDelegate(self.movies_delegate)
        self.movies_view.setModel(self.movies_model)
        self.movies_view.setFixedHeight(0)
        self.movies_view.clicked.connect(self._on_movie_clicked)
        self.movies_view.toggle_requested.connect(self._on_movie_toggle_requested)
        self.movies_view.resized.connect(self._on_movies_resized)
        layout.addWidget(self.movies_view)

        self.movies_empty = make_empty_note("Your movie watchlist is empty.")
        self.movies_empty.setVisible(False)
        layout.addWidget(self.movies_empty)
        layout.addStretch(1)
        return page

    def build_profile_page(self):
        page, scroll, layout = self.make_scroll_page()
        self.profile_scroll = scroll
        self.profile_body = layout
        return page

    def build_season_page(self):
        page, scroll, layout = self.make_scroll_page()
        self.season_scroll = scroll
        self.season_body = layout

        back_row = QHBoxLayout()
        back_row.setContentsMargins(0, 0, 0, 0)
        back_row.setSpacing(0)
        self.back_button = MotionButton("Back to series")
        self.back_button.setObjectName("backPill")
        self.back_button.setFont(ui_font(BODY_FAMILY, 13, 600))
        self.back_button.setIcon(glyph_icon("arrow_back", ON_SURFACE, 18))
        self.back_button.setIconSize(QSize(18, 18))
        self.back_button.setFixedHeight(36)
        self.back_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_button.clicked.connect(self.go_back)
        back_row.addWidget(self.back_button)
        back_row.addStretch(1)
        layout.addLayout(back_row)
        layout.addSpacing(12)

        self.season_hero = HeroBanner(self.artwork, compact=True)
        self.play_button = self.season_hero.primary_button
        self.watched_button = self.season_hero.secondary_button
        layout.addWidget(self.season_hero)
        layout.addSpacing(22)

        heading = QHBoxLayout()
        heading.setContentsMargins(0, 0, 0, 0)
        heading.setSpacing(14)
        heading.addWidget(self.section_heading("Episodes"), 0, Qt.AlignmentFlag.AlignVCenter)
        self.season_summary = QLabel("")
        self.season_summary.setFont(ui_font(MONO_FAMILY, 12, 500))
        self.season_summary.setStyleSheet("color: #B9AAB7;")
        heading.addWidget(self.season_summary, 0, Qt.AlignmentFlag.AlignVCenter)
        heading.addStretch(1)
        hint = QLabel("Double-click an episode to play")
        hint.setFont(ui_font(BODY_FAMILY, 12, 400))
        hint.setStyleSheet("color: #B9AAB7;")
        heading.addWidget(hint, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(heading)
        layout.addSpacing(14)

        self.episode_model = EpisodeModel()
        self.episode_view = InkListView()
        self.episode_view.setFlow(QListView.Flow.TopToBottom)
        self.episode_view.setWrapping(False)
        self.episode_view.setResizeMode(QListView.ResizeMode.Adjust)
        self.episode_view.setSpacing(0)
        self.episode_view.setCursor(Qt.CursorShape.PointingHandCursor)
        self.episode_view.setItemDelegate(EpisodeDelegate(self.artwork, self.episode_view))
        self.episode_view.setModel(self.episode_model)
        self.episode_view.activated.connect(self.play_row)
        self.episode_view.selectionModel().selectionChanged.connect(
            self._on_episode_selected)
        layout.addWidget(self.episode_view)

        self.episode_empty = make_empty_note("No episodes found in this season yet.")
        self.episode_empty.setVisible(False)
        layout.addWidget(self.episode_empty)
        layout.addStretch(1)
        return page


    # ---------- data helpers ----------

    def set_status(self, text):
        if text == self._last_status:
            return
        self._last_status = text
        self.status_label.setText(text)
        self.status_label.setToolTip(text)

    def _build_series_row(self, base, episodes):
        total = int(base["total"] or 0)
        watched = int(base["watched"] or 0)
        groups = group_seasons(episodes)
        in_progress, next_episode = pick_resume_episode(episodes)
        percent = percent_of(watched, total)
        if in_progress is not None:
            position = int(in_progress["position_ms"] or 0)
            duration = int(in_progress["duration_ms"] or 0)
            blurb = f"Paused at {core.format_time(position)}"
            if duration:
                blurb += f" of {core.format_time(duration)}"
            next_label = f"Paused · {episode_label(in_progress)}"
        elif total > 0 and watched >= total:
            blurb = (
                "Every episode watched" if total == 1
                else f"All {total} episodes watched")
            next_label = "All caught up"
        elif next_episode is not None:
            if watched > 0:
                blurb = f"{count_word(total - watched, 'episode')} left to watch"
            else:
                blurb = f"Ready to start · {count_word(total, 'episode')}"
            next_label = f"Up next · {episode_label(next_episode)}"
        else:
            blurb = "No episodes indexed"
            next_label = "No episodes yet"
        return {
            "series": base["series"],
            "total": total,
            "watched": watched,
            "last_watched": base.get("last_watched"),
            "seasons": len(groups),
            "groups": groups,
            "episodes": episodes,
            "status": series_status(watched, total, in_progress is not None),
            "in_progress": in_progress is not None,
            "resume": in_progress,
            "next_episode": next_episode,
            "next_label": next_label,
            "blurb": blurb,
            "percent": percent,
            "fraction": (watched / total) if total else 0.0,
            "list_desc": f"{count_word(len(groups), 'season')} · {blurb}",
        }

    def collect_series(self):
        """Build the shelf rows, reusing the last result when nothing changed.

        One aggregate query fingerprints the database; only when it differs
        from the previous call do we fetch episode rows (in a single query)
        and rebuild the row dicts.
        """
        signature = self.db.series_state_signature()
        if self._series_cache is not None and signature == self._series_sig:
            return self._series_cache
        rows = []
        for name, episode_rows in self.db.series_bundles():
            episodes = [dict(row) for row in episode_rows]
            total = len(episodes)
            watched = sum(int(episode["watched"] or 0) for episode in episodes)
            newest = max(
                (episode.get("last_watched") or "" for episode in episodes),
                default="")
            base = {
                "series": name,
                "total": total,
                "watched": watched,
                "last_watched": newest or None,
            }
            rows.append(self._build_series_row(base, episodes))
        ordered = sort_shelf_rows(rows)
        self._series_sig = signature
        self._series_cache = ordered
        return ordered

    # ---------- dashboard ----------

    def set_shelf_filter(self, key):
        if key not in {name for name, _ in FILTER_LABELS}:
            key = "all"
        self.shelf_filter = key
        self.refresh_dashboard()

    def _on_shelf_activated(self, index):
        row = index.data(Qt.ItemDataRole.UserRole)
        if row:
            self.show_series(row["series"])

    def refresh_dashboard(self):
        rows = self.collect_series()
        self._update_count_chip()
        signature = (
            CURRENT_ACCENT,
            self.shelf_filter,
            tuple(
                (row["series"], row["total"], row["watched"], row["percent"],
                 row["status"], row["next_label"], row["blurb"],
                 row["next_episode"]["path"] if row.get("next_episode") else None,
                 row["resume"]["path"] if row.get("resume") else None,
                 row["resume"]["position_ms"] if row.get("resume") else 0,
                 row["resume"]["duration_ms"] if row.get("resume") else 0,
                 tuple((group["season"], group["total"], group["watched"])
                       for group in row["groups"]))
                for row in rows
            ),
        )
        if signature == self._dashboard_sig:
            return
        self._dashboard_sig = signature

        if rows:
            self._update_dashboard_hero(rows[0])
            self.hero.setVisible(True)
        else:
            self.hero.setVisible(False)

        counts = {
            "all": len(rows),
            "watching": sum(
                1 for row in rows if 0 < row["watched"] < row["total"]),
            "unwatched": sum(1 for row in rows if row["watched"] == 0),
            "watched": sum(
                1 for row in rows if row["total"] > 0 and row["watched"] >= row["total"]),
        }
        labels = dict(FILTER_LABELS)
        for key, button in self.filter_buttons.items():
            button.setText(f"{labels[key]} ({counts[key]})")
        if self.shelf_filter not in labels:
            self.shelf_filter = "all"
        self.filter_buttons[self.shelf_filter].setChecked(True)

        if self.shelf_filter == "watching":
            filtered = [
                row for row in rows if 0 < row["watched"] < row["total"]]
        elif self.shelf_filter == "unwatched":
            filtered = [row for row in rows if row["watched"] == 0]
        elif self.shelf_filter == "watched":
            filtered = [
                row for row in rows
                if row["total"] > 0 and row["watched"] >= row["total"]]
        else:
            filtered = list(rows)

        self.shelf_model.set_rows(filtered)
        if filtered:
            row_count = (len(filtered) + 2) // 3
            self.shelf_empty.setVisible(False)
            self.shelf_clip.setVisible(True)
            self.shelf_clip.setFixedHeight(
                row_count * (SeriesCardDelegate.CARD_H + SeriesCardDelegate.GAP))
            self.shelf_view.viewport().update()
        else:
            self.shelf_clip.setVisible(False)
            self.shelf_empty.setVisible(True)
            if not rows:
                text = ("No episodes indexed yet. Open the settings menu and choose "
                        "your media folder to build the shelf.")
            elif self.shelf_filter == "watching":
                text = "Nothing is part-way through right now. Try another filter."
            elif self.shelf_filter == "unwatched":
                text = "Every series on the shelf has been started. Try another filter."
            elif self.shelf_filter == "watched":
                text = "No series is finished yet. Keep watching and it will show up here."
            else:
                text = "No series to show yet."
            self.shelf_empty.setText(text)

        self._refresh_dashboard_seasons(rows[0] if rows else None)

    def _update_dashboard_hero(self, featured):
        series = featured["series"]
        watched = int(featured["watched"])
        total = int(featured["total"])
        in_progress = featured["resume"]
        next_episode = featured["next_episode"]
        inprog = (
            in_progress is not None
            and in_progress.get("position_ms") and in_progress.get("duration_ms"))
        primary_text = secondary_text = None
        primary = secondary = None
        primary_icon = "play_arrow"
        secondary_icon = "check_circle"

        if inprog:
            position = int(in_progress["position_ms"])
            duration = int(in_progress["duration_ms"])
            badge_text, badge_kind = "Jump back in", "warn"
            primary_text = "Resume watching"
            primary = lambda episode=in_progress: self.play_episode(episode)
            secondary_text = "Mark as watched"
            secondary = lambda episode=in_progress: self.set_episode_watched(episode, True)
            progress_value, progress_max = position, duration
            progress_left = (
                f"{format_span(position)} watched · "
                f"{format_span(max(0, duration - position))} left")
            progress_caption = f"{percent_of(position, duration)}% of episode"
            description = (
                f"Stopped at {core.format_time(position)} of "
                f"{core.format_time(duration)} in {episode_label(in_progress)}.")
        elif next_episode is not None and not next_episode["watched"]:
            badge_text, badge_kind = "Up next", "warn"
            primary_text = f"Play {episode_label(next_episode)}"
            primary = lambda episode=next_episode: self.play_episode(episode)
            secondary_text = "Mark as watched"
            secondary = lambda episode=next_episode: self.set_episode_watched(episode, True)
            progress_value, progress_max = watched, total
            progress_left = f"{watched} of {total} watched" + (
                f" · {total - watched} left" if total > watched else " · complete")
            progress_caption = f"{percent_of(watched, total)}% of series"
            description = f"Up next: {episode_label(next_episode)}."
        elif next_episode is not None:
            badge_text, badge_kind = "All caught up", "ok"
            primary_text = f"Replay {episode_label(next_episode)}"
            primary = lambda episode=next_episode: self.play_episode(episode)
            secondary_text = "Open series"
            secondary = lambda name=series: self.show_series(name)
            secondary_icon = "chevron_right"
            progress_value, progress_max = watched, total
            progress_left = f"{watched} of {total} watched · complete"
            progress_caption = f"{percent_of(watched, total)}% of series"
            description = f"Every indexed episode of {series} has been watched."
        else:
            badge_text, badge_kind = "No episodes yet", "neutral"
            progress_value, progress_max = 0, 1
            progress_left = "No episodes indexed"
            progress_caption = "0% of series"
            description = ""

        self.artwork.request_backdrop(series)
        subtitle = (
            f"{count_word(featured['seasons'], 'season')} · "
            f"{watched} of {count_word(total, 'episode')} watched")
        self.hero.set_content(
            series, subtitle, progress_value, max(int(progress_max), 1),
            self.artwork.backdrop_key(series),
            primary_text=primary_text, primary=primary,
            secondary_text=secondary_text, secondary=secondary,
            seed=series, progress_caption=progress_caption,
            badge_text=badge_text, badge_kind=badge_kind,
            description=description, progress_left=progress_left,
            primary_icon=primary_icon, secondary_icon=secondary_icon)


    def _refresh_dashboard_seasons(self, featured):
        clear_layout(self.dash_seasons_layout)
        if not featured:
            self.dash_seasons_host.setVisible(False)
            return
        groups = featured["groups"]
        if len(groups) < 2:
            self.dash_seasons_host.setVisible(False)
            return
        self.dash_seasons_host.setVisible(True)
        series_name = featured["series"]
        self.dash_seasons_layout.addSpacing(6)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(12)
        title = self.section_heading(f"Seasons of {series_name}")
        title.setFont(ui_font(DISPLAY_FAMILY, 19, 700, -0.1))
        head.addWidget(title, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addStretch(1)
        summary = QLabel(
            f"{count_word(len(groups), 'season')} · "
            f"{int(featured['watched'])} of {int(featured['total'])} watched")
        summary.setFont(ui_font(MONO_FAMILY, 12, 500))
        summary.setStyleSheet(f"color: {MUTED};")
        head.addWidget(summary, 0, Qt.AlignmentFlag.AlignVCenter)
        self.dash_seasons_layout.addLayout(head)
        self.dash_seasons_layout.addSpacing(14)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(14)
        for column in range(4):
            grid.setColumnStretch(column, 1)
        for index, group in enumerate(groups):
            total = int(group["total"])
            watched = int(group["watched"])
            _status, _active, note = season_group_state(group)
            card = MiniSeasonCard(
                SeasonModel.season_label(group["season"]), watched, total, note,
                (watched / total) if total else 0.0)
            season = group["season"]
            card.clicked.connect(
                lambda name=series_name, value=season: self.show_season(name, value))
            grid.addWidget(card, index // 4, index % 4)
        self.dash_seasons_layout.addLayout(grid)
        self.dash_seasons_layout.addSpacing(26)

    # ---------- libraries ----------

    def _sync_library_list_height(self, *_):
        total = len(self.library_model.rows)
        shown = self.library_proxy.rowCount()
        self.library_view.setFixedHeight(max(0, shown * LibrarySeriesDelegate.ROW_H))
        self.library_view.setVisible(shown > 0)
        self.library_empty.setVisible(shown == 0)
        if shown == 0:
            if total == 0:
                text = ("No series indexed yet. Open the settings menu and choose "
                        "your media folder to get started.")
            else:
                text = "No series match your search. Try a different title."
            self.library_empty.setText(text)
        if total and shown != total:
            self.library_count.setText(f"{shown} of {total} series")
        else:
            self.library_count.setText(f"{total} series")

    def on_library_search(self, text):
        self.library_proxy.set_query(text or "")
        self._sync_library_list_height()
        if self.library_proxy.rowCount() == 0:
            self.library_selected = None
            self._update_library_detail(None)
            return
        if self.library_view.currentIndex().isValid():
            # Keep the open series on the right even if it was filtered out.
            row = self.library_view.currentIndex().data(Qt.ItemDataRole.UserRole)
            if row is not None and row["series"] == self.library_selected:
                return
        if not self._select_library_series(self.library_selected):
            row = self.library_proxy.index(0, 0).data(Qt.ItemDataRole.UserRole)
            self.library_selected = row["series"] if row else None
            self._update_library_detail(row)

    def _select_library_series(self, series):
        """Select a series in the (possibly filtered) list; return True on success."""
        current = self.library_view.currentIndex()
        if series is not None and current.isValid():
            current_row = current.data(Qt.ItemDataRole.UserRole)
            if (current_row is not None and current_row.get("series") == series
                    and self.library_view.selectionModel().isSelected(current)):
                return True
        self.library_view.clearSelection()
        target = QModelIndex()
        if series is not None:
            for index, row in enumerate(self.library_model.rows):
                if row["series"] == series:
                    target = self.library_proxy.mapFromSource(
                        self.library_model.index(index, 0))
                    break
        if (not target.isValid()) and self.library_proxy.rowCount() > 0:
            target = self.library_proxy.index(0, 0)
        if not target.isValid():
            return False
        self.library_view.setCurrentIndex(target)
        self.library_view.selectionModel().select(
            target, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        return True

    def _on_library_selection(self, selected, deselected):
        if getattr(self, "_library_syncing", False):
            return
        index = self.library_view.currentIndex()
        row = None
        if index.isValid():
            row = index.data(Qt.ItemDataRole.UserRole)
        self.library_selected = row["series"] if row else None
        self._update_library_detail(row)

    def refresh_library(self, prefer=None):
        scroll_value = self.library_scroll.verticalScrollBar().value()
        self._library_syncing = True
        try:
            rows = self.collect_series()
            wanted = prefer or self.library_selected
            row_sig = (
                CURRENT_ACCENT,
                tuple((row["series"], row["total"], row["watched"],
                       row["status"], row["percent"], row["list_desc"])
                      for row in rows),
            )
            if row_sig != self._library_rows_sig:
                self._library_rows_sig = row_sig
                self.library_model.set_rows(rows)
                self._sync_library_list_height()
            names = [row["series"] for row in rows]
            if wanted not in names:
                wanted = names[0] if names else None
            self._select_library_series(wanted)
            index = self.library_view.currentIndex()
            selected = None
            if index.isValid():
                data = index.data(Qt.ItemDataRole.UserRole)
                if data is not None:
                    name = data["series"]
                    selected = next((row for row in rows if row["series"] == name), None)
            if selected is None and wanted is not None:
                selected = next((row for row in rows if row["series"] == wanted), None)
            self.library_selected = selected["series"] if selected else None
            self._update_library_detail(selected)
        finally:
            self._library_syncing = False
        self.library_scroll.verticalScrollBar().setValue(scroll_value)
        QTimer.singleShot(
            0, lambda value=scroll_value:
            self.library_scroll.verticalScrollBar().setValue(value))

    @staticmethod
    def _library_detail_signature(row, total_rows):
        if row is None:
            return ("empty", total_rows)
        groups_sig = []
        for group in row.get("groups", []):
            status, active, _note = season_group_state(group)
            groups_sig.append((
                group["season"], group["total"], group["watched"],
                active["path"] if active is not None else None, status))
        return (
            CURRENT_ACCENT, row["series"], row["total"], row["watched"],
            row.get("list_desc") or "", tuple(groups_sig),
        )

    def _update_library_detail(self, row):
        signature = self._library_detail_signature(row, len(self.library_model.rows))
        if signature == self._detail_sig:
            return
        self._detail_sig = signature
        clear_layout(self.library_detail_layout)
        panel = QFrame()
        panel.setObjectName("detailPanel")
        col = QVBoxLayout(panel)
        col.setContentsMargins(26, 24, 26, 26)
        col.setSpacing(0)

        if row is None:
            total = len(self.library_model.rows)
            if total == 0:
                title_text = "Your library is empty"
                desc_text = ("No episodes indexed yet. Open the settings menu, choose "
                             "your media folder and EpisodeTracker will build the shelves.")
            else:
                title_text = "No series found"
                desc_text = ("Nothing matches this search. Clear the search box or "
                             "try a different title.")
            title = QLabel(title_text)
            title.setObjectName("detailTitle")
            title.setFont(ui_font(DISPLAY_FAMILY, 30, 700, -0.3))
            title.setWordWrap(True)
            col.addWidget(title)
            col.addSpacing(8)
            desc = QLabel(desc_text)
            desc.setObjectName("detailDesc")
            desc.setFont(ui_font(BODY_FAMILY, 13, 400))
            desc.setWordWrap(True)
            col.addWidget(desc)
            col.addStretch(1)
            panel.setMinimumHeight(200)
            self.library_detail_layout.addWidget(panel)
            return

        series = row["series"]
        groups = row["groups"]
        self.artwork.request_backdrop(series)
        backdrop_key = self.artwork.backdrop_key(series)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(16)
        heading_col = QVBoxLayout()
        heading_col.setContentsMargins(0, 0, 0, 0)
        heading_col.setSpacing(0)
        title = QLabel(series)
        title.setObjectName("detailTitle")
        title.setFont(ui_font(DISPLAY_FAMILY, 34, 700, -0.35))
        title.setWordWrap(True)
        heading_col.addWidget(title)
        heading_col.addSpacing(6)
        desc = QLabel(row.get("list_desc") or "")
        desc.setObjectName("detailDesc")
        desc.setFont(ui_font(BODY_FAMILY, 13, 400))
        desc.setWordWrap(True)
        heading_col.addWidget(desc)
        header.addLayout(heading_col, 1)
        count = QLabel(count_word(int(row["total"]), "episode"))
        count.setObjectName("detailCount")
        count.setFont(ui_font(MONO_FAMILY, 12, 500))
        count.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        header.addWidget(count, 0, Qt.AlignmentFlag.AlignTop)
        col.addLayout(header)
        col.addSpacing(16)
        col.addWidget(make_separator())
        col.addSpacing(18)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(16)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        for index, group in enumerate(groups):
            season = group["season"]
            status, active, _note = season_group_state(group)
            if active is not None:
                key = self.artwork.frame_key(active["path"])
                self.artwork.request_frame(active["path"])
            else:
                key = backdrop_key
            still = SeasonStill(
                self.artwork, key, f"{series} · {SeasonModel.season_label(season)}",
                status, height=150, radius=12)
            card = SeasonCard(series, group, still, active_episode=active)
            card.clicked.connect(
                lambda name=series, value=season: self.show_season(name, value))
            if active is not None:
                card.resume_requested.connect(self.play_episode)
            grid.addWidget(card, index // 2, index % 2)
        col.addLayout(grid)
        col.addStretch(1)
        self.library_detail_layout.addWidget(panel)


    # ---------- profile ----------

    @staticmethod
    def _watched_day(value):
        if not value:
            return ""
        try:
            return datetime.fromisoformat(str(value)).strftime("%d %b %Y")
        except ValueError:
            return str(value)[:10]

    def _make_stat_card(self, title, value, sub, color):
        card = QFrame()
        card.setObjectName("statCard")
        card.setFixedHeight(148)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(0)
        title_label = QLabel(title)
        title_label.setFont(ui_font(BODY_FAMILY, 12, 600))
        title_label.setStyleSheet(f"color: {ON_SURFACE_VARIANT};")
        layout.addWidget(title_label)
        layout.addSpacing(8)
        value_label = QLabel(value)
        value_label.setFont(ui_font(DISPLAY_FAMILY, 38, 700, -0.4))
        value_label.setStyleSheet(f"color: {color};")
        layout.addWidget(value_label)
        layout.addSpacing(4)
        sub_label = QLabel(sub)
        sub_label.setFont(ui_font(BODY_FAMILY, 12, 400))
        sub_label.setStyleSheet(f"color: {MUTED};")
        layout.addWidget(sub_label)
        layout.addStretch(1)
        return card

    def refresh_profile(self):
        rows = self.collect_series()
        today = date.today()
        username = os.environ.get("USERNAME") or os.environ.get("USER") or ""
        display = windows_display_name()
        username = username or display
        signature = (
            CURRENT_ACCENT,
            today.isoformat(),
            username,
            display,
            tuple(
                (row["series"], row["total"], row["watched"], row["percent"],
                 row.get("last_watched"),
                 row["next_episode"]["path"] if row.get("next_episode") else None,
                 tuple((episode["path"], episode["watched"],
                        episode["position_ms"], episode["duration_ms"],
                        episode.get("last_watched"))
                       for episode in row["episodes"]))
                for row in rows
            ),
        )
        if signature == self._profile_sig:
            return
        self._profile_sig = signature
        scroll_value = self.profile_scroll.verticalScrollBar().value()
        clear_layout(self.profile_body)

        episodes = [episode for row in rows for episode in row["episodes"]]
        total_episodes = len(episodes)
        watched_episodes = [episode for episode in episodes if episode["watched"]]
        watched_count = len(watched_episodes)
        in_progress = [
            episode for episode in episodes
            if (not episode["watched"]) and episode["position_ms"]
        ]
        in_progress_count = len(in_progress)
        not_started = max(0, total_episodes - watched_count - in_progress_count)
        total_ms = sum(int(episode["duration_ms"] or 0) for episode in watched_episodes)

        month_prefix = f"{today.year:04d}-{today.month:02d}"
        finished_month = sum(
            1 for episode in watched_episodes
            if str(episode.get("last_watched") or "")[:7] == month_prefix)
        active_dates = [
            parse_watched_date(episode.get("last_watched"))
            for episode in episodes if episode.get("last_watched")
        ]
        active_dates = [day for day in active_dates if day is not None]
        streak = compute_streak(active_dates, today)
        first_year = min((day.year for day in active_dates), default=today.year)
        month_counts = {}
        for episode in watched_episodes:
            key = str(episode.get("last_watched") or "")[:7]
            if len(key) == 7:
                month_counts[key] = month_counts.get(key, 0) + 1
        month_values = [
            (year, month, month_counts.get(f"{year:04d}-{month:02d}", 0))
            for year, month in recent_months(today, 6)
        ]

        resume_target = None
        for episode in in_progress:
            if resume_target is None or (
                    (episode.get("last_watched") or "")
                    > (resume_target.get("last_watched") or "")):
                resume_target = episode
        if resume_target is None:
            for row in rows:
                candidate = row.get("next_episode")
                if candidate is not None and not candidate["watched"]:
                    resume_target = candidate
                    break

        # ---- profile banner ----
        banner = QFrame()
        banner.setObjectName("profileBanner")
        banner_row = QHBoxLayout(banner)
        banner_row.setContentsMargins(30, 24, 30, 24)
        banner_row.setSpacing(20)
        banner_row.addWidget(
            BrandBadge("person", 80), 0, Qt.AlignmentFlag.AlignVCenter)

        info = QVBoxLayout()
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(0)
        name_row = QHBoxLayout()
        name_row.setContentsMargins(0, 0, 0, 0)
        name_row.setSpacing(12)
        name_label = QLabel(display)
        name_label.setFont(ui_font(DISPLAY_FAMILY, 34, 700, -0.35))
        name_label.setStyleSheet(f"color: {ON_SURFACE};")
        name_row.addWidget(name_label, 0, Qt.AlignmentFlag.AlignVCenter)
        if streak > 0:
            streak_badge = PillBadge(f"{streak}-day streak", "warn")
            name_row.addWidget(streak_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        name_row.addStretch(1)
        info.addLayout(name_row)
        info.addSpacing(4)
        account = QLabel(
            f"@{username} · Member since {first_year} · {len(rows)} series · "
            f"{watched_count} of {count_word(total_episodes, 'episode')} watched")
        account.setFont(ui_font(BODY_FAMILY, 13, 400))
        account.setStyleSheet(f"color: {MUTED};")
        account.setWordWrap(True)
        info.addWidget(account)
        info.addSpacing(12)

        chip_rows = sorted(
            rows, key=lambda r: (-r["watched"], -r["total"], r["series"].casefold())
        )[:3]
        chips = QHBoxLayout()
        chips.setContentsMargins(0, 0, 0, 0)
        chips.setSpacing(8)
        if chip_rows:
            for row in chip_rows:
                chips.addWidget(PillBadge(
                    f"{row['series']} · {row['percent']}%", "soft"))
        else:
            chips.addWidget(PillBadge("No watch history yet", "soft"))
        chips.addStretch(1)
        info.addLayout(chips)
        banner_row.addLayout(info, 1)

        if resume_target is not None:
            target = resume_target
            if target.get("position_ms") and not target["watched"]:
                label = f"Resume {episode_label(target)}"
            else:
                label = f"Play {episode_label(target)}"
            button = MotionButton(label)
            button.setObjectName("primaryPill")
            button.setFont(ui_font(BODY_FAMILY, 14, 700))
            button.setFixedHeight(40)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setIcon(glyph_icon("play_arrow", ON_PRIMARY, 18, fill=True))
            button.setIconSize(QSize(18, 18))
            button.clicked.connect(
                lambda _=False, episode=target: self.play_episode(episode))
            self.profile_resume_button = button
            banner_row.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)
        else:
            self.profile_resume_button = None
        self.profile_body.addWidget(banner)
        self.profile_body.addSpacing(24)

        # ---- statistics ----
        self.profile_body.addWidget(self.section_heading("Viewing statistics"))
        self.profile_body.addSpacing(14)
        stats_row = QHBoxLayout()
        stats_row.setContentsMargins(0, 0, 0, 0)
        stats_row.setSpacing(18)
        stats_row.addWidget(self._make_stat_card(
            "Episodes watched", str(watched_count),
            f"{finished_month} finished this month", TERTIARY_TEXT), 1)
        stats_row.addWidget(self._make_stat_card(
            "Total watch time", compact_duration(total_ms),
            f"Across {count_word(watched_count, 'watched episode')}",
            ON_SURFACE), 1)
        stats_row.addWidget(self._make_stat_card(
            "Episodes to go", str(max(0, total_episodes - watched_count)),
            f"Across {len(rows)} series", SECONDARY), 1)
        stats_row.addWidget(self._make_stat_card(
            "Library completion", f"{percent_of(watched_count, total_episodes)}%",
            f"{watched_count} of {count_word(total_episodes, 'episode')}", LINK), 1)
        self.profile_body.addLayout(stats_row)
        self.profile_body.addSpacing(18)

        # ---- split: series progress + rhythm | shelf status ----
        split = QHBoxLayout()
        split.setContentsMargins(0, 0, 0, 0)
        split.setSpacing(18)

        left_panel = QFrame()
        left_panel.setObjectName("panelCard")
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(24, 22, 24, 22)
        left_layout.setSpacing(0)
        left_head = QHBoxLayout()
        left_head.setContentsMargins(0, 0, 0, 0)
        left_head.setSpacing(10)
        left_title = QLabel("Series progress & watch rhythm")
        left_title.setObjectName("panelTitle")
        left_title.setFont(ui_font(DISPLAY_FAMILY, 20, 700, -0.15))
        left_head.addWidget(left_title, 0, Qt.AlignmentFlag.AlignVCenter)
        left_head.addStretch(1)
        left_hint = QLabel("All time")
        left_hint.setFont(ui_font(MONO_FAMILY, 11, 500))
        left_hint.setStyleSheet(f"color: {MUTED};")
        left_head.addWidget(left_hint, 0, Qt.AlignmentFlag.AlignVCenter)
        left_layout.addLayout(left_head)
        left_layout.addSpacing(18)

        progress_rows = sorted(
            rows, key=lambda r: (-r["watched"], -r["total"], r["series"].casefold())
        )[:6]
        if not progress_rows:
            left_layout.addWidget(make_empty_note(
                "No episodes indexed yet. Once you start watching, series progress "
                "and your monthly rhythm appear here."))
        bar_colors = profile_bar_colors()
        for index, row in enumerate(progress_rows):
            color = bar_colors[index % len(bar_colors)]
            line = QHBoxLayout()
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(10)
            name = ElidedLabel(row["series"])
            name.setFont(ui_font(BODY_FAMILY, 14, 700))
            name.setStyleSheet(f"color: {ON_SURFACE};")
            stat = QLabel(f"{row['percent']}% · {int(row['watched'])} of {int(row['total'])}")
            stat.setFont(ui_font(MONO_FAMILY, 12, 500))
            stat.setStyleSheet(f"color: {color};")
            line.addWidget(name, 1, Qt.AlignmentFlag.AlignVCenter)
            line.addWidget(stat, 0, Qt.AlignmentFlag.AlignVCenter)
            left_layout.addLayout(line)
            left_layout.addSpacing(8)
            bar = ProgressLine(row["fraction"], color)
            bar.setFixedHeight(7)
            left_layout.addWidget(bar)
            left_layout.addSpacing(16)

        left_layout.addSpacing(2)
        left_layout.addWidget(make_separator())
        left_layout.addSpacing(16)
        rhythm = QLabel("Monthly watch rhythm")
        rhythm.setFont(ui_font(BODY_FAMILY, 13, 700))
        rhythm.setStyleSheet(f"color: {ON_SURFACE_VARIANT};")
        left_layout.addWidget(rhythm)
        left_layout.addSpacing(10)
        chart = MonthlyRhythmChart()
        chart.set_months(month_values)
        left_layout.addWidget(chart)
        left_layout.addStretch(1)

        right_panel = QFrame()
        right_panel.setObjectName("panelCard")
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(24, 22, 24, 22)
        right_layout.setSpacing(0)
        right_head = QHBoxLayout()
        right_head.setContentsMargins(0, 0, 0, 0)
        right_head.setSpacing(10)
        right_title = QLabel("Shelf status")
        right_title.setObjectName("panelTitle")
        right_title.setFont(ui_font(DISPLAY_FAMILY, 20, 700, -0.15))
        right_head.addWidget(right_title, 0, Qt.AlignmentFlag.AlignVCenter)
        right_head.addStretch(1)
        shelves_link = MotionButton("Open shelves →")
        shelves_link.setObjectName("linkButton")
        shelves_link.setFont(ui_font(BODY_FAMILY, 13, 700))
        shelves_link.setCursor(Qt.CursorShape.PointingHandCursor)
        shelves_link.clicked.connect(self.show_library)
        right_head.addWidget(shelves_link, 0, Qt.AlignmentFlag.AlignVCenter)
        right_layout.addLayout(right_head)
        right_layout.addSpacing(18)

        status_bar = StackedStatusBar()
        status_bar.set_parts(watched_count, in_progress_count, not_started)
        right_layout.addWidget(status_bar)
        right_layout.addSpacing(10)
        legend = QHBoxLayout()
        legend.setContentsMargins(0, 0, 0, 0)
        legend.setSpacing(14)
        for text, color in (
                (f"{watched_count} watched", TERTIARY_TEXT),
                (f"{in_progress_count} in progress", SECONDARY),
                (f"{not_started} not started", MUTED)):
            item = QLabel(text)
            item.setFont(ui_font(MONO_FAMILY, 11, 500))
            item.setStyleSheet(f"color: {color};")
            legend.addWidget(item)
        legend.addStretch(1)
        right_layout.addLayout(legend)
        right_layout.addSpacing(18)
        right_layout.addWidget(make_separator())
        right_layout.addSpacing(16)
        furthest = QLabel("Furthest along")
        furthest.setFont(ui_font(BODY_FAMILY, 13, 700))
        furthest.setStyleSheet(f"color: {ON_SURFACE_VARIANT};")
        right_layout.addWidget(furthest)
        right_layout.addSpacing(10)
        featured_rows = sorted(
            rows, key=lambda r: (-r["percent"], -r["watched"], r["series"].casefold())
        )[:3]
        if not featured_rows:
            right_layout.addWidget(make_empty_note(
                "Your shelves are empty. Choose a media folder from settings to "
                "get started."))
        for row in featured_rows:
            series_row = SeriesProgressRow(self.artwork, row)
            series_row.clicked.connect(
                lambda name=row["series"]: self.show_series(name))
            right_layout.addWidget(series_row)
            right_layout.addSpacing(10)
        right_layout.addStretch(1)

        split.addWidget(left_panel, 7)
        split.addWidget(right_panel, 5)
        self.profile_body.addLayout(split)
        self.profile_body.addStretch(1)
        QTimer.singleShot(
            0, lambda value=scroll_value:
            self.profile_scroll.verticalScrollBar().setValue(value))


    # ---------- navigation ----------

    def show_dashboard(self, *_):
        self.current_view = "dashboard"
        self.current_series = None
        self.current_season = None
        self.dashboard_button.setChecked(True)
        self.stack.setCurrentWidget(self.dashboard_page)
        self.refresh_dashboard()

    def show_library(self, *_):
        self.current_view = "library"
        self.current_series = None
        self.current_season = None
        self.library_button.setChecked(True)
        self.stack.setCurrentWidget(self.library_page)
        self.refresh_library()

    def show_series(self, series):
        self.current_view = "library"
        self.current_series = series
        self.current_season = None
        self.library_button.setChecked(True)
        if self.search_edit.text():
            self.search_edit.blockSignals(True)
            self.search_edit.clear()
            self.search_edit.blockSignals(False)
            self.library_proxy.set_query("")
            self._sync_library_list_height()
        self.stack.setCurrentWidget(self.library_page)
        self.refresh_library(prefer=series)

    def show_profile(self, *_):
        self.current_view = "profile"
        self.current_series = None
        self.current_season = None
        self.profile_button.setChecked(True)
        self.stack.setCurrentWidget(self.profile_page)
        self.refresh_profile()

    def show_season(self, series, season):
        self.current_view = "season"
        self.current_series = series
        self.current_season = season
        self._season_path = None
        self.library_button.setChecked(True)
        self.stack.setCurrentWidget(self.season_page)
        self.season_scroll.verticalScrollBar().setValue(0)
        self._season_syncing = True
        try:
            self.episode_view.clearSelection()
            self.episode_view.setCurrentIndex(QModelIndex())
        finally:
            self._season_syncing = False
        self.refresh_season()

    def go_back(self):
        if self.current_view == "season" and self.current_series:
            self.show_series(self.current_series)

    def refresh_visible(self, force=False):
        if not force and not self.isVisible():
            self._pending_refresh = True
            return
        self._pending_refresh = False
        if self.current_view == "dashboard":
            self.refresh_dashboard()
        elif self.current_view == "library":
            self.refresh_library()
        elif self.current_view == "movies":
            self.refresh_movies()
        elif self.current_view == "profile":
            self.refresh_profile()
        elif self.current_view == "season" and self.current_series is not None:
            self.refresh_season()

    # ---------- season page ----------

    def refresh_season(self):
        if self.current_series is None:
            return
        rows = [dict(row) for row in self.db.episode_rows_for_season(
            self.current_series, self.current_season)]
        current = self.selected_episode()
        selected_path = current["path"] if current else self._season_path
        scroll_value = self.season_scroll.verticalScrollBar().value()
        series = self.current_series
        self._season_episodes = rows
        self.episode_model.set_rows(rows)
        self.episode_view.setFixedHeight(max(1, len(rows)) * EpisodeDelegate.ROW_H)
        self.episode_view.setVisible(bool(rows))
        self.episode_empty.setVisible(not rows)
        self.episode_view.viewport().update()

        watched = sum(1 for row in rows if row["watched"])
        label = SeasonModel.season_label(self.current_season)
        self.season_summary.setText(
            f"{label} · {count_word(len(rows), 'episode')} · {watched} watched")
        self.back_button.setText(f"Back to {series}")
        self.back_button.setToolTip(f"Back to {series} in Libraries")

        target_row = None
        for index, row in enumerate(rows):
            if row["path"] == selected_path:
                target_row = index
                break
        if target_row is None and rows:
            index = self.episode_view.currentIndex()
            if index.isValid() and index.row() < len(rows):
                target_row = index.row()
            else:
                # Freshly opened season: land on the episode you would resume.
                best = None
                for position, row in enumerate(rows):
                    if row["watched"] or not row["position_ms"]:
                        continue
                    if best is None or ((row.get("last_watched") or "")
                                        > (rows[best].get("last_watched") or "")):
                        best = position
                if best is None:
                    for position, row in enumerate(rows):
                        if not row["watched"]:
                            best = position
                            break
                target_row = best if best is not None else 0
        self._season_syncing = True
        try:
            self.episode_view.clearSelection()
            if target_row is not None:
                index = self.episode_model.index(target_row, 0)
                self.episode_view.setCurrentIndex(index)
                self.episode_view.selectionModel().select(
                    index, QItemSelectionModel.SelectionFlag.ClearAndSelect)
                self._season_path = rows[target_row]["path"]
            else:
                self.episode_view.setCurrentIndex(QModelIndex())
                self._season_path = None
        finally:
            self._season_syncing = False
        self.update_season_actions()
        self._update_season_hero(self.selected_episode())
        self.episode_view.viewport().update()
        QTimer.singleShot(
            0, lambda value=scroll_value:
            self.season_scroll.verticalScrollBar().setValue(value))

    def _update_season_hero(self, row):
        series = self.current_series or ""
        if row is None:
            self.artwork.request_backdrop(series)
            self.season_hero.set_content(
                series, SeasonModel.season_label(self.current_season),
                0, 1, self.artwork.backdrop_key(series), seed=series,
                progress_caption="", badge_text="", badge_kind="neutral",
                description="", progress_left="", show_badge=False)
            return

        watched = bool(row["watched"])
        position = int(row["position_ms"] or 0)
        duration = int(row["duration_ms"] or 0)
        frame_key = self.artwork.frame_key(row["path"])
        self.artwork.request_frame(row["path"])
        self.artwork.request_backdrop(series)
        hero_key = (
            frame_key if self.artwork._available(frame_key)
            else self.artwork.backdrop_key(series))

        meta_parts = [episode_label(row)]
        caption = episode_caption(row)
        if caption and caption != meta_parts[0]:
            meta_parts.append(caption)
        if duration:
            meta_parts.append(format_span(duration))
        subtitle = " · ".join(part for part in meta_parts if part)
        status = "watched" if watched else ("watching" if position else "unwatched")

        if watched:
            day = self._watched_day(row.get("last_watched"))
            badge_text, badge_kind = "Watched", "ok"
            primary_text, primary_icon = "Play from start", "play_arrow"
            secondary_text, secondary_icon = "Mark unwatched", "replay"
            description = (
                f"Watched on {day}." if day
                else "Marked as watched.") + " Ready for a rewatch."
            progress_value, progress_max = 1, 1
            progress_caption = "100% of episode"
            progress_left = (
                f"Watched · {format_span(duration)}" if duration else "Watched")
        elif position and duration:
            badge_text, badge_kind = "Watching", "warn"
            primary_text, primary_icon = (
                f"Resume at {core.format_time(position)}", "play_arrow")
            secondary_text, secondary_icon = "Mark watched", "check_circle"
            description = (
                f"Stopped at {core.format_time(position)} of "
                f"{core.format_time(duration)} · "
                f"{percent_of(position, duration)}% watched.")
            progress_value, progress_max = position, duration
            progress_caption = f"{percent_of(position, duration)}% of episode"
            progress_left = (
                f"{format_span(position)} watched · "
                f"{format_span(max(0, duration - position))} left")
        elif position:
            badge_text, badge_kind = "Watching", "warn"
            primary_text, primary_icon = (
                f"Resume at {core.format_time(position)}", "play_arrow")
            secondary_text, secondary_icon = "Mark watched", "check_circle"
            description = f"Stopped at {core.format_time(position)}."
            progress_value, progress_max = 0, 1
            progress_caption = ""
            progress_left = f"{format_span(position)} watched"
        else:
            badge_text, badge_kind = "Not watched", "neutral"
            primary_text, primary_icon = "Play", "play_arrow"
            secondary_text, secondary_icon = "Mark watched", "check_circle"
            description = (
                f"Ready to play · {format_span(duration)} episode."
                if duration else "Ready to play.")
            progress_value, progress_max = 0, max(duration, 1)
            progress_caption = "0% of episode"
            progress_left = (
                f"Not started · {format_span(duration)}" if duration else "Not started")

        self.season_hero.set_content(
            series, subtitle, progress_value, progress_max, hero_key,
            primary_text=primary_text,
            primary=lambda episode=row: self.play_episode(episode),
            secondary_text=secondary_text,
            secondary=lambda episode=row, value=not watched:
            self.set_episode_watched(episode, value),
            seed=series, progress_caption=progress_caption,
            badge_text=badge_text, badge_kind=badge_kind,
            description=description, progress_left=progress_left,
            primary_icon=primary_icon, secondary_icon=secondary_icon)

    def on_artwork_ready(self, key):
        if self.exiting:
            return
        # Artwork arrives from a worker thread in bursts. Coalesce the repaint
        # requests into one pass per event-loop turn instead of scanning every
        # widget for every single file that finished downloading.
        if self._artwork_flush_scheduled:
            return
        self._artwork_flush_scheduled = True
        QTimer.singleShot(0, self._flush_artwork_repaints)

    def _flush_artwork_repaints(self):
        self._artwork_flush_scheduled = False
        if self.exiting:
            return
        # Repaint only the widgets that can show artwork; delegates read
        # straight from the cache.
        for label in self.findChildren(ArtworkLabel):
            label.update()
        for view in self.findChildren(QListView):
            view.viewport().update()
        for banner in self.findChildren(HeroBanner):
            banner.update()
        for still in self.findChildren(SeasonStill):
            still.update()

    def _invalidate_data_caches(self):
        self._series_sig = None
        self._series_cache = None
        self._library_rows_sig = None
        self._detail_sig = None
        self._profile_sig = None
        self._dashboard_sig = None
        self._movies_sig = None
        self._movie_keys_cache = None
        self._movies_layout_sig = None

    def on_progress(self):
        if self.exiting:
            return
        if self.isVisible():
            self.refresh_visible(force=True)
        else:
            self._pending_refresh = True

    def on_scan_done(self, count):
        self._invalidate_data_caches()
        self.set_status(f"Indexed {count} video files · PotPlayer monitoring is active")
        self.refresh_visible()
        if not self.isVisible():
            self._pending_refresh = True
        else:
            self._schedule_page_prewarm(extra_delay=100)

    def showEvent(self, event):
        super().showEvent(event)
        self.apply_dark_title_bar()
        if self._pending_refresh:
            QTimer.singleShot(0, lambda: self.refresh_visible(force=True))

    # ---------- row actions ----------

    def selected_episode(self):
        index = self.episode_view.currentIndex()
        if not index.isValid() or index.row() >= len(self.episode_model.rows):
            return None
        return self.episode_model.row_at(index.row())

    def _on_episode_selected(self, selected, deselected):
        if getattr(self, "_season_syncing", False):
            return
        row = None
        if selected is not None and len(selected.indexes()):
            index = selected.indexes()[0]
            if index.isValid() and index.row() < len(self.episode_model.rows):
                row = self.episode_model.row_at(index.row())
        if row is None:
            row = self.selected_episode()
        self.update_season_actions()
        self._update_season_hero(row)

    def update_season_actions(self):
        row = self.selected_episode()
        has_row = row is not None
        self.play_button.setEnabled(has_row)
        self.watched_button.setEnabled(has_row)
        if not has_row:
            self.play_button.setText("Play / Resume")
            self.watched_button.setText("Mark watched")
            return
        if row["watched"]:
            self.play_button.setText("Play from start")
            self.watched_button.setText("Mark unwatched")
        else:
            if row["position_ms"]:
                self.play_button.setText(
                    f"Resume at {core.format_time(row['position_ms'])}")
            else:
                self.play_button.setText("Play")
            self.watched_button.setText("Mark watched")

    def set_episode_watched(self, episode, watched):
        with self.db.lock, self.db.connection:
            if watched:
                self.db.connection.execute(
                    "UPDATE episodes SET watched=1 WHERE path=?", (episode["path"],))
            else:
                self.db.connection.execute(
                    "UPDATE episodes SET watched=0, position_ms=0 WHERE path=?",
                    (episode["path"],))
        self.refresh_visible(force=True)

    def play_selected(self):
        row = self.selected_episode()
        if row is not None:
            self.play_episode(row)

    def toggle_selected_watched(self):
        row = self.selected_episode()
        if row is None:
            return
        self.set_episode_watched(row, not row["watched"])

    def _on_library_activated(self, index):
        if not index.isValid():
            return
        row = index.data(Qt.ItemDataRole.UserRole)
        if row:
            self.show_series(row["series"])

    def play_row(self, index):
        if not index.isValid() or index.row() >= len(self.episode_model.rows):
            return
        row = self.episode_model.row_at(index.row())
        self.play_episode(row)


    # ---------- movies ----------

    def _movie_series_keys(self):
        """Map normalized series titles to their cached TVmaze poster keys.

        A few watchlist entries (The Office, Neon Genesis Evangelion) are
        better served by the poster already cached for the matching series.
        The mapping only changes after a rescan, so cache it per refresh.
        """
        if self._movie_keys_cache is not None:
            return self._movie_keys_cache
        keys = {}
        for base in self.db.series_rows():
            name = base["series"]
            if not name:
                continue
            normalized = core.normalize_title(name)
            if normalized not in keys:
                self.artwork.request_poster(name)
                keys[normalized] = (name, self.artwork.poster_key(name))
        self._movie_keys_cache = keys
        return keys

    def _update_count_chip(self):
        episodes = self.db.episode_count()
        movies = self.db.movie_count()
        parts = []
        if episodes or not movies:
            parts.append(count_word(episodes, "episode"))
        if movies:
            parts.append(count_word(movies, "movie"))
        self.count_chip.setText(" · ".join(parts))
        self.count_chip.adjustSize()

    def show_movies(self, *_):
        self.current_view = "movies"
        self.current_series = None
        self.current_season = None
        self.movies_button.setChecked(True)
        self.stack.setCurrentWidget(self.movies_page)
        self.refresh_movies()

    def set_movies_filter(self, key):
        if key not in {name for name, _ in MOVIE_FILTER_LABELS}:
            key = "all"
        self.movies_filter = key
        self.refresh_movies(reset_scroll=True)

    def on_movies_search(self, text):
        self.refresh_movies(reset_scroll=True)

    def _filter_movies(self, rows, query):
        key = self.movies_filter
        if key == "to_watch":
            rows = [row for row in rows if not row["watched"]]
        elif key == "watched":
            rows = [row for row in rows if row["watched"]]
        tokens = core.normalize_title(query).split()
        if tokens:
            matched = []
            for row in rows:
                haystack = row.get("_haystack")
                if haystack is None:
                    haystack = core.normalize_title(
                        f"{row['title']} {row.get('query') or ''} "
                        f"{row.get('year') or ''}")
                if all(token in haystack for token in tokens):
                    matched.append(row)
            rows = matched
        return rows

    def refresh_movies(self, reset_scroll=False):
        rows = [dict(row) for row in self.db.movie_rows()]
        for row in rows:
            row["_haystack"] = core.normalize_title(
                f"{row['title']} {row.get('query') or ''} {row.get('year') or ''}")
        total = len(rows)
        watched = sum(1 for row in rows if row["watched"])
        labels = dict(MOVIE_FILTER_LABELS)
        if self.movies_filter not in labels:
            self.movies_filter = "all"
        counts = {"all": total, "to_watch": total - watched, "watched": watched}
        for key, button in self.movie_filter_buttons.items():
            button.setText(f"{labels[key]} ({counts[key]})")
        self.movie_filter_buttons[self.movies_filter].setChecked(True)
        self.movies_count.setText(
            f"{count_word(total, 'movie')} · {watched} watched")
        self._update_count_chip()

        keys = self._movie_series_keys()
        self.movies_delegate.series_keys = keys
        query = self.movies_search.text() or ""
        visible = self._filter_movies(rows, query)
        signature = (
            tuple(
                (row["id"], row["title"], row.get("query"), row.get("year"),
                 int(row["watched"] or 0))
                for row in rows),
            self.movies_filter,
            query,
            tuple(sorted((name, value[1]) for name, value in keys.items())),
        )
        if signature != self._movies_sig:
            self._movies_sig = signature
            current = self.movies_view.currentIndex()
            current_id = None
            old_row = -1
            if current.isValid() and current.row() < len(self.movies_model.rows):
                current_id = self.movies_model.rows[current.row()].get("id")
                old_row = current.row()
            self.movies_model.set_rows(visible)
            self._movies_layout_sig = None
            self._restore_movie_selection(visible, current_id, old_row)

        self._relayout_movies()
        has_rows = bool(visible)
        self.movies_view.setVisible(has_rows)
        self.movies_empty.setVisible(not has_rows)
        if not has_rows:
            if not total:
                text = ("Your movie watchlist is empty. Add titles to the list "
                        "and import them to see them here.")
            elif query.strip():
                text = (f"No movies match “{query.strip()}”. "
                        "Try a different title.")
            elif self.movies_filter == "watched":
                text = ("No watched movies yet. Click a poster to mark it as "
                        "watched.")
            elif self.movies_filter == "to_watch":
                text = ("Every movie on the watchlist is watched. "
                        "Try All or Watched.")
            else:
                text = "No movies to show yet."
            self.movies_empty.setText(text)
        if reset_scroll:
            self.movies_scroll.verticalScrollBar().setValue(0)
        self.movies_view.viewport().update()

    def _restore_movie_selection(self, visible, movie_id, old_row):
        if not visible:
            self.movies_view.setCurrentIndex(QModelIndex())
            return
        row = None
        if movie_id is not None:
            for position, item in enumerate(visible):
                if item.get("id") == movie_id:
                    row = position
                    break
        if row is None:
            row = max(0, min(old_row if old_row >= 0 else 0, len(visible) - 1))
        self.movies_view.setCurrentIndex(self.movies_model.index(row, 0))

    def _on_movies_resized(self):
        self._relayout_movies()

    def _relayout_movies(self):
        rows = len(self.movies_model.rows)
        width = self.movies_view.width()
        if width < 120:
            width = max(320, self.movies_scroll.viewport().width() - 48)
        signature = (width, rows)
        if signature == self._movies_layout_sig:
            return
        self._movies_layout_sig = signature
        delegate = MovieCardDelegate
        columns = max(
            2, int((width + delegate.GAP_X) // (delegate.TARGET_W + delegate.GAP_X)))
        # Qt wraps a card when column * grid_width >= view width, so keep one
        # pixel of slack; the last column's poster still ends at the margin.
        grid_width = max(120, (width - 1) // columns)
        cell_height = delegate.cell_height(grid_width)
        self.movies_delegate.cell_size = QSize(grid_width, cell_height)
        self.movies_view.setGridSize(QSize(grid_width, cell_height))
        row_count = (rows + columns - 1) // columns if rows else 0
        self.movies_view.setFixedHeight(
            row_count * cell_height + 2 if rows else 0)
        self.movies_view.doItemsLayout()
        self.movies_view.viewport().update()

    def _accept_movie_click(self, movie_id):
        last_id, last_at = self._movie_click_guard
        now = time.monotonic()
        if last_id == movie_id and now - last_at < 0.45:
            return False
        self._movie_click_guard = (movie_id, now)
        return True

    def toggle_movie_watched(self, movie):
        movie_id = int(movie.get("id"))
        self.db.set_movie_watched(movie_id, not bool(movie.get("watched")))
        self.refresh_movies()
        self.movies_delegate.pulse_movie(movie_id)

    def _on_movie_clicked(self, index):
        if not index.isValid() or index.row() >= len(self.movies_model.rows):
            return
        movie = self.movies_model.rows[index.row()]
        if not self._accept_movie_click(movie.get("id")):
            return
        self.toggle_movie_watched(movie)

    def _on_movie_toggle_requested(self, index):
        if index.isValid():
            self._on_movie_clicked(index)


    # ---------- playback ----------

    def play_episode(self, episode):
        media_path = Path(episode["path"])
        if not media_path.is_file():
            QMessageBox.critical(
                self, "Episode not found",
                f"This video file could not be found:\n{media_path}")
            return

        executable = None
        saved_player = self.db.setting("potplayer_path")
        if saved_player and Path(saved_player).is_file():
            executable = Path(saved_player)
        if executable is None:
            executable = core.find_potplayer_executable()
        if executable is None:
            selected, _ = QFileDialog.getOpenFileName(
                self, "Locate PotPlayer",
                "C:\\Program Files\\DAUM\\PotPlayer",
                "PotPlayer (PotPlayerMini64.exe PotPlayerMini.exe);;Executables (*.exe)")
            if not selected:
                return
            executable = Path(selected)
            if executable.name.casefold() not in {
                "potplayermini64.exe", "potplayermini.exe", "potplayermini32.exe"
            }:
                QMessageBox.critical(
                    self, "Invalid player",
                    "Please select PotPlayerMini64.exe or PotPlayerMini.exe.")
                return
            self.db.set_setting("potplayer_path", executable)

        position_ms = 0 if episode["watched"] else (episode["position_ms"] or 0)
        position_seconds = max(0, int(position_ms) // 1000)
        try:
            subprocess.Popen([
                str(executable),
                str(media_path),
                f"/seek={position_seconds}",
                "/current",
            ], close_fds=True)
            self.set_status(f"Opening in PotPlayer · {media_path.name}")
        except OSError as error:
            QMessageBox.critical(
                self, "Could not launch PotPlayer", str(error))

    # ---------- folder / scan ----------

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Choose media folder", self.root_folder)
        if not folder:
            return
        previous = self.root_folder
        self.root_folder = folder
        self.current_series = None
        self.current_season = None
        self.db.set_setting("media_root", folder)
        self._update_folder_label(folder)
        if os.path.normcase(folder) != os.path.normcase(previous):
            self.remove_episodes_outside(folder)
        self.show_library()
        self.start_scan()

    def remove_episodes_outside(self, root):
        root_prefix = os.path.normcase(os.path.abspath(root)).rstrip("\\/") + os.sep
        with self.db.lock, self.db.connection:
            rows = self.db.connection.execute("SELECT path FROM episodes").fetchall()
            stale = [
                row["path"] for row in rows
                if not os.path.normcase(os.path.abspath(row["path"])).startswith(root_prefix)
            ]
            if stale:
                self.db.connection.executemany(
                    "DELETE FROM episodes WHERE path=?", [(path,) for path in stale])

    def start_scan(self):
        if self._scanning:
            return
        root = Path(self.root_folder)
        if not root.exists():
            self.set_status(f"Media folder not found: {root}")
            if not self.background:
                QMessageBox.warning(
                    self, "Folder not found",
                    f"The selected folder does not exist:\n{root}")
            return
        self._scanning = True
        self.set_status("Indexing media…")
        threading.Thread(target=self.scan_worker, daemon=True).start()

    def scan_worker(self):
        try:
            root = Path(self.root_folder)
            count = 0
            batch = []
            for path in root.rglob("*"):
                if not path.is_file() or path.suffix.lower() not in core.VIDEO_EXTENSIONS:
                    continue
                parsed = core.parse_episode(path.name)
                season, episode = parsed if parsed else (None, None)
                batch.append((
                    str(path), core.get_series_name(path), season, episode, path.stem))
                count += 1
                if len(batch) >= 400:
                    self.db.upsert_episodes(batch)
                    batch.clear()
            if batch:
                self.db.upsert_episodes(batch)
            core.LOGGER.info("Library scan indexed %d video files", count)
            self.signals.scan_done.emit(count)
        except Exception as error:  # noqa: BLE001
            core.LOGGER.exception("Library scan failed")
            self.signals.status.emit(f"Scan error: {error}")
        finally:
            self._scanning = False

    # ---------- startup setting ----------

    def toggle_startup(self, checked):
        try:
            core.set_startup_enabled(SCRIPT_PATH, checked)
        except OSError as error:
            self.startup_check.blockSignals(True)
            self.startup_check.setChecked(not checked)
            self.startup_check.blockSignals(False)
            QMessageBox.critical(
                self, "Startup setting",
                f"Could not update Windows startup setting:\n{error}")
        finally:
            self._sync_startup_action()

    # ---------- tray ----------

    def start_tray(self):
        self.tray = QSystemTrayIcon(self.load_icon(), self)
        self.tray.setToolTip("EpisodeTracker - running in the background")
        menu = QMenu(self)
        open_action = menu.addAction("Open EpisodeTracker")
        open_action.triggered.connect(self.show_window)
        menu.addSeparator()
        exit_action = menu.addAction("Exit")
        exit_action.triggered.connect(self.request_exit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self.on_tray_activated)
        self.tray.messageClicked.connect(self.show_window)
        self.tray.show()

    def on_tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_window()

    def show_tray_message(self, message, msecs=5000):
        if not self.tray.isVisible():
            return
        try:
            self.tray.showMessage(APP_NAME, message, self.tray.icon(), msecs)
        except TypeError:
            self.tray.showMessage(
                APP_NAME, message, QSystemTrayIcon.MessageIcon.Information, msecs)

    WINDOW_STATE_DELAY = 400

    def _restore_window_state(self):
        """Load the saved window size, position and maximized state."""
        self._saved_geometry = None
        self._saved_maximized = False
        raw = self.db.setting("window_geometry")
        if raw:
            try:
                data = bytes.fromhex(str(raw))
                if data:
                    self._saved_geometry = data
                    self.restoreGeometry(QByteArray(data))
            except Exception:  # noqa: BLE001
                self._saved_geometry = None
        if self.db.setting("window_maximized", "0") == "1":
            self._saved_maximized = True

    def _capture_window_state(self):
        """Remember the current window geometry so reopen keeps it."""
        if not self.isVisible() or self.isMinimized():
            return
        try:
            data = bytes(self.saveGeometry())
        except Exception:  # noqa: BLE001
            return
        if not data:
            return
        maximized = bool(self.isMaximized())
        self._saved_geometry = data
        self._saved_maximized = maximized
        try:
            self.db.set_setting("window_geometry", data.hex())
            self.db.set_setting("window_maximized", "1" if maximized else "0")
        except Exception:  # noqa: BLE001
            pass

    def _queue_window_state_save(self):
        if (not getattr(self, "_window_ready", False) or not self.isVisible()
                or self.isMinimized()):
            return
        timer = getattr(self, "_geometry_timer", None)
        if timer is not None:
            timer.start(self.WINDOW_STATE_DELAY)

    def _save_window_state(self):
        if self._window_ready and not self.exiting:
            self._capture_window_state()

    def _apply_saved_window_state(self):
        data = getattr(self, "_saved_geometry", None)
        if data:
            try:
                self.restoreGeometry(QByteArray(data))
            except Exception:  # noqa: BLE001
                pass
        if getattr(self, "_saved_maximized", False):
            self.showMaximized()
        else:
            self.showNormal()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        update_margins = getattr(self, "_update_page_margins", None)
        if update_margins is not None:
            update_margins()
        self._queue_window_state_save()

    def moveEvent(self, event):
        super().moveEvent(event)
        self._queue_window_state_save()

    def changeEvent(self, event):
        if (event.type() == QEvent.Type.WindowStateChange
                and getattr(self, "_window_ready", False) and self.isVisible()):
            self._queue_window_state_save()
        super().changeEvent(event)

    def hide_to_tray(self):
        # Every time the window is closed to the tray, the next open starts
        # fresh on the Dashboard page -- at the same size and state as before.
        self._capture_window_state()
        self._reset_view_on_show = True
        self.hide()
        if not self._hide_notified:
            self.show_tray_message(
                "EpisodeTracker is still running in the system tray.", 4000)
            self._hide_notified = True

    def _prepare_dashboard_for_show(self):
        self.current_view = "dashboard"
        self.current_series = None
        self.current_season = None
        self.dashboard_button.setChecked(True)
        self.stack.setCurrentWidget(self.dashboard_page)
        self.dashboard_scroll.verticalScrollBar().setValue(0)

    PREWARM_DELAYS = (("library", 120), ("movies", 260), ("profile", 420))

    def _schedule_page_prewarm(self, extra_delay=0):
        """Build the other tabs while the Dashboard is idle.

        Rebuilding Libraries, Movies or Profile takes 20-40 ms of widget work.
        Doing it in the background after the window is shown and the startup
        scan has settled means the first click on each tab only has to switch
        pages instead of also building them, so navigation stays smooth.
        """
        generation = getattr(self, "_prewarm_generation", 0) + 1
        self._prewarm_generation = generation
        for target, delay in self.PREWARM_DELAYS:
            QTimer.singleShot(
                delay + extra_delay,
                lambda name=target, gen=generation:
                self._prewarm_page(name, gen))

    def _prewarm_page(self, target, generation):
        if generation != getattr(self, "_prewarm_generation", 0):
            return
        if getattr(self, "exiting", False) or not self.isVisible():
            return
        if getattr(self, "_scanning", False):
            # The scan invalidates the page caches when it finishes; wait for
            # that instead of building the pages twice.
            QTimer.singleShot(
                200, lambda name=target, gen=generation:
                self._prewarm_page(name, gen))
            return
        overlay = getattr(self.stack, "_overlay", None)
        if overlay is not None:
            # Never compete with a page-transition animation; try again just
            # after it should have finished.
            QTimer.singleShot(
                180, lambda name=target, gen=generation:
                self._prewarm_page(name, gen))
            return
        if self.current_view == target:
            return
        page = None
        if target == "library":
            page = self.library_page
            self.refresh_library()
        elif target == "movies":
            page = self.movies_page
            self.refresh_movies()
        elif target == "profile":
            page = self.profile_page
            self.refresh_profile()
        if page is not None:
            # Pay the first-show style/layout cost while the page is hidden.
            page.ensurePolished()
            layout = page.layout()
            if layout is not None:
                layout.activate()

    def show_window(self):
        if self.exiting:
            return
        if self._reset_view_on_show:
            self._reset_view_on_show = False
            self._prepare_dashboard_for_show()
        self._apply_saved_window_state()
        self.raise_()
        self.activateWindow()
        self.refresh_visible(force=True)
        self._schedule_page_prewarm()

    # ---------- monitor ----------

    def start_monitor(self):
        self.monitor_thread = threading.Thread(
            target=self.monitor_loop, daemon=True)
        self.monitor_thread.start()

    def start_show_waiter(self):
        self.show_thread = threading.Thread(
            target=self.wait_for_show_signal, daemon=True)
        self.show_thread.start()

    def wait_for_show_signal(self):
        while self.monitor_running and core.show_event:
            if core.kernel32.WaitForSingleObject(core.show_event, 500) == 0:
                self.signals.show.emit()

    def find_path_by_title(self, title):
        with self.db.lock:
            rows = self.db.connection.execute(
                "SELECT path,title FROM episodes").fetchall()
        wanted = Path(title).name.casefold()
        for row in rows:
            if (Path(row["path"]).name.casefold() == wanted
                    or (row["title"] + Path(row["path"]).suffix).casefold() == wanted):
                return row["path"]
        return None

    def finalize_progress(self):
        if self.current_path and self.last_position is not None:
            self.db.save_progress(
                self.current_path, self.last_position, self.last_duration or 0)
            self.signals.progress.emit()
        self.current_path = None
        self.last_position = None
        self.last_duration = None

    def monitor_loop(self):
        while self.monitor_running:
            try:
                hwnd, title = core.get_player_window()

                if not hwnd or not title:
                    self.finalize_progress()
                    self.signals.status.emit(
                        "PotPlayer not detected · Open an episode to track progress")
                    time.sleep(1)
                    continue

                title = re.sub(
                    r"\s+-\s+PotPlayer.*$", "", title, flags=re.IGNORECASE).strip()
                path = self.find_path_by_title(title)

                status = core.send_player_message(hwnd, core.POT_GET_STATUS)
                position = core.send_player_message(hwnd, core.POT_GET_POSITION)
                duration = core.send_player_message(hwnd, core.POT_GET_DURATION)

                status_names = {0: "Stopped", -1: "Stopped", 1: "Paused", 2: "Playing"}
                status_text = status_names.get(status, f"Unknown status ({status})")

                if not path:
                    self.signals.status.emit(
                        f"PotPlayer detected · File not in library: {title}")
                    time.sleep(1)
                    continue

                if status not in (1, 2) or position is None or duration is None:
                    if status in (0, -1):
                        self.finalize_progress()
                    self.signals.status.emit(
                        f"PotPlayer detected · {status_text}")
                    time.sleep(1)
                    continue

                now = time.monotonic()
                changed_file = path != self.current_path
                if changed_file:
                    self.finalize_progress()
                    self.current_path = path
                    self.last_saved_at = 0.0
                self.last_position = position
                self.last_duration = duration

                self.signals.status.emit(
                    f"PotPlayer · {status_text} · {Path(path).name} · "
                    f"{core.format_time(position)} / {core.format_time(duration)}")

                if changed_file or now - self.last_saved_at >= 5:
                    self.db.save_progress(path, position, duration)
                    self.last_saved_at = now
                    self.signals.progress.emit()

                time.sleep(1)

            except Exception as error:  # noqa: BLE001
                self.signals.status.emit(f"Monitor error: {error}")
                time.sleep(2)

    # ---------- shutdown ----------

    def request_exit(self):
        if self.exiting:
            return
        self.exiting = True
        self.exit_application()

    def exit_application(self):
        if self._exited:
            return
        self._exited = True
        if getattr(self, "_window_ready", False) and not getattr(self, "_exiting_capture", False):
            self._exiting_capture = True
            try:
                self._capture_window_state()
            except Exception:  # noqa: BLE001
                pass
        self.monitor_running = False
        self.finalize_progress()
        for thread in (getattr(self, "monitor_thread", None),
                       getattr(self, "show_thread", None)):
            if thread and thread.is_alive() and thread is not threading.current_thread():
                thread.join(timeout=2)
        self.tray.hide()
        self.db.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def closeEvent(self, event):
        if self.exiting or not self.tray.isVisible():
            self.exiting = True
            self.exit_application()
            event.accept()
            return
        event.ignore()
        self.hide_to_tray()


def install_exception_hooks():
    """Log uncaught errors to logs/episodetracker.log instead of dying silently."""
    logger = core.setup_logging()

    def handle_exception(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        logger.error("Uncaught exception", exc_info=(exc_type, exc, tb))
        try:
            app = QApplication.instance()
            if app is not None and any(
                    widget.isVisible() for widget in app.topLevelWidgets()):
                QMessageBox.critical(
                    None, f"{APP_NAME} hit a problem",
                    f"Something went wrong:\n{exc}\n\n"
                    "The details were saved to logs\\episodetracker.log.")
        except Exception:  # noqa: BLE001
            pass

    def handle_thread_exception(args):
        logger.error(
            "Uncaught thread exception",
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = handle_exception
    threading.excepthook = handle_thread_exception
    return logger


class _ShellGuid(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_ulong),
        ("Data2", ctypes.c_ushort),
        ("Data3", ctypes.c_ushort),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _ShellPropertyKey(ctypes.Structure):
    _fields_ = [("fmtid", _ShellGuid), ("pid", ctypes.c_ulong)]


class _ShellPropVariant(ctypes.Structure):
    _fields_ = [
        ("vt", ctypes.c_ushort),
        ("r1", ctypes.c_ushort),
        ("r2", ctypes.c_ushort),
        ("r3", ctypes.c_ushort),
        ("pwszVal", ctypes.c_wchar_p),
        ("pad", ctypes.c_void_p),
    ]


def _shell_guid(value):
    return _ShellGuid.from_buffer_copy(uuid.UUID(value).bytes_le)


def _com_call(ptr, index, argtypes=(), args=(), restype=ctypes.c_long):
    vtable = ctypes.cast(ctypes.c_void_p(ptr), ctypes.POINTER(ctypes.c_void_p))[0]
    method = ctypes.cast(ctypes.c_void_p(vtable), ctypes.POINTER(ctypes.c_void_p))[index]
    prototype = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)
    return prototype(method)(ctypes.c_void_p(ptr), *args)


def _com_ok(hr, action):
    if hr < 0:
        raise OSError(f"{action} failed (0x{hr & 0xffffffff:08X})")
    return hr


def _write_shell_link(path, target, arguments, working_dir, icon_path):
    """Create a Start Menu shortcut with the AppUserModelID Windows toasts need."""
    ole32 = ctypes.windll.ole32
    initialized = ole32.CoInitializeEx(None, 0x2)
    link = ctypes.c_void_p()
    try:
        clsid = _shell_guid("{00021401-0000-0000-C000-000000000046}")
        iid = _shell_guid("{000214F9-0000-0000-C000-000000000046}")
        _com_ok(ole32.CoCreateInstance(
            ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(link)),
            "CoCreateInstance(ShellLink)")
        _com_ok(_com_call(link.value, 20, [ctypes.c_wchar_p], [str(target)]), "SetPath")
        _com_ok(_com_call(link.value, 11, [ctypes.c_wchar_p], [arguments]), "SetArguments")
        _com_ok(_com_call(link.value, 9, [ctypes.c_wchar_p], [str(working_dir)]), "SetWorkingDirectory")
        _com_ok(_com_call(
            link.value, 7, [ctypes.c_wchar_p],
            ["EpisodeTracker - TV episode tracker for PotPlayer"]), "SetDescription")
        _com_ok(_com_call(
            link.value, 17, [ctypes.c_wchar_p, ctypes.c_int],
            [str(icon_path), 0]), "SetIconLocation")

        iid_props = _shell_guid("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")
        props = ctypes.c_void_p()
        _com_ok(_com_call(
            link.value, 0, [ctypes.c_void_p, ctypes.c_void_p],
            [ctypes.byref(iid_props), ctypes.byref(props)]), "QI(IPropertyStore)")
        try:
            pkey = _ShellPropertyKey(
                _shell_guid("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"), 5)
            prop = _ShellPropVariant()
            prop.vt = 31  # VT_LPWSTR
            prop.pwszVal = APP_USER_MODEL_ID
            _com_ok(_com_call(
                props.value, 6, [ctypes.c_void_p, ctypes.c_void_p],
                [ctypes.byref(pkey), ctypes.byref(prop)]), "SetValue(AppUserModelID)")
            _com_ok(_com_call(props.value, 7), "Commit")
        finally:
            _com_call(props.value, 2, [], [], ctypes.c_ulong)

        iid_file = _shell_guid("{0000010b-0000-0000-C000-000000000046}")
        persist = ctypes.c_void_p()
        _com_ok(_com_call(
            link.value, 0, [ctypes.c_void_p, ctypes.c_void_p],
            [ctypes.byref(iid_file), ctypes.byref(persist)]), "QI(IPersistFile)")
        try:
            _com_ok(_com_call(
                persist.value, 6, [ctypes.c_wchar_p, ctypes.c_int],
                [str(path), 1]), "IPersistFile.Save")
        finally:
            _com_call(persist.value, 2, [], [], ctypes.c_ulong)
    finally:
        if link.value:
            _com_call(link.value, 2, [], [], ctypes.c_ulong)
        if initialized in (0, 1):
            ole32.CoUninitialize()


def ensure_notification_shortcut():
    """Give Windows a Start Menu shortcut so toasts show the app icon and name."""
    if os.name != "nt":
        return None
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return None
    common = (Path(os.environ.get("ProgramData", r"C:\ProgramData"))
              / "Microsoft" / "Windows" / "Start Menu" / "Programs"
              / f"{APP_NAME}.lnk")
    user = (Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
            / f"{APP_NAME}.lnk")
    if common.is_file():
        return common
    if user.is_file() and not FROZEN:
        return user

    if FROZEN:
        target = Path(sys.executable).resolve()
        arguments = ""
        working_dir = target.parent
        icon_path = ICON_PATH if ICON_PATH.is_file() else target
    else:
        script = Path(__file__).resolve()
        runner = Path(sys.executable).resolve()
        pythonw = runner.with_name("pythonw.exe")
        if pythonw.is_file():
            runner = pythonw
        target = runner
        arguments = f'"{script}"'
        working_dir = script.parent
        icon_path = ICON_PATH if ICON_PATH.is_file() else target

    user.parent.mkdir(parents=True, exist_ok=True)
    _write_shell_link(user, target, arguments, working_dir, icon_path)
    try:
        ctypes.windll.shell32.SHChangeNotify(
            0x00000002, 0x0005, ctypes.c_wchar_p(str(user)), None)
    except Exception:  # noqa: BLE001
        pass
    return user


def main():
    if os.name != "nt":
        raise SystemExit("EpisodeTracker currently supports Windows only.")
    logger = install_exception_hooks()
    if not core.setup_single_instance(show_existing="--background" not in sys.argv):
        return 0

    try:
        ensure_notification_shortcut()
    except Exception:  # noqa: BLE001
        logger.warning("Could not prepare the notification shortcut", exc_info=True)
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:  # noqa: BLE001
        pass

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)
    apply_theme(app)

    window = EpisodeTracker(background="--background" in sys.argv)
    window.setProperty("appVersion", APP_VERSION)
    logger.info(
        "EpisodeTracker %s started (accent=%s, background=%s)",
        APP_VERSION, window.accent, window.background)
    if not window.background:
        window.show_window()
    code = app.exec()
    logger.info("EpisodeTracker exited (code=%s)", code)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
