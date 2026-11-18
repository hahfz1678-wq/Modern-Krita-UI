# -*- coding: utf-8 -*-
"""Merapikan ruang header KoDockWidgetTitleBar tanpa menimpa konten docker di bawahnya."""

from .qt_compat import QObject, QWidget, QDockWidget, QSize

_KEEP_ALIVE = {}


class _TitlebarState(QObject):
    def __init__(self, tb, orig_margins):
        super().__init__(tb)
        self.orig_margins = orig_margins


def _class_name(obj):
    try:
        meta = obj.metaObject()
        return str(meta.className()) if meta else type(obj).__name__
    except Exception:
        return type(obj).__name__


def _safe_layout(obj):
    attr = getattr(obj, "layout", None)
    if callable(attr):
        return attr()
    return attr


def _belongs_to_root(widget, root_widget):
    if root_widget is None:
        return True
    try:
        return widget is root_widget or root_widget.isAncestorOf(widget)
    except RuntimeError:
        return False


def detach_titlebar_polish(root_widget=None):
    removed = 0
    for key, state in list(_KEEP_ALIVE.items()):
        try:
            tb = state.parent()
        except RuntimeError:
            _KEEP_ALIVE.pop(key, None)
            continue
        if tb is None:
            _KEEP_ALIVE.pop(key, None)
            continue
        if not _belongs_to_root(tb, root_widget):
            continue
        _KEEP_ALIVE.pop(key, None)
        try:
            lay = _safe_layout(tb)
            if lay is not None and state.orig_margins is not None:
                lay.setContentsMargins(*state.orig_margins)
            for child in tb.findChildren(QWidget):
                orig_btn = child.property("_animoia_orig_btn_state")
                if orig_btn is not None:
                    min_sz, max_sz, icon_sz = orig_btn
                    try:
                        child.setMinimumSize(min_sz)
                        child.setMaximumSize(max_sz)
                        child.setIconSize(icon_sz)
                        child.setProperty("_animoia_orig_btn_state", None)
                    except RuntimeError:
                        pass
            tb.setProperty("_animoia_tb_polished", None)
            tb.updateGeometry()
            dock = tb.parentWidget()
            dock_lay = _safe_layout(dock) if isinstance(dock, QDockWidget) else None
            if dock_lay is not None:
                dock_lay.invalidate()
                dock_lay.activate()
            state.setParent(None)
            state.deleteLater()
            removed += 1
        except RuntimeError:
            pass
    return removed


def apply_titlebar_polish(root_widget, log_fn=None):
    if root_widget is None:
        return 0

    count = 0
    sample_info = None
    candidates = [root_widget]
    try:
        candidates.extend(root_widget.findChildren(QWidget))
    except RuntimeError:
        return 0
    except Exception:
        pass

    for tb in candidates:
        if _class_name(tb) != "KoDockWidgetTitleBar":
            continue
        if tb.property("_animoia_tb_polished"):
            continue
        tb.setProperty("_animoia_tb_polished", True)

        lay = _safe_layout(tb)
        orig_margins = None
        if lay is not None:
            cm = lay.contentsMargins()
            orig_margins = (cm.left(), cm.top(), cm.right(), cm.bottom())
        for child in tb.findChildren(QWidget):
            if _class_name(child) == "KoDockWidgetTitleBarButton":
                child.setProperty("_animoia_orig_btn_state", (
                    QSize(child.minimumSize()),
                    QSize(child.maximumSize()),
                    QSize(child.iconSize()),
                ))
        state = _TitlebarState(tb, orig_margins)
        key = id(state)
        _KEEP_ALIVE[key] = state
        try:
            state.destroyed.connect(lambda _o=None, k=key: _KEEP_ALIVE.pop(k, None))
        except Exception:
            pass

        lay = _safe_layout(tb)
        if lay is not None:
            lay.setContentsMargins(6, 3, 6, 3)

        tb.updateGeometry()
        dock = tb.parentWidget()
        dock_lay = _safe_layout(dock) if isinstance(dock, QDockWidget) else None
        if dock_lay is not None:
            dock_lay.invalidate()
            dock_lay.activate()

        sh_h = tb.sizeHint().height()
        if sh_h < 22:
            if lay is not None:
                lay.setContentsMargins(4, 1, 4, 1)
            for child in tb.findChildren(QWidget):
                if _class_name(child) == "KoDockWidgetTitleBarButton":
                    try:
                        child.setFixedSize(14, 14)
                        child.setIconSize(QSize(12, 12))
                    except Exception:
                        pass
            tb.updateGeometry()
            if dock_lay is not None:
                dock_lay.invalidate()
                dock_lay.activate()

        if sample_info is None and isinstance(dock, QDockWidget):
            dw = dock.widget()
            dw_y = dw.y() if dw is not None else -1
            sample_info = f"tb_h={tb.height()}, sizeHint_h={tb.sizeHint().height()}, content_y={dw_y}"

        count += 1

    if count > 0 and log_fn is not None and sample_info is not None:
        log_fn(f"Titlebar polish applied to {count} KoDockWidgetTitleBar(s) ({sample_info}).")

    return count