# -*- coding: utf-8 -*-
"""Overlay sudut membulat anti-aliased untuk bar KisDoubleSliderSpinBox / KisSliderSpinBox."""

import weakref

from .qt_compat import (
    QApplication,
    QWidget,
    QObject,
    QLineEdit,
    QColor,
    QPalette,
    QTimer,
    QPainter,
    QPainterPath,
    QRectF,
    WA_TRANSPARENT_FOR_MOUSE,
    NO_FOCUS,
    PAINTER_ANTIALIASING,
    EVENT_RESIZE,
    EVENT_SHOW,
    PALETTE_ACTIVE,
    PALETTE_HIGHLIGHT,
)
from .theme_palette import get_active_ui_tokens

_CACHED_SLIDER_OVERLAYS = weakref.WeakSet()
_KEEP_ALIVE = {}


def get_cached_slider_overlays():
    return list(_CACHED_SLIDER_OVERLAYS)


def get_cached_slider_spinboxes():
    sliders = []
    seen = set()
    for ov in list(_CACHED_SLIDER_OVERLAYS):
        try:
            le = ov.parentWidget()
            sb = le.parentWidget() if le is not None else None
            if sb is not None and id(sb) not in seen:
                seen.add(id(sb))
                sliders.append(sb)
        except RuntimeError:
            pass
    return sliders


class _SliderCornerMaskOverlay(QWidget):
    def __init__(self, parent_line_edit, radius=3.5, log_fn=None):
        super().__init__(parent_line_edit)
        self.setObjectName("animoiaSliderCornerMask")
        self._radius = float(radius)
        self._log_fn = log_fn
        self._error_count = 0
        self._tripped = False
        self.setAttribute(WA_TRANSPARENT_FOR_MOUSE, True)
        self.setFocusPolicy(NO_FOCUS)
        self.setGeometry(parent_line_edit.rect())
        self.show()
        self.raise_()
        _CACHED_SLIDER_OVERLAYS.add(self)

    def paintEvent(self, event):
        if self._tripped:
            return
        r = QRectF(self.rect())
        if r.width() < 8.0 or r.height() < 6.0:
            return

        bg_hex = get_active_ui_tokens().get("bg_input", "#1D2127")
        painter = None
        try:
            painter = QPainter(self)
            painter.setRenderHint(PAINTER_ANTIALIASING, True)

            outer = QPainterPath()
            outer.addRect(r)

            inner_rect = r.adjusted(1.5, 1.0, -2.5, -1.0)
            rad = min(self._radius, inner_rect.height() / 2.4)
            inner = QPainterPath()
            inner.addRoundedRect(inner_rect, rad, rad)

            corners_only = outer.subtracted(inner)
            painter.fillPath(corners_only, QColor(bg_hex))
        except Exception as err:
            self._error_count += 1
            if self._log_fn and self._error_count == 1:
                self._log_fn(f"ERROR slider mask paint: {type(err).__name__}: {err}")
            if self._error_count >= 3:
                self._tripped = True
                QTimer.singleShot(0, lambda ov=self: detach_slider_overlay(ov))
        finally:
            if painter is not None and painter.isActive():
                painter.end()


class _LineEditResizeSync(QObject):
    def __init__(self, line_edit, overlay):
        super().__init__(line_edit)
        self._overlay = overlay

    def eventFilter(self, obj, event):
        try:
            le = self.parent()
            if le is not None and obj == le and self._overlay is not None:
                etype = event.type()
                if etype == EVENT_RESIZE or etype == EVENT_SHOW:
                    self._overlay.setGeometry(le.rect())
                    self._overlay.raise_()
                if etype == EVENT_SHOW:
                    sb = le.parentWidget()
                    app = QApplication.instance()
                    if sb is not None and app is not None:
                        app_pal = app.palette()
                        if sb.palette().color(PALETTE_ACTIVE, PALETTE_HIGHLIGHT) != app_pal.color(PALETTE_ACTIVE, PALETTE_HIGHLIGHT):
                            sb.setPalette(app_pal)
                            le.setPalette(app_pal)
                            sb.update()
        except RuntimeError:
            pass
        return False


def _class_name(obj):
    try:
        meta = obj.metaObject()
        return str(meta.className()) if meta else type(obj).__name__
    except Exception:
        return type(obj).__name__


def _belongs_to_root(widget, root_widget):
    if root_widget is None:
        return True
    try:
        return widget is root_widget or root_widget.isAncestorOf(widget)
    except RuntimeError:
        return False


def detach_slider_overlay(overlay):
    if overlay is None:
        return False
    key = id(overlay)
    pair = _KEEP_ALIVE.pop(key, None)
    sync = pair[1] if pair else None
    _CACHED_SLIDER_OVERLAYS.discard(overlay)
    try:
        le = overlay.parentWidget()
        if le is not None:
            if sync is not None:
                try:
                    le.removeEventFilter(sync)
                except RuntimeError:
                    pass
            le.setProperty("_animoia_slider_masked", None)
            le.setPalette(QPalette())
            sb = le.parentWidget()
            if sb is not None:
                sb.setPalette(QPalette())
                sb.update()
            le.update()
        overlay.hide()
        overlay.setParent(None)
        overlay.deleteLater()
    except RuntimeError:
        pass
    if sync is not None:
        try:
            sync.deleteLater()
        except RuntimeError:
            pass
    return True


def detach_slider_corner_polish(root_widget=None):
    removed = 0
    for _key, (overlay, _sync) in list(_KEEP_ALIVE.items()):
        if not _belongs_to_root(overlay, root_widget):
            continue
        if detach_slider_overlay(overlay):
            removed += 1
    return removed


def apply_slider_corner_polish(root_widget, log_fn=None):
    if root_widget is None:
        return 0

    count = 0
    target_classes = ("KisDoubleSliderSpinBox", "KisSliderSpinBox")
    candidates = [root_widget]
    try:
        candidates.extend(root_widget.findChildren(QWidget))
    except RuntimeError:
        return 0
    except Exception:
        pass

    for widget in candidates:
        if _class_name(widget) not in target_classes:
            continue
        line_edit = widget.findChild(QLineEdit, "qt_spinbox_lineedit")
        if line_edit is None:
            continue
        if line_edit.property("_animoia_slider_masked"):
            continue

        app = QApplication.instance()
        if app is not None:
            app_pal = app.palette()
            if widget.palette().color(PALETTE_ACTIVE, PALETTE_HIGHLIGHT) != app_pal.color(PALETTE_ACTIVE, PALETTE_HIGHLIGHT):
                widget.setPalette(app_pal)
                line_edit.setPalette(app_pal)

        overlay = _SliderCornerMaskOverlay(line_edit, radius=3.5, log_fn=log_fn)
        sync = _LineEditResizeSync(line_edit, overlay)
        line_edit.installEventFilter(sync)
        line_edit.setProperty("_animoia_slider_masked", True)
        key = id(overlay)
        _KEEP_ALIVE[key] = (overlay, sync)
        try:
            overlay.destroyed.connect(lambda _o=None, k=key: _KEEP_ALIVE.pop(k, None))
        except Exception:
            pass
        count += 1

    return count