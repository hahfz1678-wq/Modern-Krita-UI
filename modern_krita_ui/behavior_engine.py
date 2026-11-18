# -*- coding: utf-8 -*-
"""Runtime Widget Analyzer & Behavior Engine untuk deteksi dan polish widget dinamis."""

from .qt_compat import (
    QObject,
    QWidget,
    QMainWindow,
    QDockWidget,
    QDialog,
    QMenu,
    QTimer,
    EVENT_SHOW,
)


def _class_name(obj):
    try:
        meta = obj.metaObject()
        return str(meta.className()) if meta else type(obj).__name__
    except Exception:
        return type(obj).__name__


class RuntimeWidgetAnalyzer:
    """Klasifikasi cepat untuk widget yang baru tampil tanpa memindai seluruh tree."""

    MODE_DIRECT = "direct"
    MODE_RECURSIVE = "recursive"
    DIRECT_CLASSES = (
        "KisDoubleSliderSpinBox",
        "KisSliderSpinBox",
        "NodeView",
        "KoDockWidgetTitleBar",
    )

    def classify(self, widget):
        if widget is None:
            return None
        try:
            oname = widget.objectName() or ""
        except RuntimeError:
            return None
        if oname.startswith("animoia"):
            return None

        if isinstance(widget, QMenu):
            try:
                if widget.property("_animoia_menu_hooked"):
                    return None
            except RuntimeError:
                return None
            return self.MODE_DIRECT

        cls_name = _class_name(widget)
        if cls_name in self.DIRECT_CLASSES:
            return self.MODE_DIRECT
        if isinstance(widget, (QDockWidget, QDialog, QMainWindow)):
            return self.MODE_RECURSIVE
        return None


class BehaviorEngine(QObject):
    """Mengamati EVENT_SHOW secara ringan agar widget dinamis ikut ter-polish & aman di-detach."""

    def __init__(self, strategy_engine, recovery_mgr=None, log_fn=None, is_busy_fn=None):
        super().__init__(None)
        self._strategy_engine = strategy_engine
        self._recovery_mgr = recovery_mgr
        self._log_fn = log_fn
        self._is_busy_fn = is_busy_fn
        self._analyzer = RuntimeWidgetAnalyzer()
        self._enabled = False
        self._attached_app = None
        self._pending_direct = {}
        self._pending_recursive = {}
        self._flush_timer = QTimer(self)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.timeout.connect(self._flush_pending)

    def attach(self, app):
        if app is None:
            return False
        self._enabled = True
        if self._attached_app is not app:
            if self._attached_app is not None:
                self.detach(self._attached_app)
                self._enabled = True
            app.installEventFilter(self)
            self._attached_app = app
        return True

    def detach(self, app=None):
        self._enabled = False
        self._flush_timer.stop()
        self._pending_direct.clear()
        self._pending_recursive.clear()
        target = app if app is not None else self._attached_app
        if target is not None:
            try:
                target.removeEventFilter(self)
            except RuntimeError:
                pass
        self._attached_app = None

    def _schedule(self, widget, recursive):
        wid = id(widget)
        if recursive:
            self._pending_recursive[wid] = widget
        else:
            self._pending_direct[wid] = widget
        if not self._flush_timer.isActive():
            self._flush_timer.start(30)

    def _flush_pending(self):
        if not self._enabled:
            self._pending_direct.clear()
            self._pending_recursive.clear()
            return

        direct_items = list(self._pending_direct.values())
        recursive_items = list(self._pending_recursive.values())
        self._pending_direct.clear()
        self._pending_recursive.clear()

        totals = {}
        for w in direct_items:
            try:
                res = self._strategy_engine.apply_to_widget(
                    w,
                    recovery_mgr=self._recovery_mgr,
                    log_fn=self._log_fn,
                    recursive=False,
                )
                for k, v in res.items():
                    totals[k] = totals.get(k, 0) + v
            except RuntimeError:
                pass

        for w in recursive_items:
            try:
                res = self._strategy_engine.apply_to_widget(
                    w,
                    recovery_mgr=self._recovery_mgr,
                    log_fn=self._log_fn,
                    recursive=True,
                )
                for k, v in res.items():
                    totals[k] = totals.get(k, 0) + v
            except RuntimeError:
                pass

        applied_parts = [f"{k}={v}" for k, v in totals.items() if v > 0]
        if applied_parts and callable(self._log_fn):
            self._log_fn(f"Dynamic polish applied: {', '.join(applied_parts)}.")

    def eventFilter(self, obj, event):
        try:
            if not self._enabled or event.type() != EVENT_SHOW:
                return False
            if callable(self._is_busy_fn) and self._is_busy_fn():
                return False
            if not isinstance(obj, QWidget):
                return False

            mode = self._analyzer.classify(obj)
            if mode is None:
                return False

            if mode == RuntimeWidgetAnalyzer.MODE_DIRECT and isinstance(obj, QMenu):
                self._strategy_engine.apply_to_widget(
                    obj,
                    recovery_mgr=self._recovery_mgr,
                    log_fn=self._log_fn,
                    recursive=False,
                )
            else:
                self._schedule(obj, recursive=(mode == RuntimeWidgetAnalyzer.MODE_RECURSIVE))
        except RuntimeError:
            pass
        except Exception:
            pass
        return False