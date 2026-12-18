# -*- coding: utf-8 -*-
"""Persistent global font preferences and their settings dialog."""

import json
import os

from .qt_compat import (
    QDialog,
    QFont,
    QFontComboBox,
    QFontDatabase,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)
from .theme_palette import get_plugin_data_dir


_SETTINGS_PATH = get_plugin_data_dir() / "global-font-settings.json"
_MIN_FONT_SIZE = 6
_MAX_FONT_SIZE = 72


def _available_family(family):
    normalized = str(family).strip().lower()
    if not normalized:
        return ""
    families = QFontDatabase().families()
    for available in families:
        if str(available).strip().lower() == normalized:
            return str(available)
    return ""


def validate_global_font_settings(family, point_size):
    if isinstance(point_size, bool) or not isinstance(point_size, int):
        raise ValueError("Font size must be an integer.")
    size = point_size
    if size < _MIN_FONT_SIZE or size > _MAX_FONT_SIZE:
        raise ValueError(
            "Font size must be between {} and {} pt.".format(_MIN_FONT_SIZE, _MAX_FONT_SIZE)
        )
    available = _available_family(family)
    if not available:
        raise ValueError("The selected font family is not installed.")
    return {"family": available, "point_size": size}


def load_global_font_settings():
    try:
        raw = json.loads(_SETTINGS_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    if not isinstance(raw, dict):
        raise ValueError("Saved global font settings are not a JSON object.")
    return validate_global_font_settings(raw.get("family"), raw.get("point_size"))


def save_global_font_settings(family, point_size):
    settings = validate_global_font_settings(family, point_size)
    _SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    temp_path = _SETTINGS_PATH.with_name(_SETTINGS_PATH.name + ".tmp")
    try:
        temp_path.write_text(json.dumps(settings, indent=2), encoding="utf-8")
        os.replace(str(temp_path), str(_SETTINGS_PATH))
    finally:
        try:
            temp_path.unlink()
        except FileNotFoundError:
            pass
    return settings


def reset_global_font_settings():
    try:
        _SETTINGS_PATH.unlink()
    except FileNotFoundError:
        pass


def make_global_font(base_font, family, point_size):
    settings = validate_global_font_settings(family, point_size)
    font = QFont(base_font)
    font.setFamily(settings["family"])
    font.setPointSize(settings["point_size"])
    return font


def build_global_font_qss(settings):
    if settings is None:
        return ""
    validated = validate_global_font_settings(
        settings.get("family"),
        settings.get("point_size"),
    )
    family = validated["family"].replace("\\", "\\\\").replace('"', '\\"')
    family = family.replace("\r", "").replace("\n", "")
    size = validated["point_size"]
    declarations = 'font-family: "{}";\n    font-size: {}pt;'.format(family, size)
    tab_selectors = (
        "QTabBar",
        "QTabBar::tab",
        "QMainWindow > QTabBar",
        "QMainWindow > QTabBar::tab",
        "QDockWidget QTabBar",
        "QDockWidget QTabBar::tab",
        "QWidget#MdiSplitTopBar QTabBar",
        "QWidget#MdiSplitTopBar QTabBar::tab",
        "MdiTabBar",
        "MdiTabBar::tab",
    )
    return (
        "* {{\n    {declarations}\n}}\n\n"
        "{selectors} {{\n    {declarations}\n}}"
    ).format(
        declarations=declarations,
        selectors=",\n".join(tab_selectors),
    )


class GlobalFontSettingsDialog(QDialog):
    def __init__(
        self,
        base_font,
        current_settings=None,
        on_apply=None,
        on_reset=None,
        parent=None,
    ):
        super().__init__(parent)
        self._base_font = QFont(base_font)
        self._on_apply = on_apply
        self._on_reset = on_reset
        self.setWindowTitle("Modern Krita UI - Global Font Settings")
        self.setMinimumWidth(390)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        family_label = QLabel("Font family:", self)
        root.addWidget(family_label)
        self._family = QFontComboBox(self)
        self._family.setCurrentFont(self._base_font)
        root.addWidget(self._family)

        size_label = QLabel("Font size:", self)
        root.addWidget(size_label)
        self._size = QSpinBox(self)
        self._size.setRange(_MIN_FONT_SIZE, _MAX_FONT_SIZE)
        self._size.setSuffix(" pt")
        original_size = self._base_font.pointSize()
        if original_size < _MIN_FONT_SIZE or original_size > _MAX_FONT_SIZE:
            original_size = 10
        self._size.setValue(original_size)
        root.addWidget(self._size)

        self._preview = QLabel("Preview - The quick brown fox jumps over the lazy dog.", self)
        self._preview.setMinimumHeight(52)
        self._preview.setWordWrap(True)
        root.addWidget(self._preview)
        self._status = QLabel(self)
        self._status.setWordWrap(True)
        root.addWidget(self._status)

        buttons = QHBoxLayout()
        self._apply_button = QPushButton("Apply", self)
        self._apply_button.clicked.connect(self._apply)
        buttons.addWidget(self._apply_button)
        self._reset_button = QPushButton("Reset to Krita Default", self)
        self._reset_button.clicked.connect(self._reset)
        buttons.addWidget(self._reset_button)
        close_button = QPushButton("Close", self)
        close_button.clicked.connect(self.accept)
        buttons.addWidget(close_button)
        root.addLayout(buttons)

        self._family.currentFontChanged.connect(self._refresh_preview)
        self._size.valueChanged.connect(self._refresh_preview)
        if current_settings is not None:
            self._family.setCurrentFont(QFont(current_settings["family"]))
            self._size.setValue(current_settings["point_size"])
        self._refresh_preview()

    def _selected_font(self):
        font = QFont(self._base_font)
        font.setFamily(self._family.currentFont().family())
        font.setPointSize(self._size.value())
        return font

    def _refresh_preview(self, value=None):
        font = self._selected_font()
        if isinstance(value, QFont):
            font.setFamily(value.family())
        self._preview.setFont(font)

    def _apply(self):
        try:
            settings = validate_global_font_settings(
                self._family.currentFont().family(),
                self._size.value(),
            )
            if not callable(self._on_apply):
                raise RuntimeError("Global font settings are unavailable.")
            self._on_apply(settings["family"], settings["point_size"])
            self._status.setText("Global font applied and saved.")
        except (OSError, RuntimeError, ValueError) as error:
            self._status.setText("Could not apply global font: {}".format(error))

    def _reset(self):
        try:
            if not callable(self._on_reset):
                raise RuntimeError("Global font reset is unavailable.")
            self._on_reset()
            self._family.setCurrentFont(self._base_font)
            original_size = self._base_font.pointSize()
            if original_size < _MIN_FONT_SIZE or original_size > _MAX_FONT_SIZE:
                original_size = 10
            self._size.setValue(original_size)
            self._status.setText("Krita's original font has been restored.")
        except (OSError, RuntimeError, ValueError) as error:
            self._status.setText("Could not reset global font: {}".format(error))
