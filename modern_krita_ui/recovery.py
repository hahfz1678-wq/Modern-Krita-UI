# -*- coding: utf-8 -*-
"""Manajemen baseline, recovery tampilan native, dan cleanup lifecycle plugin."""

from .qt_compat import (
    QFont,
    QPalette,
    QWidget,
    QLineEdit,
    QAbstractButton,
    QAbstractSpinBox,
    QSlider,
    QTabBar,
    QComboBox,
    QAbstractItemView,
    WA_SET_FONT,
    PALETTE_ACTIVE,
    PALETTE_HIGHLIGHT,
)


PALETTE_INACTIVE = QPalette.ColorGroup.Inactive if hasattr(QPalette, "ColorGroup") else QPalette.Inactive


def _class_name(obj):
    try:
        meta = obj.metaObject()
        return str(meta.className()) if meta else type(obj).__name__
    except Exception:
        return type(obj).__name__


def snapshot_custom_fonts(app):
    if app is None:
        return []
    saved = []
    seen = set()
    try:
        app_pt = app.font().pointSizeF()
    except Exception:
        app_pt = -1.0
    for top in app.topLevelWidgets():
        if top is None:
            continue
        widgets = [top]
        try:
            widgets.extend(top.findChildren(QWidget))
        except Exception:
            pass
        for w in widgets:
            wid = id(w)
            if wid in seen:
                continue
            try:
                f = w.font()
                if w.testAttribute(WA_SET_FONT) or (app_pt > 0 and abs(f.pointSizeF() - app_pt) > 0.05):
                    seen.add(wid)
                    saved.append((w, QFont(f)))
            except RuntimeError:
                pass
    return saved


def restore_custom_fonts(saved):
    for w, font in saved:
        try:
            w.setFont(font)
        except RuntimeError:
            pass


class UIRecoveryManager:
    """Menyimpan snapshot baseline Krita sebelum styling dan memulihkannya saat detach."""

    def __init__(self, log_fn=None):
        self._log_fn = log_fn
        self._baseline_captured = False
        self._baseline_palette = None
        self._baseline_font = None
        self._baseline_style_name = ""
        self._baseline_stylesheet = ""
        self._had_external_stylesheet = False
        self._plugin_owns_qss = False
        self._component_errors = {}
        self._disabled_components = set()

    def _log(self, message):
        if callable(self._log_fn):
            try:
                self._log_fn(message)
            except Exception:
                pass

    def capture_baseline(self, app):
        if app is None or self._baseline_captured:
            return False
        try:
            self._baseline_palette = QPalette(app.palette())
            self._baseline_font = QFont(app.font())
            st = app.style()
            self._baseline_style_name = st.objectName() if st is not None else ""
            self._baseline_stylesheet = app.styleSheet() or ""
            self._had_external_stylesheet = bool(self._baseline_stylesheet.strip())
            self._baseline_captured = True
            return True
        except Exception as err:
            self._log(f"WARN capture baseline failed: {type(err).__name__}: {err}")
            return False

    def restore_baseline_app_font(self, app):
        if app is not None and self._baseline_captured and self._baseline_font is not None:
            try:
                app.setFont(QFont(self._baseline_font))
            except Exception:
                pass

    @property
    def has_baseline(self):
        return self._baseline_captured

    @property
    def had_external_stylesheet(self):
        return self._had_external_stylesheet

    def set_plugin_owns_qss(self, active):
        self._plugin_owns_qss = bool(active)

    def is_component_disabled(self, name):
        return name in self._disabled_components

    def record_error(self, name, err, threshold=3):
        count = self._component_errors.get(name, 0) + 1
        self._component_errors[name] = count
        self._log(f"ERROR [{name}] (#{count}): {type(err).__name__}: {err}")
        if count >= threshold and name not in self._disabled_components:
            self._disabled_components.add(name)
            self._log(f"WARN [{name}] disabled by recovery circuit-breaker after {count} errors.")
            return True
        return False

    def reset_health(self):
        self._component_errors.clear()
        self._disabled_components.clear()

    def detach_components(self, detach_callbacks, root_widget=None):
        total = 0
        for name, fn in detach_callbacks:
            try:
                removed = fn(root_widget)
                if isinstance(removed, int):
                    total += removed
            except Exception as err:
                self._log(f"ERROR detach [{name}]: {type(err).__name__}: {err}")
        return total

    def restore_native_ui(self, app, detach_callbacks):
        removed = self.detach_components(detach_callbacks, root_widget=None)
        if app is None:
            return False

        saved_fonts = snapshot_custom_fonts(app)

        baseline_hl = None
        baseline_hl_inact = None
        if self._baseline_captured and self._baseline_palette is not None:
            baseline_hl = self._baseline_palette.color(PALETTE_ACTIVE, PALETTE_HIGHLIGHT)
            baseline_hl_inact = self._baseline_palette.color(PALETTE_INACTIVE, PALETTE_HIGHLIGHT)

        try:
            if self._baseline_captured and self._baseline_palette is not None:
                app.setPalette(QPalette(self._baseline_palette))
            if self._plugin_owns_qss:
                app.setStyleSheet(self._baseline_stylesheet if self._baseline_captured else "")
                self._plugin_owns_qss = False
            if self._baseline_style_name:
                cur_st = app.style()
                if cur_st is not None and cur_st.objectName().lower() != self._baseline_style_name.lower():
                    app.setStyle(self._baseline_style_name)
            if self._baseline_captured and self._baseline_palette is not None:
                app.setPalette(QPalette(self._baseline_palette))
        except Exception as err:
            self._log(f"ERROR restore baseline: {type(err).__name__}: {err}")
            return False

        target_types = (
            QAbstractButton,
            QAbstractSpinBox,
            QSlider,
            QTabBar,
            QComboBox,
            QAbstractItemView,
        )
        repolished = set()
        for top in app.topLevelWidgets():
            if top is None:
                continue
            widgets = [top]
            try:
                widgets.extend(top.findChildren(QWidget))
            except Exception:
                pass
            for w in widgets:
                wid = id(w)
                if wid in repolished:
                    continue
                cls_name = _class_name(w)
                is_slider_sb = "SliderSpinBox" in cls_name
                pal = w.palette()
                has_drifted_pal = (
                    baseline_hl is not None and (
                        pal.color(PALETTE_ACTIVE, PALETTE_HIGHLIGHT) != baseline_hl
                        or pal.color(PALETTE_INACTIVE, PALETTE_HIGHLIGHT) != baseline_hl_inact
                    )
                )
                if not (isinstance(w, target_types) or is_slider_sb or has_drifted_pal):
                    continue
                repolished.add(wid)
                try:
                    if is_slider_sb or isinstance(w, (QAbstractSpinBox, QAbstractItemView)) or has_drifted_pal:
                        w.setPalette(QPalette())
                        if baseline_hl is not None and (
                            w.palette().color(PALETTE_ACTIVE, PALETTE_HIGHLIGHT) != baseline_hl
                            or w.palette().color(PALETTE_INACTIVE, PALETTE_HIGHLIGHT) != baseline_hl_inact
                        ):
                            w.setPalette(QPalette(self._baseline_palette))
                        if isinstance(w, QAbstractItemView):
                            vp = w.viewport()
                            if vp is not None:
                                vp.setPalette(QPalette())
                                vp.update()
                        le = w.findChild(QLineEdit, "qt_spinbox_lineedit")
                        if le is not None:
                            le.setPalette(QPalette())
                            if baseline_hl is not None and (
                                le.palette().color(PALETTE_ACTIVE, PALETTE_HIGHLIGHT) != baseline_hl
                                or le.palette().color(PALETTE_INACTIVE, PALETTE_HIGHLIGHT) != baseline_hl_inact
                            ):
                                le.setPalette(QPalette(self._baseline_palette))
                            le.update()
                    st = w.style()
                    if st is not None:
                        st.unpolish(w)
                        st.polish(w)
                    w.update()
                except RuntimeError:
                    pass
            try:
                st = top.style()
                if st is not None:
                    st.unpolish(top)
                    st.polish(top)
                top.update()
            except RuntimeError:
                pass

        self.restore_baseline_app_font(app)
        restore_custom_fonts(saved_fonts)

        self._log(f"Native UI restored (detached {removed} polish item(s)).")
        return True