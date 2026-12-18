# -*- coding: utf-8 -*-
"""Overlay flat & rounded untuk checkbox pilih layer pada NodeView (kolom 2)."""

import weakref

from .qt_compat import (
    QWidget,
    QObject,
    QColor,
    QCursor,
    QPen,
    QPainter,
    QPainterPath,
    QTimer,
    QPoint,
    QRectF,
    WA_TRANSPARENT_FOR_MOUSE,
    NO_FOCUS,
    PAINTER_ANTIALIASING,
    ROUND_CAP,
    ROUND_JOIN,
    EVENT_RESIZE,
    EVENT_SHOW,
    EVENT_MOUSE_MOVE,
    EVENT_LEAVE,
    EVENT_MOUSE_BUTTON_RELEASE,
    EVENT_WHEEL,
)
from .theme_palette import get_active_ui_tokens

_CACHED_LAYER_OVERLAYS = weakref.WeakSet()
_KEEP_ALIVE = {}


def get_cached_layer_overlays():
    return list(_CACHED_LAYER_OVERLAYS)


def _is_qobject_alive(obj):
    if obj is None:
        return False
    try:
        obj.objectName()
        return True
    except RuntimeError:
        return False


class _LayerCheckboxOverlay(QWidget):
    def __init__(self, viewport, log_fn=None):
        super().__init__(viewport)
        self.setObjectName("modernKritaUiLayerCheckboxOverlay")
        self._log_fn = log_fn
        self._logged_paint_err = False
        self._error_count = 0
        self._tripped = False
        self._syncing_geom = False
        self._connections = []
        self.setAttribute(WA_TRANSPARENT_FOR_MOUSE, True)
        self.setFocusPolicy(NO_FOCUS)
        self.setGeometry(viewport.rect())
        self.show()
        self.raise_()
        _CACHED_LAYER_OVERLAYS.add(self)

    def _sync_to_viewport(self, allow_raise=True):
        if self._tripped or self._syncing_geom:
            return
        try:
            vp = self.parentWidget()
            if vp is None:
                return
            target = vp.rect()
            if self.geometry() != target:
                self._syncing_geom = True
                try:
                    self.setGeometry(target)
                finally:
                    self._syncing_geom = False
            if allow_raise:
                self.raise_()
        except RuntimeError:
            pass

    def _on_scroll(self, *_args):
        if self._tripped:
            return
        self._sync_to_viewport(allow_raise=False)
        try:
            self.update()
        except RuntimeError:
            pass

    def moveEvent(self, event):
        super().moveEvent(event)
        if self._tripped or self._syncing_geom:
            return
        vp = self.parentWidget()
        if vp is not None and self.geometry() != vp.rect():
            self._sync_to_viewport(allow_raise=False)
            self.update()

    def _connect_once(self, obj, sig_name, slot=None):
        if not _is_qobject_alive(obj):
            return
        if slot is None:
            slot = self.update
        alive = []
        already = False
        for target, sname, sslot in self._connections:
            if _is_qobject_alive(target):
                alive.append((target, sname, sslot))
                if target is obj and sname == sig_name and sslot == slot:
                    already = True
        self._connections = alive
        if already:
            return
        try:
            getattr(obj, sig_name).connect(slot)
            self._connections.append((obj, sig_name, slot))
        except Exception:
            pass

    def cleanup_hooks(self):
        for obj, sig_name, slot in self._connections:
            if _is_qobject_alive(obj):
                try:
                    getattr(obj, sig_name).disconnect(slot)
                except (TypeError, RuntimeError, AttributeError):
                    pass
        self._connections.clear()

    def _ensure_hooks(self, nv, model, sel_model):
        self._connect_once(sel_model, "selectionChanged", self.update)
        for sig_name in ("dataChanged", "layoutChanged", "rowsInserted", "rowsRemoved", "modelReset"):
            self._connect_once(model, sig_name, self.update)
        try:
            self._connect_once(nv.verticalScrollBar(), "valueChanged", self._on_scroll)
        except Exception:
            pass
        try:
            self._connect_once(nv.horizontalScrollBar(), "valueChanged", self._on_scroll)
        except Exception:
            pass
        for sig_name in ("expanded", "collapsed"):
            self._connect_once(nv, sig_name, self._on_scroll)

    def _draw_checkbox(self, painter, cell_rect, checked, hovered, tokens):
        size = min(16.0, float(cell_rect.width() - 2), float(cell_rect.height() - 2))
        if size < 8.0:
            return

        left = cell_rect.x() + (cell_rect.width() - size) / 2.0
        top = cell_rect.y() + (cell_rect.height() - size) / 2.0
        box = QRectF(left, top, size, size).adjusted(0.5, 0.5, -0.5, -0.5)

        if checked:
            fill = QColor(tokens["accent"])
            border = QColor(tokens["accent_border"])
        elif hovered:
            fill = QColor(tokens["bg_hover"])
            border = QColor(tokens["border_hover"])
        else:
            fill = QColor(tokens["bg_chk_off"])
            border = QColor(tokens["border_input"])

        box_pen = QPen(border)
        box_pen.setWidthF(1.0)
        painter.setBrush(fill)
        painter.setPen(box_pen)
        painter.drawRoundedRect(box, 3.5, 3.5)

        if checked:
            inner = QRectF(left + 1.5, top + 1.5, size - 3.0, size - 3.0)
            w = inner.width()
            h = inner.height()
            x0 = inner.x()
            y0 = inner.y()
            path = QPainterPath()
            path.moveTo(x0 + w * (2.6 / 12.0), y0 + h * (6.2 / 12.0))
            path.lineTo(x0 + w * (5.0 / 12.0), y0 + h * (8.6 / 12.0))
            path.lineTo(x0 + w * (9.4 / 12.0), y0 + h * (3.4 / 12.0))

            chk_pen = QPen(QColor(tokens["text_on_accent"]))
            chk_pen.setWidthF(max(1.5, w * (1.7 / 12.0)))
            chk_pen.setCapStyle(ROUND_CAP)
            chk_pen.setJoinStyle(ROUND_JOIN)
            painter.setBrush(QColor(0, 0, 0, 0))
            painter.setPen(chk_pen)
            painter.drawPath(path)

    def paintEvent(self, event):
        if self._tripped:
            return
        vp = self.parentWidget()
        nv = vp.parentWidget() if vp is not None else None
        if vp is None or nv is None or not nv.isVisible():
            return

        if self.geometry() != vp.rect():
            QTimer.singleShot(0, self._on_scroll)
            return

        painter = None
        try:
            model = nv.model()
            sel_model = nv.selectionModel()
            if model is None or sel_model is None:
                return
            if model.columnCount() <= 2 or nv.isColumnHidden(2):
                return

            self._ensure_hooks(nv, model, sel_model)
            tokens = get_active_ui_tokens()

            idx = None
            for probe_y in (2, 8, 16):
                cand = nv.indexAt(QPoint(max(0, vp.width() // 2), probe_y))
                if cand.isValid():
                    idx = cand
                    break
                cand = nv.indexAt(QPoint(5, probe_y))
                if cand.isValid():
                    idx = cand
                    break
            if idx is None and model.rowCount() > 0:
                idx = model.index(0, 0)
            if idx is None or not idx.isValid():
                return

            cursor_pos = vp.mapFromGlobal(QCursor.pos())
            painter = QPainter(self)
            painter.setRenderHint(PAINTER_ANTIALIASING, True)

            visited = 0
            while idx.isValid() and visited < 200:
                visited += 1
                c0 = idx.sibling(idx.row(), 0)
                c2 = idx.sibling(idx.row(), 2)
                vr = nv.visualRect(c2)
                if vr.top() > vp.height():
                    break
                if vr.width() >= 12 and vr.height() >= 12 and vr.bottom() >= 0:
                    checked = bool(sel_model.isSelected(c0))
                    hovered = vr.contains(cursor_pos)
                    self._draw_checkbox(painter, vr, checked, hovered, tokens)
                idx = nv.indexBelow(c0)
        except Exception as err:
            self._error_count += 1
            if self._log_fn and not self._logged_paint_err:
                self._logged_paint_err = True
                self._log_fn(f"ERROR layer checkbox paint: {type(err).__name__}: {err}")
            if self._error_count >= 3:
                self._tripped = True
                if self._log_fn:
                    self._log_fn("WARN layer checkbox overlay tripped circuit-breaker; detaching.")
                QTimer.singleShot(0, lambda ov=self: detach_layer_overlay(ov))
        finally:
            if painter is not None and painter.isActive():
                painter.end()


class _ViewportResizeSync(QObject):
    def __init__(self, viewport, overlay):
        super().__init__(viewport)
        self._overlay = overlay

    def eventFilter(self, obj, event):
        try:
            vp = self.parent()
            if vp is not None and obj == vp and self._overlay is not None:
                etype = event.type()
                if etype == EVENT_RESIZE or etype == EVENT_SHOW:
                    self._overlay._sync_to_viewport(allow_raise=True)
                    self._overlay.update()
                elif etype in (EVENT_MOUSE_MOVE, EVENT_LEAVE, EVENT_MOUSE_BUTTON_RELEASE, EVENT_WHEEL):
                    self._overlay.update()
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


def detach_layer_overlay(overlay):
    if overlay is None:
        return False
    key = id(overlay)
    pair = _KEEP_ALIVE.pop(key, None)
    sync = pair[1] if pair else None
    _CACHED_LAYER_OVERLAYS.discard(overlay)
    try:
        overlay._tripped = True
        overlay.cleanup_hooks()
        vp = overlay.parentWidget()
        if vp is not None:
            if sync is not None:
                try:
                    vp.removeEventFilter(sync)
                except RuntimeError:
                    pass
            vp.setProperty("_modern_krita_ui_layer_chk_overlay", None)
            vp.update()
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


def detach_layer_checkbox_polish(root_widget=None):
    removed = 0
    for _key, (overlay, _sync) in list(_KEEP_ALIVE.items()):
        if not _belongs_to_root(overlay, root_widget):
            continue
        if detach_layer_overlay(overlay):
            removed += 1
    return removed


def apply_layer_checkbox_polish(root_widget, log_fn=None):
    if root_widget is None or _class_name(root_widget) != "NodeView":
        return 0

    vp = root_widget.viewport()
    if vp is None or vp.property("_modern_krita_ui_layer_chk_overlay"):
        return 0

    overlay = _LayerCheckboxOverlay(vp, log_fn=log_fn)
    sync = _ViewportResizeSync(vp, overlay)
    vp.installEventFilter(sync)
    vp.setProperty("_modern_krita_ui_layer_chk_overlay", True)
    key = id(overlay)
    _KEEP_ALIVE[key] = (overlay, sync)
    try:
        overlay.destroyed.connect(lambda _o=None, k=key: _KEEP_ALIVE.pop(k, None))
    except Exception:
        pass
    return 1
