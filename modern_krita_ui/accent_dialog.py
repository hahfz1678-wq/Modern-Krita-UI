# -*- coding: utf-8 -*-
"""Accent color picker dialog for Modern Krita UI (per native Krita theme)."""

from .qt_compat import (
    QDialog,
    QFrame,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QLabel,
    QPushButton,
    QColorDialog,
    QColor,
    QTimer,
)
from .theme_palette import (
    ACCENT_PRESETS,
    get_active_native_theme_name,
    get_theme_default_accent_hex,
    load_theme_accent_entry,
    save_theme_accent_entry,
)


class ModernKritaAccentDialog(QDialog):
    def __init__(self, parent=None, on_change=None):
        super().__init__(parent)
        self._on_change = on_change
        self.setWindowTitle("Modern Krita UI \u2014 Theme Accent Color")
        self.setMinimumWidth(390)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        self._status_label = QLabel(self)
        self._status_label.setWordWrap(True)
        root.addWidget(self._status_label)

        tname = get_active_native_theme_name()
        def_hex = get_theme_default_accent_hex(tname)

        def_row = QHBoxLayout()
        def_row.setSpacing(8)
        self._def_swatch = QFrame(self)
        self._def_swatch.setFixedSize(20, 20)
        self._def_swatch.setStyleSheet(
            f"background-color: {def_hex}; border: 1px solid #888888; border-radius: 4px;"
        )
        def_row.addWidget(self._def_swatch)

        self._btn_default = QPushButton(f'Default Accent for "{tname}" ({def_hex})', self)
        self._btn_default.clicked.connect(self._choose_default)
        def_row.addWidget(self._btn_default, 1)
        root.addLayout(def_row)

        preset_title = QLabel(f'Or choose a custom accent for "{tname}":', self)
        root.addWidget(preset_title)

        grid = QGridLayout()
        grid.setSpacing(6)
        for idx, (label, hex_code) in enumerate(ACCENT_PRESETS):
            btn = QPushButton(label, self)
            btn.setStyleSheet(
                f"text-align: left; padding: 6px 10px; border-left: 6px solid {hex_code};"
            )
            btn.clicked.connect(lambda _checked=False, c=hex_code: self._choose_preset(c))
            grid.addWidget(btn, idx // 2, idx % 2)
        root.addLayout(grid)

        hint = QLabel(
            "Each native Krita theme stores its own custom accent color.\n"
            "Note: Switching accents is instant (~1s), whereas switching full themes "
            "in Settings -> Themes takes ~20s as Krita reloads all UI components.",
            self,
        )
        hint.setWordWrap(True)
        root.addWidget(hint)

        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(8)
        self._btn_custom = QPushButton("Pick Custom Color...", self)
        self._btn_custom.clicked.connect(self._choose_custom)
        bottom_row.addWidget(self._btn_custom, 1)

        btn_close = QPushButton("Close", self)
        btn_close.clicked.connect(self.accept)
        bottom_row.addWidget(btn_close)
        root.addLayout(bottom_row)

        self._refresh_status()

    def _refresh_status(self):
        tname = get_active_native_theme_name()
        entry = load_theme_accent_entry(tname)
        def_hex = get_theme_default_accent_hex(tname)
        if entry["mode"] == "default":
            self._status_label.setText(
                f"Active Theme: {tname}\nActive Accent: Theme Default ({def_hex})"
            )
        else:
            self._status_label.setText(
                f"Active Theme: {tname}\nActive Accent: Custom ({entry['custom']})"
            )

    def _apply_and_refresh(self):
        self._refresh_status()
        if callable(self._on_change):
            QTimer.singleShot(0, self._on_change)

    def _choose_default(self):
        save_theme_accent_entry("default")
        self._apply_and_refresh()

    def _choose_preset(self, hex_code):
        save_theme_accent_entry("custom", hex_code)
        self._apply_and_refresh()

    def _choose_custom(self):
        entry = load_theme_accent_entry()
        initial = QColor(entry["custom"])
        if not initial.isValid():
            initial = QColor(get_theme_default_accent_hex())
        picked = QColorDialog.getColor(initial, self, "Pick Accent Color")
        if picked.isValid():
            save_theme_accent_entry("custom", picked.name().upper())
            self._apply_and_refresh()


AnimoiaAccentDialog = ModernKritaAccentDialog