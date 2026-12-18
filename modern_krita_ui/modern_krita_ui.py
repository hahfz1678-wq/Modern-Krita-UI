# -*- coding: utf-8 -*-
"""Modern Krita UI Extension -- main lifecycle and theme controller."""

import time
from pathlib import Path
from datetime import datetime

from krita import Extension

from .qt_compat import (
    QApplication,
    QObject,
    QMainWindow,
    QDialog,
    QPalette,
    QAbstractButton,
    QAbstractItemView,
    QAbstractSpinBox,
    QComboBox,
    QLineEdit,
    QSlider,
    QTabBar,
    QMenu,
    QMenuBar,
    QTimer,
    QFileSystemWatcher,
    QT_VERSION_STR,
    PYQT_VERSION_STR,
    EVENT_APP_PALETTE_CHANGE,
    PALETTE_ACTIVE,
    PALETTE_HIGHLIGHT,
)
from .theme_palette import (
    build_modern_krita_ui_palette,
    capture_native_theme,
    generate_runtime_icons,
    get_active_native_theme_name,
    find_kritarc_path,
    get_plugin_data_dir,
    read_krita_theme_name,
    resolve_active_ui_tokens,
)
from .slider_polish import (
    get_cached_slider_spinboxes,
    get_cached_slider_overlays,
)
from .layer_checkbox_polish import get_cached_layer_overlays
from .recovery import UIRecoveryManager
try:
    from .recovery import snapshot_custom_fonts, restore_custom_fonts
except ImportError:
    def snapshot_custom_fonts(_app):
        return []
    def restore_custom_fonts(_saved):
        pass
from .global_font_settings import (
    GlobalFontSettingsDialog,
    build_global_font_qss,
    load_global_font_settings,
    make_global_font,
    reset_global_font_settings,
    save_global_font_settings,
)
from .strategy_engine import create_default_strategy_engine, iter_relevant_widgets
from .behavior_engine import BehaviorEngine


def _class_name(obj):
    try:
        meta = obj.metaObject()
        return str(meta.className()) if meta else type(obj).__name__
    except Exception:
        return type(obj).__name__


class _PaletteChangeWatcher(QObject):
    def __init__(self, qwin, ext):
        super().__init__(qwin)
        self._ext = ext

    def eventFilter(self, obj, event):
        try:
            if event.type() == EVENT_APP_PALETTE_CHANGE:
                self._ext._schedule_theme_sync(reason="event")
        except Exception:
            pass
        return False


class ModernKritaUI(Extension):

    def __init__(self, parent):
        super().__init__(parent)

        base_dir = Path(__file__).resolve().parent
        self._style_path = base_dir / "styles" / "modern_krita_ui.qss"
        self._icons_dir = base_dir / "styles" / "icons"
        self._qss_template = None
        self._modern_krita_ui_qss_active = False
        self._applying_theme = False
        self._last_applied_sig = None
        self._last_qss_text = None
        self._last_text_on_accent = None
        self._rc_watcher = None
        self._theme_sync_pending = False
        self._last_rc_name = ""
        self._ui_enabled = True
        self._missed_palette_event = False
        self._resync_attempts = 0
        self._global_font_settings = None
        self._global_font_qss = ""

        self._log_path = (
            get_plugin_data_dir()
            / "logs"
            / "modern-krita-ui.log"
        )
        self._trim_old_log()
        self._recovery = UIRecoveryManager(log_fn=self._log)
        self._strategy_engine = create_default_strategy_engine()
        self._behavior_engine = BehaviorEngine(
            self._strategy_engine,
            recovery_mgr=self._recovery,
            log_fn=self._log,
            is_busy_fn=lambda: self._applying_theme,
        )

    def _detach_callbacks(self):
        return self._strategy_engine.detach_callbacks()

    def _trim_old_log(self, max_bytes=262144):
        try:
            if self._log_path.is_file() and self._log_path.stat().st_size > max_bytes:
                lines = self._log_path.read_text(encoding="utf-8", errors="ignore").splitlines()
                self._log_path.write_text("\n".join(lines[-200:]) + "\n", encoding="utf-8")
        except Exception:
            pass

    def _log(self, message):
        try:
            self._log_path.parent.mkdir(
                parents=True,
                exist_ok=True
            )

            timestamp = datetime.now().isoformat(
                timespec="seconds"
            )

            with self._log_path.open(
                "a",
                encoding="utf-8"
            ) as log:
                log.write(
                    f"[{timestamp}] {message}\n"
                )
        except Exception:
            pass

    def _palette_sig(self, pal):
        try:
            if hasattr(QPalette, "ColorRole"):
                g = QPalette.ColorGroup.Active
                roles = (
                    QPalette.ColorRole.Window,
                    QPalette.ColorRole.Base,
                    QPalette.ColorRole.Button,
                    QPalette.ColorRole.Highlight,
                    QPalette.ColorRole.Link,
                    QPalette.ColorRole.HighlightedText,
                )
            else:
                g = QPalette.Active
                roles = (
                    QPalette.Window,
                    QPalette.Base,
                    QPalette.Button,
                    QPalette.Highlight,
                    QPalette.Link,
                    QPalette.HighlightedText,
                )
            return tuple(pal.color(g, r).name().upper() for r in roles)
        except Exception:
            return None

    def _get_qss_template(self):
        if self._qss_template is None and self._style_path.is_file():
            self._qss_template = self._style_path.read_text(encoding="utf-8-sig")
        return self._qss_template

    def _repolish_visible_accent_widgets(self, app, pal):
        """Refresh QStyleSheetStyle cache only for visible accent-bearing widgets."""
        repolished = set()
        target_types = (
            QAbstractButton,
            QAbstractSpinBox,
            QSlider,
            QTabBar,
            QComboBox,
            QAbstractItemView,
        )
        for top in app.topLevelWidgets():
            if top is None or not top.isVisible():
                continue
            widgets = iter_relevant_widgets(top)
            for w in widgets:
                wid = id(w)
                if wid in repolished:
                    continue
                try:
                    if not w.isVisible():
                        continue
                    is_slider_sb = "SliderSpinBox" in _class_name(w)
                    if not (isinstance(w, target_types) or is_slider_sb):
                        continue
                    repolished.add(wid)
                    st = w.style()
                    if st is not None:
                        st.unpolish(w)
                        st.polish(w)
                    if is_slider_sb:
                        w.setPalette(pal)
                        le = w.findChild(QLineEdit, "qt_spinbox_lineedit")
                        if le is not None:
                            le.setPalette(pal)
                    w.update()
                except RuntimeError:
                    pass

        for w in get_cached_slider_spinboxes():
            try:
                if w.isVisible() and id(w) not in repolished:
                    w.setPalette(pal)
                    w.update()
            except RuntimeError:
                pass
        for ov in get_cached_slider_overlays():
            try:
                if ov.isVisible():
                    ov.update()
            except RuntimeError:
                pass
        for ov in get_cached_layer_overlays():
            try:
                if ov.isVisible():
                    ov.update()
            except RuntimeError:
                pass

    def _apply_theme_tokens(self, app, initial_startup=False, force_qss=False):
        if app is None:
            return 0.0
        if not self._ui_enabled and not initial_startup:
            return 0.0

        t0 = time.perf_counter()
        tokens = resolve_active_ui_tokens()
        pal = build_modern_krita_ui_palette(tokens)
        new_sig = self._palette_sig(pal)

        pal_ms = 0.0
        qss_ms = 0.0
        refresh_ms = 0.0

        self._applying_theme = True
        try:
            current_app_sig = self._palette_sig(app.palette())
            if new_sig != self._last_applied_sig or current_app_sig != new_sig:
                tp = time.perf_counter()
                app.setPalette(pal)
                pal_ms = (time.perf_counter() - tp) * 1000.0
                self._last_applied_sig = new_sig
                if initial_startup:
                    self._log(
                        f"Modern Krita UI QPalette applied (Qt {QT_VERSION_STR} / PyQt {PYQT_VERSION_STR}, "
                        f"theme={tokens['theme_name']}, accent={tokens['accent']})."
                    )

            template = self._get_qss_template()
            need_qss = initial_startup or force_qss or (self._last_text_on_accent != tokens["text_on_accent"])
            did_qss = False
            if template is not None:
                can_write_qss = (not app.styleSheet().strip()) or self._modern_krita_ui_qss_active
                if can_write_qss and need_qss:
                    active_icon_dir = generate_runtime_icons(self._icons_dir, tokens)
                    stylesheet = template
                    qss_vars = {
                        "ICON_DIR": active_icon_dir.as_posix(),
                        "BG_GAP": tokens["bg_gap"],
                        "BG_CHROME": tokens["bg_chrome"],
                        "BG_PANEL": tokens["bg_panel"],
                        "BG_VIEW": tokens["bg_view"],
                        "BG_VIEW_ALT": tokens["bg_view_alt"],
                        "BG_INPUT": tokens["bg_input"],
                        "BG_CHK_OFF": tokens["bg_chk_off"],
                        "BG_BTN": tokens["bg_btn"],
                        "BG_HOVER": tokens["bg_hover"],
                        "BG_PRESSED": tokens["bg_pressed"],
                        "BG_TOOLTIP": tokens["bg_tooltip"],
                        "BORDER_SUBTLE": tokens["border_subtle"],
                        "BORDER_INPUT": tokens["border_input"],
                        "BORDER_HOVER": tokens["border_hover"],
                        "SCROLL_HANDLE": tokens["scroll_handle"],
                        "SCROLL_HOVER": tokens["scroll_hover"],
                        "SLIDER_GROOVE": tokens["slider_groove"],
                        "SLIDER_HANDLE": tokens["slider_handle"],
                        "SLIDER_HANDLE_BORDER": tokens["slider_handle_border"],
                        "TEXT_MAIN": tokens["text_main"],
                        "TEXT_VIEW": tokens["text_view"],
                        "TEXT_BRIGHT": tokens["text_bright"],
                        "TEXT_MUTED": tokens["text_muted"],
                        "TEXT_DISABLED": tokens["text_disabled"],
                        "TEXT_TOOLTIP": tokens["text_tooltip"],
                        "GLOBAL_FONT_RULES": self._global_font_qss,
                    }
                    for key, val in qss_vars.items():
                        stylesheet = stylesheet.replace("{{" + key + "}}", val)

                    if stylesheet.strip() and stylesheet != self._last_qss_text:
                        saved_fonts = [] if initial_startup else snapshot_custom_fonts(app)
                        tq = time.perf_counter()
                        app.setStyleSheet(stylesheet)
                        qss_ms = (time.perf_counter() - tq) * 1000.0
                        if not initial_startup:
                            restore_custom_fonts(saved_fonts)
                        self._last_qss_text = stylesheet
                        self._last_text_on_accent = tokens["text_on_accent"]
                        self._modern_krita_ui_qss_active = True
                        self._recovery.set_plugin_owns_qss(True)
                        did_qss = True
                        if initial_startup:
                            self._log(
                                f"Modern Krita UI v1.2.0 stylesheet loaded "
                                f"(theme={tokens['theme_name']}, accent={tokens['accent']})."
                            )
                elif initial_startup:
                    self._log("INFO: Existing QApplication stylesheet detected; QSS skipped.")
            else:
                self._log("ERROR: QSS file not found.")

            if not initial_startup:
                tr = time.perf_counter()
                if not did_qss:
                    self._repolish_visible_accent_widgets(app, pal)
                else:
                    for w in get_cached_slider_spinboxes():
                        try:
                            if w.isVisible():
                                w.setPalette(pal)
                                le = w.findChild(QLineEdit, "qt_spinbox_lineedit")
                                if le is not None:
                                    le.setPalette(pal)
                                w.update()
                        except RuntimeError:
                            pass
                    for ov in get_cached_slider_overlays():
                        try:
                            if ov.isVisible():
                                ov.update()
                        except RuntimeError:
                            pass
                    for ov in get_cached_layer_overlays():
                        try:
                            if ov.isVisible():
                                ov.update()
                        except RuntimeError:
                            pass
                for top in app.topLevelWidgets():
                    if top is not None and top.isVisible():
                        top.update()
                refresh_ms = (time.perf_counter() - tr) * 1000.0
        except Exception as error:
            self._log(f"ERROR theme apply: {type(error).__name__}: {error}")
        finally:
            QTimer.singleShot(150, self._clear_applying_flag)

        total_ms = (time.perf_counter() - t0) * 1000.0
        return total_ms

    def _clear_applying_flag(self):
        self._applying_theme = False
        if self._missed_palette_event:
            self._missed_palette_event = False
            if self._resync_attempts < 2:
                self._resync_attempts += 1
                self._ensure_palette_in_sync(reason="post_apply")
            else:
                self._log("WARN: Palette sync cap reached; skipping auto-resync until next theme change.")
        else:
            app = QApplication.instance()
            if app is not None and self._last_applied_sig is not None and self._palette_sig(app.palette()) == self._last_applied_sig:
                self._resync_attempts = 0

    def _ensure_palette_in_sync(self, reason="sync_check"):
        if not self._ui_enabled or self._applying_theme:
            return
        app = QApplication.instance()
        if app is None or self._last_applied_sig is None:
            return
        if self._palette_sig(app.palette()) != self._last_applied_sig:
            ms = self._apply_theme_tokens(app, initial_startup=False, force_qss=False)
            self._log(f"Palette re-synced ({reason}) for '{get_active_native_theme_name()}' ({ms:.1f}ms).")
        else:
            self._resync_attempts = 0

    def _ensure_rc_watcher(self):
        rc = find_kritarc_path()
        if rc is None:
            return
        if self._rc_watcher is None:
            self._rc_watcher = QFileSystemWatcher(QApplication.instance())
            self._rc_watcher.fileChanged.connect(self._on_kritarc_changed)
        rc_str = str(rc)
        if rc_str not in self._rc_watcher.files():
            self._rc_watcher.addPath(rc_str)

    def _on_kritarc_changed(self, path):
        QTimer.singleShot(100, self._ensure_rc_watcher)
        self._schedule_theme_sync(reason="kritarc")

    def _hook_krita_theme_menu(self, qwin):
        if qwin is None or qwin.property("_modern_krita_ui_theme_menu_hooked"):
            return
        try:
            safe_widgets = list(iter_relevant_widgets(qwin))
            menus = [widget for widget in safe_widgets if isinstance(widget, QMenu)]
            mb = next((widget for widget in safe_widgets if isinstance(widget, QMenuBar)), None)
            if mb is not None:
                stack = [a.menu() for a in mb.actions() if a.menu() is not None]
                seen_ids = {id(m) for m in menus}
                while stack:
                    m = stack.pop()
                    if id(m) not in seen_ids:
                        seen_ids.add(id(m))
                        menus.append(m)
                    for a in m.actions():
                        sm = a.menu()
                        if sm is not None and id(sm) not in seen_ids:
                            seen_ids.add(id(sm))
                            menus.append(sm)

            known_themes = {
                "krita darker",
                "krita dark",
                "krita neutral",
                "krita bright",
                "krita blender",
                "krita dark orange",
                "breeze dark",
                "breeze light",
                "breeze high contrast",
            }
            for menu in menus:
                oname = (menu.objectName() or "").lower()
                title = (menu.title() or "").replace("&", "").lower()
                acts = menu.actions()
                theme_hits = sum(
                    1 for a in acts
                    if (a.text() or "").replace("&", "").strip().lower() in known_themes
                )
                if title != "scripts" and (title in ("theme", "themes") or "theme" in oname or theme_hits >= 2):
                    menu.triggered.connect(self._on_theme_menu_triggered)
                    qwin.setProperty("_modern_krita_ui_theme_menu_hooked", True)
                    self._log(f"Theme menu hooked (title='{menu.title()}', actions={len(acts)}).")
                    break
        except Exception:
            pass

    def _on_theme_menu_triggered(self, action):
        try:
            picked = (action.text() or "").replace("&", "").strip()
            if picked:
                self._schedule_theme_sync(reason=f"menu:{picked}", hint=picked)
                return
        except Exception:
            pass
        self._schedule_theme_sync(reason="menu")

    def _schedule_theme_sync(self, reason="unknown", hint=None):
        if self._applying_theme and reason in ("event", "paletteChanged"):
            self._missed_palette_event = True
            return
        if self._theme_sync_pending and not hint:
            return
        self._theme_sync_pending = True
        QTimer.singleShot(80, lambda r=reason, h=hint: self._sync_native_theme_now(reason=r, hint=h))

    def _sync_native_theme_now(self, reason="unknown", hint=None):
        self._theme_sync_pending = False
        if not self._ui_enabled:
            return
        app = QApplication.instance()
        if app is None:
            return

        cur_active = get_active_native_theme_name()
        rc_name = read_krita_theme_name()

        if hint:
            if hint.lower() == cur_active.lower():
                return
            new_name = capture_native_theme(theme_name_hint=hint, fallback_palette=app.palette())
        elif reason in ("event", "paletteChanged"):
            new_name = capture_native_theme(fallback_palette=app.palette(), prefer_palette=True)
        elif reason in ("kritarc", "dialog_open"):
            if not rc_name or rc_name == self._last_rc_name:
                return
            self._last_rc_name = rc_name
            if rc_name.lower() == cur_active.lower():
                return
            new_name = capture_native_theme(theme_name_hint=rc_name, fallback_palette=app.palette())
        else:
            return

        if rc_name and reason == "kritarc":
            self._last_rc_name = rc_name

        if new_name.lower() == cur_active.lower():
            if reason in ("event", "paletteChanged") and self._last_applied_sig is not None:
                if self._palette_sig(app.palette()) != self._last_applied_sig:
                    if self._resync_attempts < 2:
                        self._resync_attempts += 1
                        ms = self._apply_theme_tokens(app, initial_startup=False, force_qss=False)
                        self._log(f"Palette drift corrected for '{cur_active}' ({ms:.1f}ms).")
                else:
                    self._resync_attempts = 0
            return

        self._resync_attempts = 0
        self._missed_palette_event = False
        ms = self._apply_theme_tokens(app, initial_startup=False, force_qss=True)
        tokens = resolve_active_ui_tokens()
        self._log(
            f"Native theme switched ({reason}): '{cur_active}' -> '{new_name}' "
            f"(accent={tokens['accent']}, {ms:.1f}ms)."
        )

    def reapply_accent_live(self):
        app = QApplication.instance()
        if app is not None:
            self._resync_attempts = 0
            self._missed_palette_event = False
            ms = self._apply_theme_tokens(app, initial_startup=False, force_qss=False)
            tokens = resolve_active_ui_tokens()
            self._log(
                f"Accent updated live for '{get_active_native_theme_name()}' -> {tokens['accent']} ({ms:.1f}ms)"
            )

    def setup(self):
        app = QApplication.instance()

        if app is None:
            self._log("ERROR: QApplication unavailable.")
            return
        self._recovery.capture_baseline(app)

        try:
            self._last_rc_name = read_krita_theme_name()
            native_pal = QPalette(app.palette())
            tname = capture_native_theme(fallback_palette=native_pal, prefer_palette=True)
            hl = native_pal.color(PALETTE_ACTIVE, PALETTE_HIGHLIGHT).name().upper()
            self._log(f"Captured Krita native theme: '{tname}' (native Highlight={hl})")
        except Exception as error:
            self._log(f"WARN capture Krita native theme: {error}")

        self._apply_saved_global_font(app)
        ms = self._apply_theme_tokens(app, initial_startup=True, force_qss=True)
        self._log(f"Initial theme setup finished in {ms:.1f}ms.")
        self._log(f"Strategy engine ready: {self._strategy_engine.summary_line()}")
        self._behavior_engine.attach(app)
        self._log("Behavior engine attached (selective canvas-isolated widget monitoring active).")

        try:
            app.paletteChanged.connect(lambda _pal: self._schedule_theme_sync(reason="paletteChanged"))
        except Exception:
            pass
        try:
            app.aboutToQuit.connect(self._on_app_quit)
        except Exception:
            pass
        self._ensure_rc_watcher()

    def _on_app_quit(self):
        try:
            app = QApplication.instance()
            self._behavior_engine.detach(app)
            self._recovery.restore_native_ui(app, self._detach_callbacks())
        except Exception:
            pass

    def _polish_all_windows(self):
        if not self._ui_enabled:
            return
        self._ensure_palette_in_sync(reason="polish_windows")
        app = QApplication.instance()
        if app is None:
            return
        totals = {}
        try:
            tops = list(app.topLevelWidgets())
        except Exception:
            tops = []

        for top in tops:
            if top is None:
                continue
            if isinstance(top, QMainWindow):
                self._hook_krita_theme_menu(top)
                applied = self._behavior_engine.watch_window(top)
            elif isinstance(top, QDialog):
                applied = self._behavior_engine.watch_widget(top)
            else:
                continue
            for name, count in applied.items():
                totals[name] = totals.get(name, 0) + count

        if totals.get("slider_polish", 0) > 0:
            self._log(f"Slider corner polish applied to {totals['slider_polish']} widget(s).")
        if totals.get("menu_polish", 0) > 0:
            self._log(f"Menu section headers restored on {totals['menu_polish']} section(s).")
        if totals.get("layer_checkbox_polish", 0) > 0:
            self._log(f"Layer checkbox polish applied to {totals['layer_checkbox_polish']} NodeView(s).")

    def createActions(self, window):
        try:
            accent_action = window.createAction(
                "modern_krita_ui_choose_accent",
                "Modern Krita UI: Choose Accent Color...",
                "tools/scripts"
            )
            accent_action.triggered.connect(self._open_accent_dialog)
            self._log("Action 'Modern Krita UI: Choose Accent Color...' registered in tools/scripts.")
        except Exception as error:
            self._log(f"Failed to register accent action: {error}")

        try:
            font_action = window.createAction(
                "modern_krita_ui_global_font_settings",
                "Modern Krita UI: Global Font Settings...",
                "tools/scripts"
            )
            font_action.triggered.connect(self._open_global_font_settings)
            self._log("Action 'Modern Krita UI: Global Font Settings...' registered in tools/scripts.")
        except Exception as error:
            self._log(f"Failed to register global font settings action: {error}")

        qwin = None
        try:
            qwin = window.qwindow()
            if qwin is not None and not qwin.property("_modern_krita_ui_palette_watcher"):
                watcher = _PaletteChangeWatcher(qwin, self)
                qwin.installEventFilter(watcher)
                qwin.setProperty("_modern_krita_ui_palette_watcher", watcher)
        except Exception:
            pass
        if qwin is not None:
            self._behavior_engine.watch_window(qwin)

        for delay in (250, 1000, 2500):
            QTimer.singleShot(delay, self._polish_all_windows)

    def _open_accent_dialog(self):
        try:
            self._sync_native_theme_now(reason="dialog_open")
            from .accent_dialog import ModernKritaAccentDialog
            app = QApplication.instance()
            parent = app.activeWindow() if app is not None else None
            dlg = ModernKritaAccentDialog(parent=parent, on_change=self.reapply_accent_live)
            self._behavior_engine.watch_widget(dlg)
            try:
                dlg.exec()
            finally:
                dlg.deleteLater()
        except Exception as error:
            self._log(f"Failed to open accent dialog: {type(error).__name__}: {error}")

    def _apply_saved_global_font(self, app):
        try:
            settings = load_global_font_settings()
            if settings is None:
                return
            base_font = self._recovery.baseline_app_font()
            if base_font is None:
                self._log("WARN: Saved global font ignored; Krita baseline font is unavailable.")
                return
            font = make_global_font(base_font, settings["family"], settings["point_size"])
            font_qss = build_global_font_qss(settings)
            app.setFont(font)
            self._global_font_settings = settings
            self._global_font_qss = font_qss
            self._log(
                "Saved global font applied: {} {}pt.".format(
                    settings["family"], settings["point_size"]
                )
            )
        except (OSError, ValueError) as error:
            self._log(f"WARN: Saved global font settings ignored: {error}")

    def _apply_global_font(self, family, point_size):
        app = QApplication.instance()
        if app is None:
            raise RuntimeError("Krita's application instance is unavailable.")
        base_font = self._recovery.baseline_app_font()
        if base_font is None:
            raise RuntimeError("Krita's original font has not been captured.")
        font = make_global_font(base_font, family, point_size)
        font_qss = build_global_font_qss({"family": family, "point_size": point_size})
        settings = save_global_font_settings(family, point_size)
        app.setFont(font)
        self._global_font_settings = settings
        self._global_font_qss = font_qss
        self._apply_theme_tokens(app, initial_startup=False, force_qss=True)
        self._log(
            "Global font applied: {} {}pt.".format(
                settings["family"], settings["point_size"]
            )
        )

    def _reset_global_font(self):
        app = QApplication.instance()
        if app is None:
            raise RuntimeError("Krita's application instance is unavailable.")
        if not self._recovery.baseline_app_font():
            raise RuntimeError("Krita's original font has not been captured.")
        reset_global_font_settings()
        self._recovery.restore_baseline_app_font(app)
        self._global_font_settings = None
        self._global_font_qss = ""
        self._apply_theme_tokens(app, initial_startup=False, force_qss=True)
        self._log("Global font reset to Krita's original font.")

    def _open_global_font_settings(self):
        try:
            base_font = self._recovery.baseline_app_font()
            if base_font is None:
                raise RuntimeError("Krita's original font has not been captured.")
            settings = self._global_font_settings
            if settings is None:
                try:
                    settings = load_global_font_settings()
                except ValueError as error:
                    self._log(f"WARN: Invalid saved global font settings: {error}")
            app = QApplication.instance()
            parent = app.activeWindow() if app is not None else None
            dialog = GlobalFontSettingsDialog(
                base_font,
                current_settings=settings,
                on_apply=self._apply_global_font,
                on_reset=self._reset_global_font,
                parent=parent,
            )
            try:
                dialog.exec()
            finally:
                dialog.deleteLater()
        except (OSError, RuntimeError, ValueError) as error:
            self._log(f"ERROR opening global font settings: {error}")
