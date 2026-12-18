# -*- coding: utf-8 -*-
"""Selective runtime widget monitoring and batched UI polishing."""

from weakref import WeakSet
from time import perf_counter

from .qt_compat import (
    QObject,
    QWidget,
    QMainWindow,
    QDockWidget,
    QDialog,
    QMenu,
    QMenuBar,
    QToolBar,
    QTimer,
    EVENT_CHILD_ADDED,
    EVENT_SHOW,
)
from .strategy_engine import is_protected_canvas_widget, iter_relevant_widgets


class RuntimeWidgetAnalyzer:
    """Classify widgets that need direct polishing or a safe subtree scan."""

    MODE_DIRECT = "direct"
    MODE_RECURSIVE = "recursive"

    def __init__(self, strategy_engine):
        self._strategy_engine = strategy_engine

    def classify(self, widget):
        if not isinstance(widget, QWidget) or is_protected_canvas_widget(widget):
            return None
        try:
            if (widget.objectName() or "").startswith("modernKritaUi"):
                return None
        except RuntimeError:
            return None

        if self._strategy_engine.match_strategies_for_widget(widget):
            return self.MODE_DIRECT
        if isinstance(widget, (QDockWidget, QDialog, QMainWindow)):
            return self.MODE_RECURSIVE
        return None


class BehaviorEngine(QObject):
    """Monitor safe UI containers without observing application-wide input events."""

    def __init__(self, strategy_engine, recovery_mgr=None, log_fn=None, is_busy_fn=None):
        super().__init__(None)
        self._strategy_engine = strategy_engine
        self._recovery_mgr = recovery_mgr
        self._log_fn = log_fn
        self._is_busy_fn = is_busy_fn
        self._analyzer = RuntimeWidgetAnalyzer(strategy_engine)
        self._enabled = False
        self._attached_app = None
        self._pending_direct = {}
        self._pending_recursive = {}
        self._monitored_widgets = WeakSet()
        self._scanned_widgets = WeakSet()
        self._known_windows = WeakSet()
        self._known_roots = WeakSet()
        self._flush_timer = QTimer(self)
        self._flush_timer.setSingleShot(True)
        self._timer_connected = False

        # Low-overhead diagnostics: aggregate counters only; never log per event.
        self._diag_timer = QTimer(self)
        self._diag_timer.setInterval(10000)
        self._diag_timer.timeout.connect(self._log_diagnostics)
        self._reset_diagnostics()

    def attach(self, app):
        if app is None:
            return False
        if self._attached_app is not None and self._attached_app is not app:
            self.detach(self._attached_app)
        self._attached_app = app
        self._enabled = True
        if not self._diag_timer.isActive():
            self._diag_timer.start()
        if not self._timer_connected:
            self._flush_timer.timeout.connect(self._flush_pending)
            self._timer_connected = True
        return True

    def watch_window(self, window):
        if not self._enabled or not isinstance(window, QMainWindow):
            return {}
        if is_protected_canvas_widget(window):
            return {}
        try:
            if window in self._known_windows:
                return {}
            self._known_windows.add(window)
        except RuntimeError:
            return {}
        self._log_canvas_boundary(window)
        return self._scan_root(window)

    def _reset_diagnostics(self):
        self._diag = {
            "event_calls": 0,
            "event_child_added": 0,
            "event_show": 0,
            "event_other": 0,
            "event_total_ms": 0.0,
            "event_max_ms": 0.0,
            "schedule_calls": 0,
            "schedule_recursive": 0,
            "schedule_direct": 0,
            "flush_calls": 0,
            "flush_busy": 0,
            "flush_recursive_items": 0,
            "flush_direct_items": 0,
            "flush_total_ms": 0.0,
            "flush_max_ms": 0.0,
            "scan_calls": 0,
            "scan_widgets": 0,
            "scan_total_ms": 0.0,
            "scan_max_ms": 0.0,
            "filter_checks": 0,
            "filter_installed": 0,
        }

    def _log_diagnostics(self):
        if not callable(self._log_fn):
            self._reset_diagnostics()
            return

        d = self._diag
        if not (d["event_calls"] or d["flush_calls"] or d["scan_calls"]):
            return

        event_avg_us = (
            d["event_total_ms"] * 1000.0 / d["event_calls"]
            if d["event_calls"] else 0.0
        )
        flush_avg_ms = (
            d["flush_total_ms"] / d["flush_calls"]
            if d["flush_calls"] else 0.0
        )
        scan_avg_ms = (
            d["scan_total_ms"] / d["scan_calls"]
            if d["scan_calls"] else 0.0
        )

        self._log_fn(
            "PERF_DIAG 10s: "
            f"eventFilter={d['event_calls']} "
            f"(ChildAdded={d['event_child_added']}, Show={d['event_show']}, "
            f"Other={d['event_other']}, avg={event_avg_us:.1f}us, "
            f"max={d['event_max_ms']:.3f}ms); "
            f"schedule={d['schedule_calls']} "
            f"(recursive={d['schedule_recursive']}, direct={d['schedule_direct']}); "
            f"flush={d['flush_calls']} "
            f"(recursive_items={d['flush_recursive_items']}, "
            f"direct_items={d['flush_direct_items']}, busy={d['flush_busy']}, "
            f"avg={flush_avg_ms:.3f}ms, max={d['flush_max_ms']:.3f}ms); "
            f"scan_root={d['scan_calls']} (widgets={d['scan_widgets']}, "
            f"avg={scan_avg_ms:.3f}ms, max={d['scan_max_ms']:.3f}ms); "
            f"filter_install={d['filter_installed']}/{d['filter_checks']}"
        )
        self._reset_diagnostics()

    def _diag_widget_label(self, widget):
        """Return a small, safe label for slow-operation diagnostics."""
        try:
            class_name = type(widget).__name__
            object_name = widget.objectName() or ""
            if object_name:
                return f"{class_name}(objectName='{object_name}')"
            return class_name
        except RuntimeError:
            return "<deleted widget>"

    def _diag_log_slow(self, message):
        """Log only unusually slow operations; never let diagnostics affect behavior."""
        if not callable(self._log_fn):
            return
        try:
            self._log_fn(message)
        except Exception:
            pass

    def _log_canvas_boundary(self, window):
        if not callable(self._log_fn):
            return
        try:
            central = window.centralWidget()
            if central is None:
                details = "centralWidget unavailable"
            else:
                meta = central.metaObject()
                class_name = str(meta.className()) if meta is not None else type(central).__name__
                object_name = central.objectName() or ""
                details = f"centralWidget class='{class_name}', objectName='{object_name}'"
            self._log_fn(f"Canvas exclusion boundary: {details}.")
        except RuntimeError:
            pass

    def watch_widget(self, widget):
        if not self._enabled or not isinstance(widget, QWidget):
            return {}
        if is_protected_canvas_widget(widget):
            return {}
        try:
            if widget in self._known_roots:
                return {}
            self._known_roots.add(widget)
        except RuntimeError:
            return {}
        return self._scan_root(widget)

    def detach(self, app=None):
        self._enabled = False
        self._diag_timer.stop()
        self._flush_timer.stop()
        self._pending_direct.clear()
        self._pending_recursive.clear()

        for widget in list(self._monitored_widgets):
            try:
                widget.removeEventFilter(self)
            except RuntimeError:
                pass
        self._monitored_widgets.clear()
        self._scanned_widgets.clear()
        self._known_windows.clear()
        self._known_roots.clear()
        self._attached_app = None

        if self._timer_connected:
            try:
                self._flush_timer.timeout.disconnect(self._flush_pending)
            except (TypeError, RuntimeError):
                pass
            self._timer_connected = False

    def _is_monitor_container(self, widget, branch_containers):
        if isinstance(widget, (QMainWindow, QDockWidget, QDialog, QMenu, QMenuBar, QToolBar)):
            return True
        if self._analyzer.classify(widget) is not None:
            return True
        if widget in branch_containers:
            return True
        ancestor = widget.parentWidget()
        while ancestor is not None:
            if isinstance(ancestor, (QDockWidget, QDialog, QMenu, QMenuBar, QToolBar)):
                break
            if isinstance(ancestor, QMainWindow):
                return False
            ancestor = ancestor.parentWidget()
        try:
            if ancestor is None and not isinstance(widget, (QDockWidget, QDialog, QMenu)):
                return False
            if widget.layout() is not None:
                return True
            return any(isinstance(child, QWidget) for child in widget.children())
        except RuntimeError:
            return False

    def _install_widget_filter(self, widget, branch_containers):
        self._diag["filter_checks"] += 1
        if not self._enabled or is_protected_canvas_widget(widget):
            return
        try:
            if (
                widget in self._monitored_widgets
                or not self._is_monitor_container(widget, branch_containers)
            ):
                return
            widget.installEventFilter(self)
            self._monitored_widgets.add(widget)
            self._diag["filter_installed"] += 1
        except RuntimeError:
            pass

    def _scan_root(self, root_widget):
        started = perf_counter()
        widgets_before = self._diag["scan_widgets"]
        root_label = self._diag_widget_label(root_widget)
        self._diag["scan_calls"] += 1
        try:
            return self._scan_root_impl(root_widget)
        finally:
            elapsed_ms = (perf_counter() - started) * 1000.0
            self._diag["scan_total_ms"] += elapsed_ms
            self._diag["scan_max_ms"] = max(self._diag["scan_max_ms"], elapsed_ms)
            if elapsed_ms >= 100.0:
                widgets_seen = self._diag["scan_widgets"] - widgets_before
                self._diag_log_slow(
                    "PERF_SLOW scan_root: "
                    f"duration={elapsed_ms:.1f}ms; widgets={widgets_seen}; "
                    f"root={root_label}"
                )

    def _scan_root_impl(self, root_widget):
        if not self._enabled or is_protected_canvas_widget(root_widget):
            return {}

        widgets = list(iter_relevant_widgets(root_widget))
        self._diag["scan_widgets"] += len(widgets)
        branch_containers = set()
        relevant_types = (QDockWidget, QDialog, QMenu, QMenuBar, QToolBar)
        for widget in widgets:
            if not isinstance(widget, relevant_types):
                continue
            ancestor = widget.parentWidget()
            while ancestor is not None and not is_protected_canvas_widget(ancestor):
                branch_containers.add(ancestor)
                if ancestor == root_widget:
                    break
                ancestor = ancestor.parentWidget()

        totals = {}
        for widget in widgets:
            if is_protected_canvas_widget(widget):
                continue
            self._install_widget_filter(widget, branch_containers)
            try:
                if widget in self._scanned_widgets:
                    continue
                self._scanned_widgets.add(widget)
            except RuntimeError:
                continue
            applied = self._strategy_engine.apply_to_widget(
                widget,
                recovery_mgr=self._recovery_mgr,
                log_fn=self._log_fn,
                recursive=False,
            )
            for name, count in applied.items():
                totals[name] = totals.get(name, 0) + count
        return totals

    def _schedule(self, widget, recursive):
        self._diag["schedule_calls"] += 1
        if recursive:
            self._diag["schedule_recursive"] += 1
        else:
            self._diag["schedule_direct"] += 1
        if not self._enabled or not isinstance(widget, QWidget):
            return
        if is_protected_canvas_widget(widget):
            return
        try:
            if (widget.objectName() or "").startswith("modernKritaUi"):
                return
            wid = id(widget)
            if recursive:
                self._pending_direct.pop(wid, None)
                self._pending_recursive[wid] = widget
            elif wid not in self._pending_recursive:
                self._pending_direct[wid] = widget
            if not self._flush_timer.isActive():
                self._flush_timer.start(0)
        except RuntimeError:
            pass

    def _flush_pending(self):
        started = perf_counter()
        recursive_before = len(self._pending_recursive)
        direct_before = len(self._pending_direct)
        self._diag["flush_calls"] += 1
        try:
            return self._flush_pending_impl()
        finally:
            elapsed_ms = (perf_counter() - started) * 1000.0
            self._diag["flush_total_ms"] += elapsed_ms
            self._diag["flush_max_ms"] = max(self._diag["flush_max_ms"], elapsed_ms)
            if elapsed_ms >= 100.0:
                self._diag_log_slow(
                    "PERF_SLOW flush_pending: "
                    f"duration={elapsed_ms:.1f}ms; "
                    f"recursive_pending={recursive_before}; "
                    f"direct_pending={direct_before}"
                )

    def _flush_pending_impl(self):
        if not self._enabled:
            self._pending_direct.clear()
            self._pending_recursive.clear()
            return
        if callable(self._is_busy_fn) and self._is_busy_fn():
            self._diag["flush_busy"] += 1
            self._flush_timer.start(30)
            return

        recursive_items = list(self._pending_recursive.values())
        direct_items = list(self._pending_direct.values())
        self._diag["flush_recursive_items"] += len(recursive_items)
        self._diag["flush_direct_items"] += len(direct_items)
        self._pending_recursive.clear()
        self._pending_direct.clear()

        totals = {}
        for widget in recursive_items:
            if is_protected_canvas_widget(widget):
                continue
            try:
                applied = self._scan_root(widget)
                for name, count in applied.items():
                    totals[name] = totals.get(name, 0) + count
            except RuntimeError:
                pass

        for widget in direct_items:
            if is_protected_canvas_widget(widget):
                continue
            try:
                self._install_widget_filter(widget, set())
                if widget in self._scanned_widgets:
                    continue
                self._scanned_widgets.add(widget)
                applied = self._strategy_engine.apply_to_widget(
                    widget,
                    recovery_mgr=self._recovery_mgr,
                    log_fn=self._log_fn,
                    recursive=False,
                )
                for name, count in applied.items():
                    totals[name] = totals.get(name, 0) + count
            except RuntimeError:
                pass

        applied_parts = [f"{name}={count}" for name, count in totals.items() if count > 0]
        if applied_parts and callable(self._log_fn):
            self._log_fn(f"Dynamic polish applied: {', '.join(applied_parts)}.")

    def eventFilter(self, obj, event):
        started = perf_counter()
        d = self._diag
        d["event_calls"] += 1
        try:
            try:
                event_type = event.type()
            except Exception:
                event_type = None

            if event_type == EVENT_CHILD_ADDED:
                d["event_child_added"] += 1
            elif event_type == EVENT_SHOW:
                d["event_show"] += 1
            else:
                d["event_other"] += 1

            return self._handle_event_filter(obj, event, event_type)
        finally:
            elapsed_ms = (perf_counter() - started) * 1000.0
            d["event_total_ms"] += elapsed_ms
            d["event_max_ms"] = max(d["event_max_ms"], elapsed_ms)
            if elapsed_ms >= 5.0:
                if event_type == EVENT_CHILD_ADDED:
                    event_label = "ChildAdded"
                elif event_type == EVENT_SHOW:
                    event_label = "Show"
                else:
                    event_label = f"Other(type={event_type})"
                self._diag_log_slow(
                    "PERF_SLOW eventFilter: "
                    f"duration={elapsed_ms:.2f}ms; event={event_label}; "
                    f"widget={self._diag_widget_label(obj)}"
                )

    def _handle_event_filter(self, obj, event, event_type):
        try:
            if not self._enabled or not isinstance(obj, QWidget):
                return False
            if is_protected_canvas_widget(obj):
                return False

            if event_type == EVENT_CHILD_ADDED:
                if isinstance(obj, QMainWindow):
                    return False

                self._schedule(obj, recursive=True)
                return False

            if event_type != EVENT_SHOW:
                return False
            if callable(self._is_busy_fn) and self._is_busy_fn():
                return False

            mode = self._analyzer.classify(obj)
            if mode == RuntimeWidgetAnalyzer.MODE_RECURSIVE:
                if obj not in self._scanned_widgets:
                    self._schedule(obj, recursive=True)
            elif mode == RuntimeWidgetAnalyzer.MODE_DIRECT:
                self._schedule(obj, recursive=False)
        except RuntimeError:
            pass
        except Exception:
            pass
        return False
