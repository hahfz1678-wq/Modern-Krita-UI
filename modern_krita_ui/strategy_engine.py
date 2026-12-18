# -*- coding: utf-8 -*-
"""Masking Strategy Engine untuk memilih metode modifikasi UI berdasarkan karakteristik widget."""

from .qt_compat import QMainWindow, QMenu, QMenuBar, QWidget
from .slider_polish import apply_slider_corner_polish, detach_slider_corner_polish
from .layer_checkbox_polish import apply_layer_checkbox_polish, detach_layer_checkbox_polish
from .menu_polish import apply_menu_section_polish, detach_menu_section_polish
from .titlebar_polish import apply_titlebar_polish, detach_titlebar_polish

STRATEGY_QSS_SKIN = "qss_skin"
STRATEGY_WIDGET_STYLING = "widget_styling"
STRATEGY_OVERLAY_MASK = "overlay_mask"
STRATEGY_CUSTOM_REPLACEMENT = "custom_replacement"

SCOPE_APPLICATION = "application"
SCOPE_WIDGET = "widget"


def _class_name(obj):
    try:
        meta = obj.metaObject()
        return str(meta.className()) if meta else type(obj).__name__
    except Exception:
        return type(obj).__name__


def is_protected_canvas_widget(widget):
    """Treat every QMainWindow central-widget branch as a protected canvas zone."""
    if not isinstance(widget, QWidget):
        return False

    candidate = widget
    while candidate is not None:
        if isinstance(candidate, QMainWindow):
            try:
                central = candidate.centralWidget()
                if central is not None and (widget == central or central.isAncestorOf(widget)):
                    return True
            except RuntimeError:
                return True
        try:
            candidate = candidate.parentWidget()
        except RuntimeError:
            return True
    return False


def iter_relevant_widgets(root_widget):
    """Walk a UI root without entering any QMainWindow central-widget subtree."""
    if not isinstance(root_widget, QWidget) or is_protected_canvas_widget(root_widget):
        return

    pending = [root_widget]
    seen = set()
    while pending:
        widget = pending.pop()
        if is_protected_canvas_widget(widget):
            continue
        if widget in seen:
            continue
        seen.add(widget)
        yield widget
        try:
            children = widget.children()
        except RuntimeError:
            children = []
        for child in reversed(children):
            if isinstance(child, QWidget) and not is_protected_canvas_widget(child):
                pending.append(child)
        if isinstance(widget, (QMenu, QMenuBar)):
            try:
                actions = widget.actions()
            except RuntimeError:
                actions = []
            for action in actions:
                try:
                    submenu = action.menu()
                except RuntimeError:
                    continue
                if isinstance(submenu, QWidget) and not is_protected_canvas_widget(submenu):
                    pending.append(submenu)


class MaskingStrategy:
    """Deskripsi satu strategi modifikasi UI beserta target dan fungsi attach/detach."""

    def __init__(
        self,
        name,
        strategy_type,
        target_classes=(),
        attach_fn=None,
        detach_fn=None,
        priority=50,
        scope=SCOPE_WIDGET,
        matcher_fn=None,
        description="",
    ):
        self.name = name
        self.strategy_type = strategy_type
        self.target_classes = tuple(target_classes)
        self.attach_fn = attach_fn
        self.detach_fn = detach_fn
        self.priority = priority
        self.scope = scope
        self.matcher_fn = matcher_fn
        self.description = description

    def matches(self, widget, cls_name=None):
        if widget is None:
            return False
        if cls_name is None:
            cls_name = _class_name(widget)
        if cls_name in self.target_classes:
            return True
        if callable(self.matcher_fn):
            try:
                return bool(self.matcher_fn(widget))
            except Exception:
                return False
        return False


class MaskingStrategyEngine:
    """Koordinator pemilihan dan eksekusi strategi modifikasi widget."""

    def __init__(self):
        self._strategies = []

    def register(self, strategy):
        self._strategies = [s for s in self._strategies if s.name != strategy.name]
        self._strategies.append(strategy)
        self._strategies.sort(key=lambda s: (s.priority, s.name))

    def get_strategies(self, scope=None, strategy_type=None):
        items = self._strategies
        if scope is not None:
            items = [s for s in items if s.scope == scope]
        if strategy_type is not None:
            items = [s for s in items if s.strategy_type == strategy_type]
        return tuple(items)

    def match_strategies_for_widget(self, widget):
        if widget is None:
            return ()
        cls_name = _class_name(widget)
        return tuple(
            s for s in self.get_strategies(scope=SCOPE_WIDGET)
            if s.matches(widget, cls_name=cls_name)
        )

    def apply_to_root(self, root_widget, recovery_mgr=None, log_fn=None):
        results = {}
        if not isinstance(root_widget, QWidget) or is_protected_canvas_widget(root_widget):
            return results
        for widget in iter_relevant_widgets(root_widget):
            applied = self.apply_to_widget(
                widget,
                recovery_mgr=recovery_mgr,
                log_fn=log_fn,
                recursive=False,
            )
            for name, count in applied.items():
                results[name] = results.get(name, 0) + count
        return results

    def apply_to_widget(self, widget, recovery_mgr=None, log_fn=None, recursive=False):
        if widget is None:
            return {}
        if recursive:
            return self.apply_to_root(widget, recovery_mgr=recovery_mgr, log_fn=log_fn)

        results = {}
        cls_name = _class_name(widget)
        for strategy in self.get_strategies(scope=SCOPE_WIDGET):
            if recovery_mgr is not None and recovery_mgr.is_component_disabled(strategy.name):
                continue
            if not callable(strategy.attach_fn):
                continue
            if not strategy.matches(widget, cls_name=cls_name):
                continue
            try:
                count = strategy.attach_fn(widget, log_fn=log_fn)
                results[strategy.name] = count if isinstance(count, int) else 0
            except Exception as err:
                if recovery_mgr is not None:
                    recovery_mgr.record_error(strategy.name, err)
                elif callable(log_fn):
                    log_fn(f"ERROR strategy [{strategy.name}]: {type(err).__name__}: {err}")
        return results

    def detach_callbacks(self):
        callbacks = []
        for strategy in reversed(self.get_strategies()):
            if callable(strategy.detach_fn):
                callbacks.append((strategy.name, strategy.detach_fn))
        return tuple(callbacks)

    def summary_line(self):
        parts = [f"{s.name}({s.strategy_type})" for s in self._strategies]
        return ", ".join(parts)


def _attach_menu_adapter(root_widget, log_fn=None):
    return apply_menu_section_polish(root_widget)


def create_default_strategy_engine():
    engine = MaskingStrategyEngine()
    engine.register(MaskingStrategy(
        name="qss_skin",
        strategy_type=STRATEGY_QSS_SKIN,
        priority=10,
        scope=SCOPE_APPLICATION,
        description="Native QPalette + modern_krita_ui.qss application skin.",
    ))
    engine.register(MaskingStrategy(
        name="titlebar_polish",
        strategy_type=STRATEGY_WIDGET_STYLING,
        target_classes=("KoDockWidgetTitleBar",),
        attach_fn=apply_titlebar_polish,
        detach_fn=detach_titlebar_polish,
        priority=20,
        scope=SCOPE_WIDGET,
        description="Margins and button sizing for KoDockWidgetTitleBar.",
    ))
    engine.register(MaskingStrategy(
        name="slider_polish",
        strategy_type=STRATEGY_OVERLAY_MASK,
        target_classes=("KisDoubleSliderSpinBox", "KisSliderSpinBox"),
        attach_fn=apply_slider_corner_polish,
        detach_fn=detach_slider_corner_polish,
        priority=30,
        scope=SCOPE_WIDGET,
        description="Rounded corner overlay mask for Krita slider spinboxes.",
    ))
    engine.register(MaskingStrategy(
        name="layer_checkbox_polish",
        strategy_type=STRATEGY_OVERLAY_MASK,
        target_classes=("NodeView",),
        attach_fn=apply_layer_checkbox_polish,
        detach_fn=detach_layer_checkbox_polish,
        priority=35,
        scope=SCOPE_WIDGET,
        description="Flat rounded selection checkbox overlay for NodeView.",
    ))
    engine.register(MaskingStrategy(
        name="menu_polish",
        strategy_type=STRATEGY_CUSTOM_REPLACEMENT,
        target_classes=("QMenu",),
        matcher_fn=lambda w: isinstance(w, QMenu),
        attach_fn=_attach_menu_adapter,
        detach_fn=detach_menu_section_polish,
        priority=40,
        scope=SCOPE_WIDGET,
        description="Safe QWidgetAction section header substitution on QMenu.",
    ))
    return engine
