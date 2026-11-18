# -*- coding: utf-8 -*-
"""Explicit lifecycle tracking for Modern Krita UI resources.

This module provides the resource ownership layer used by migrated polish
modules. Integration is incremental so each widget strategy can be validated
in the target Krita/Qt/PyQt runtime before other strategies are migrated.
"""

from ..qt_compat import QObject, QTimer


_UNSET = object()


class ResourceScope:
    """Owns resources installed for one logical target or feature.

    A scope records cleanup callbacks in installation order and executes them
    in reverse order. It should be explicitly detached; correctness must not
    depend on Python garbage collection or QObject destruction order.
    """

    def __init__(self, manager, key, label=None):
        self._manager = manager
        self.key = key
        self.label = str(label or key)
        self._cleanups = []
        self._strong_refs = []
        self._active = True

    @property
    def active(self):
        return self._active

    def _log(self, message):
        self._manager._log("[scope:{}] {}".format(self.label, message))

    def add_cleanup(self, callback, label="cleanup"):
        """Register a cleanup callback, or execute it if already detached."""
        if not callable(callback):
            raise TypeError("callback must be callable")
        if not self._active:
            self._run_cleanup(callback, label)
            return False
        self._cleanups.append((callback, str(label)))
        return True

    def hold(self, *objects):
        """Keep Python wrappers alive until this scope is detached."""
        if self._active:
            self._strong_refs.extend(obj for obj in objects if obj is not None)
        return objects[0] if len(objects) == 1 else objects

    def connect(self, signal, slot, label="signal"):
        """Connect a Qt signal and record a matching disconnect operation."""
        if not self._active:
            raise RuntimeError("cannot connect resources on a detached scope")
        signal.connect(slot)

        def _disconnect():
            try:
                signal.disconnect(slot)
            except (TypeError, RuntimeError):
                # Already disconnected or its C++ owner has been destroyed.
                pass

        self.add_cleanup(_disconnect, "disconnect {}".format(label))
        self.hold(signal, slot)
        return slot

    def install_event_filter(self, target, event_filter, label="event filter"):
        """Install an event filter and guarantee removeEventFilter on detach."""
        if not self._active:
            raise RuntimeError("cannot install resources on a detached scope")
        target.installEventFilter(event_filter)

        def _remove_filter():
            try:
                target.removeEventFilter(event_filter)
            except RuntimeError:
                # The target or filter's C++ QObject is already gone.
                pass

        self.add_cleanup(_remove_filter, "remove {}".format(label))
        self.hold(target, event_filter)
        return event_filter

    def timer(self, delay_ms, callback, repeat=False, label="timer"):
        """Create a cancellable QTimer owned by this scope.

        Unlike QTimer.singleShot(), this timer can be stopped during detach.
        The callback is skipped once the scope has been detached.
        """
        if not self._active:
            raise RuntimeError("cannot create resources on a detached scope")
        if not callable(callback):
            raise TypeError("callback must be callable")

        timer = QTimer(self._manager)
        timer.setSingleShot(not bool(repeat))

        def _invoke():
            if not self._active:
                return
            try:
                callback()
            except Exception as error:
                self._log("{} callback failed: {}: {}".format(
                    label, type(error).__name__, error
                ))

        timer.timeout.connect(_invoke)
        timer.start(max(0, int(delay_ms)))

        def _stop_timer():
            try:
                timer.stop()
            except RuntimeError:
                return
            try:
                timer.timeout.disconnect(_invoke)
            except (TypeError, RuntimeError):
                pass
            try:
                timer.deleteLater()
            except RuntimeError:
                pass

        self.add_cleanup(_stop_timer, "stop {}".format(label))
        self.hold(timer, _invoke)
        return timer

    def restore_value(self, getter, setter, original_value,
                      expected_current=_UNSET, label="restore value"):
        """Restore a modified value, optionally only while still plugin-owned.

        When expected_current is supplied, restoration occurs only if getter()
        still returns that value. This avoids overwriting a later change made by
        Krita or another plugin.
        """
        if not callable(getter) or not callable(setter):
            raise TypeError("getter and setter must be callable")

        def _restore():
            try:
                current = getter()
                if expected_current is not _UNSET and current != expected_current:
                    self._log("skipped {}: current value no longer matches plugin value".format(label))
                    return
                setter(original_value)
            except RuntimeError:
                # The target QObject may already have been destroyed.
                pass

        return self.add_cleanup(_restore, label)

    def detach(self):
        """Run all cleanup callbacks in reverse order; safe to call repeatedly."""
        if not self._active:
            return False
        self._active = False

        cleanups = list(reversed(self._cleanups))
        self._cleanups[:] = []
        for callback, label in cleanups:
            self._run_cleanup(callback, label)

        self._strong_refs[:] = []
        self._manager._forget_scope(self.key, self)
        self._log("detached")
        return True

    def _run_cleanup(self, callback, label):
        try:
            callback()
        except Exception as error:
            self._log("{} failed: {}: {}".format(
                label, type(error).__name__, error
            ))


class LifecycleManager(QObject):
    """Central registry for detachable UI resource scopes."""

    def __init__(self, log_fn=None, parent=None):
        super().__init__(parent)
        self._log_fn = log_fn
        self._scopes = {}
        self._closed = False

    @property
    def closed(self):
        return self._closed

    def _log(self, message):
        if self._log_fn is None:
            return
        try:
            self._log_fn("LifecycleManager: {}".format(message))
        except Exception:
            pass

    def create_scope(self, key, label=None, replace=False):
        """Create a named scope.

        Existing active scopes are returned only when replace=False and the
        caller explicitly asks for that same key; this makes attach idempotent.
        Set replace=True to detach the old scope before creating a new one.
        """
        if self._closed:
            raise RuntimeError("LifecycleManager is closed")
        if key in self._scopes:
            current = self._scopes[key]
            if current.active and not replace:
                return current
            if current.active:
                current.detach()

        scope = ResourceScope(self, key, label=label)
        self._scopes[key] = scope
        self._log("created scope {!r}".format(key))
        return scope

    def get_scope(self, key):
        scope = self._scopes.get(key)
        return scope if scope is not None and scope.active else None

    def detach_scope(self, key):
        scope = self._scopes.get(key)
        if scope is None:
            return False
        return scope.detach()

    def detach_all(self):
        """Detach all current scopes in reverse registration order."""
        scopes = list(self._scopes.values())
        detached = 0
        for scope in reversed(scopes):
            if scope.detach():
                detached += 1
        return detached

    def bind_shutdown_signal(self, signal):
        """Detach everything when an application shutdown signal is emitted."""
        if self._closed:
            return False
        root = self.create_scope("__application_shutdown__", label="application shutdown")
        root.connect(signal, self.close, label="application shutdown")
        return True

    def close(self):
        """Detach all resources and reject future scope creation."""
        if self._closed:
            return False
        self.detach_all()
        self._closed = True
        self._log("closed")
        return True

    def _forget_scope(self, key, scope):
        if self._scopes.get(key) is scope:
            self._scopes.pop(key, None)
