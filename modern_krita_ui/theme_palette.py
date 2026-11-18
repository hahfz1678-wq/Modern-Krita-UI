# -*- coding: utf-8 -*-
"""Adaptive UI tokens & palette manager per native Krita theme + custom accents."""

import json
import os
from pathlib import Path

from .qt_compat import QT_MAJOR, QColor, QPalette

DEFAULT_ACCENT_HEX = "#365578"

CURATED_THEME_ACCENTS = {
    "Krita darker": "#365578",
    "Krita dark": "#3B5E85",
    "Krita neutral": "#2A5B8F",
    "Krita bright": "#3D75A8",
    "Krita blender": "#4772B3",
    "Krita dark orange": "#B87314",
    "Breeze Dark": "#3276A8",
    "Breeze Light": "#2E75B6",
    "Breeze High Contrast": "#2B6EA8",
}

ACCENT_PRESETS = [
    ("Slate Blue", "#365578"),
    ("Arctic Cyan", "#2D6A88"),
    ("Sage Emerald", "#2F6B55"),
    ("Warm Amber", "#8A5A2B"),
    ("Dusty Rose", "#7E3F56"),
    ("Muted Violet", "#55487A"),
]


def get_plugin_data_dir():
    """Cross-platform persistent data directory outside plugin source directory."""
    pkg_dir = Path(__file__).resolve().parent
    if pkg_dir.parent.name.lower() == "pykrita":
        return pkg_dir.parent.parent / "modern_krita_ui_data"
    roaming = os.environ.get("APPDATA")
    if roaming:
        return Path(roaming) / "krita" / "modern_krita_ui_data"
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / "krita" / "modern_krita_ui_data"
    return Path.home() / ".local" / "share" / "krita" / "modern_krita_ui_data"


_DATA_DIR = get_plugin_data_dir()
_CONFIG_PATH = _DATA_DIR / "config.json"
_CONFIG_CACHE = None
_SCHEMES_CACHE = None
_NATIVE_THEME_NAME = None
_NATIVE_BASE_COLORS = None
_ACTIVE_UI_TOKENS = None
_LAST_ICON_TINT_KEY = None
_LAST_ICON_DIR = None


def _clamp(val, lo, hi):
    return max(lo, min(hi, val))


def _luma(c):
    q = QColor(c)
    return (0.299 * q.redF()) + (0.587 * q.greenF()) + (0.114 * q.blueF())


def _mix(c1, c2, t):
    q1 = QColor(c1)
    q2 = QColor(c2)
    t = _clamp(t, 0.0, 1.0)
    r = int(round(q1.red() + (q2.red() - q1.red()) * t))
    g = int(round(q1.green() + (q2.green() - q1.green()) * t))
    b = int(round(q1.blue() + (q2.blue() - q1.blue()) * t))
    return QColor(_clamp(r, 0, 255), _clamp(g, 0, 255), _clamp(b, 0, 255))


def _shift_luma(c, delta):
    q = QColor(c)
    if delta >= 0:
        return _mix(q, QColor(255, 255, 255), _clamp(delta, 0.0, 1.0))
    return _mix(q, QColor(0, 0, 0), _clamp(-delta, 0.0, 1.0))


def _parse_rgb(val_str):
    try:
        parts = [int(p.strip()) for p in val_str.split(",")]
        if len(parts) >= 3:
            return QColor(_clamp(parts[0], 0, 255), _clamp(parts[1], 0, 255), _clamp(parts[2], 0, 255))
    except Exception:
        pass
    return None


def find_kritarc_path():
    candidates = []
    local_app = os.environ.get("LOCALAPPDATA")
    roaming_app = os.environ.get("APPDATA")
    if local_app:
        candidates.append(Path(local_app) / "kritarc")
    if roaming_app:
        candidates.append(Path(roaming_app) / "krita" / "kritarc")
    candidates.append(Path.home() / ".config" / "kritarc")
    candidates.append(Path.home() / "Library" / "Preferences" / "kritarc")
    for p in candidates:
        if p.is_file():
            return p
    return None


def read_krita_theme_name():
    rc_path = find_kritarc_path()
    if rc_path is None:
        return ""
    try:
        in_theme = False
        for raw_line in rc_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw_line.strip()
            if line.startswith("[") and line.endswith("]"):
                in_theme = (line.lower() == "[theme]")
                continue
            if in_theme and line.lower().startswith("theme="):
                val = line.split("=", 1)[1].strip()
                if val:
                    return val
    except Exception:
        pass
    return ""


def _scheme_search_dirs():
    dirs = []
    # Windows paths
    for env_key, sub in (
        ("APPDATA", "krita/color-schemes"),
        ("LOCALAPPDATA", "krita/color-schemes"),
        ("ProgramFiles", "Krita (x64)/share/color-schemes"),
        ("ProgramFiles", "Krita/share/color-schemes"),
        ("ProgramFiles(x86)", "Krita/share/color-schemes"),
    ):
        base = os.environ.get(env_key)
        if base:
            p = Path(base) / sub
            if p.is_dir():
                dirs.append(p)

    # Linux / XDG paths
    home = Path.home()
    xdg_data = os.environ.get("XDG_DATA_HOME")
    if xdg_data:
        dirs.append(Path(xdg_data) / "color-schemes")
        dirs.append(Path(xdg_data) / "krita" / "color-schemes")
    dirs.append(home / ".local" / "share" / "color-schemes")
    dirs.append(home / ".local" / "share" / "krita" / "color-schemes")
    dirs.append(Path("/usr/share/color-schemes"))
    dirs.append(Path("/usr/local/share/color-schemes"))

    # macOS paths
    dirs.append(home / "Library" / "Application Support" / "color-schemes")
    dirs.append(home / "Library" / "Application Support" / "krita" / "color-schemes")

    existing = []
    seen = set()
    for d in dirs:
        try:
            if d.is_dir() and str(d) not in seen:
                seen.add(str(d))
                existing.append(d)
        except Exception:
            pass
    return existing


def _load_all_color_schemes():
    global _SCHEMES_CACHE
    if _SCHEMES_CACHE is not None:
        return _SCHEMES_CACHE

    schemes = {}
    for folder in _scheme_search_dirs():
        for file_path in folder.glob("*.colors"):
            try:
                section = ""
                name = file_path.stem
                data = {}
                for raw in file_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                    line = raw.strip()
                    if not line or line.startswith("#"):
                        continue
                    if line.startswith("[") and line.endswith("]"):
                        section = line[1:-1].strip()
                        continue
                    if "=" not in line:
                        continue
                    k, v = [x.strip() for x in line.split("=", 1)]
                    if section == "General" and k == "Name" and v:
                        name = v
                    elif section.startswith("Colors:"):
                        col = _parse_rgb(v)
                        if col is not None:
                            data[(section, k)] = col
                if ("Colors:Window", "BackgroundNormal") in data:
                    schemes[name] = {
                        "name": name,
                        "win_bg": data.get(("Colors:Window", "BackgroundNormal")),
                        "win_alt": data.get(("Colors:Window", "BackgroundAlternate")),
                        "win_fg": data.get(("Colors:Window", "ForegroundNormal")),
                        "win_inactive": data.get(("Colors:Window", "ForegroundInactive")),
                        "view_bg": data.get(("Colors:View", "BackgroundNormal")),
                        "view_alt": data.get(("Colors:View", "BackgroundAlternate")),
                        "view_fg": data.get(("Colors:View", "ForegroundNormal")),
                        "btn_bg": data.get(("Colors:Button", "BackgroundNormal")),
                        "btn_fg": data.get(("Colors:Button", "ForegroundNormal")),
                        "sel_bg": data.get(("Colors:Selection", "BackgroundNormal")),
                        "sel_fg": data.get(("Colors:Selection", "ForegroundNormal")),
                        "tip_bg": data.get(("Colors:Tooltip", "BackgroundNormal")),
                        "tip_fg": data.get(("Colors:Tooltip", "ForegroundNormal")),
                    }
            except Exception:
                continue

    _SCHEMES_CACHE = schemes
    return schemes


def _find_scheme_by_name(theme_name):
    if not theme_name:
        return None, None
    schemes = _load_all_color_schemes()
    if theme_name in schemes:
        return theme_name, schemes[theme_name]
    low = theme_name.strip().lower()
    for name, sc in schemes.items():
        if name.lower() == low:
            return name, sc
    return None, None


def _extract_colors_from_qpalette(pal):
    if QT_MAJOR == 6:
        CG = QPalette.ColorGroup
        CR = QPalette.ColorRole
    else:
        CG = QPalette
        CR = QPalette

    return {
        "win_bg": QColor(pal.color(CG.Active, CR.Window)),
        "win_alt": QColor(pal.color(CG.Active, CR.AlternateBase)),
        "win_fg": QColor(pal.color(CG.Active, CR.WindowText)),
        "win_inactive": QColor(pal.color(CG.Disabled, CR.WindowText)),
        "view_bg": QColor(pal.color(CG.Active, CR.Base)),
        "view_alt": QColor(pal.color(CG.Active, CR.AlternateBase)),
        "view_fg": QColor(pal.color(CG.Active, CR.Text)),
        "btn_bg": QColor(pal.color(CG.Active, CR.Button)),
        "btn_fg": QColor(pal.color(CG.Active, CR.ButtonText)),
        "sel_bg": QColor(pal.color(CG.Active, CR.Highlight)),
        "sel_fg": QColor(pal.color(CG.Active, CR.HighlightedText)),
        "tip_bg": QColor(pal.color(CG.Active, CR.ToolTipBase)),
        "tip_fg": QColor(pal.color(CG.Active, CR.ToolTipText)),
    }


def _match_scheme_from_palette(pal_colors):
    schemes = _load_all_color_schemes()
    w_hex = pal_colors["win_bg"].name().upper()
    v_hex = pal_colors["view_bg"].name().upper()
    b_hex = pal_colors["btn_bg"].name().upper()
    s_hex = pal_colors["sel_bg"].name().upper()

    best_name = None
    best_score = -1
    for name, sc in schemes.items():
        score = 0
        if sc.get("win_bg") and sc["win_bg"].name().upper() == w_hex:
            score += 3
        if sc.get("view_bg") and sc["view_bg"].name().upper() == v_hex:
            score += 3
        if sc.get("btn_bg") and sc["btn_bg"].name().upper() == b_hex:
            score += 2
        if sc.get("sel_bg") and sc["sel_bg"].name().upper() == s_hex:
            score += 2
        if score > best_score:
            best_score = score
            best_name = name

    if best_score >= 6:
        return best_name, schemes[best_name]
    return None, None


def capture_native_theme(theme_name_hint=None, fallback_palette=None, prefer_palette=False):
    global _NATIVE_THEME_NAME, _NATIVE_BASE_COLORS

    if prefer_palette and fallback_palette is not None:
        pal_colors = _extract_colors_from_qpalette(fallback_palette)
        m_name, m_scheme = _match_scheme_from_palette(pal_colors)
        if m_name and m_scheme:
            _NATIVE_THEME_NAME = m_name
            merged = dict(pal_colors)
            for k, v in m_scheme.items():
                if k != "name" and v is not None:
                    merged[k] = v
            _NATIVE_BASE_COLORS = merged
            return _NATIVE_THEME_NAME

    rc_name = theme_name_hint or read_krita_theme_name()
    matched_name, matched_scheme = _find_scheme_by_name(rc_name)

    if matched_name and matched_scheme:
        _NATIVE_THEME_NAME = matched_name
        _NATIVE_BASE_COLORS = dict(matched_scheme)
        return _NATIVE_THEME_NAME

    if fallback_palette is not None:
        pal_colors = _extract_colors_from_qpalette(fallback_palette)
        m_name, m_scheme = _match_scheme_from_palette(pal_colors)
        if m_name and m_scheme:
            _NATIVE_THEME_NAME = m_name
            merged = dict(pal_colors)
            for k, v in m_scheme.items():
                if k != "name" and v is not None:
                    merged[k] = v
            _NATIVE_BASE_COLORS = merged
            return _NATIVE_THEME_NAME
        _NATIVE_THEME_NAME = rc_name or "Custom Theme"
        _NATIVE_BASE_COLORS = pal_colors
        return _NATIVE_THEME_NAME

    _NATIVE_THEME_NAME = rc_name or "Krita darker"
    if _NATIVE_BASE_COLORS is None:
        _NATIVE_BASE_COLORS = {}
    return _NATIVE_THEME_NAME


def get_active_native_theme_name():
    if _NATIVE_THEME_NAME:
        return _NATIVE_THEME_NAME
    return read_krita_theme_name() or "Krita darker"


def _load_full_config():
    global _CONFIG_CACHE
    if _CONFIG_CACHE is not None:
        return _CONFIG_CACHE
    data = {"per_theme": {}}
    try:
        if _CONFIG_PATH.is_file():
            raw = json.loads(_CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("per_theme"), dict):
                data["per_theme"] = raw["per_theme"]
    except Exception:
        pass
    _CONFIG_CACHE = data
    return _CONFIG_CACHE


def _save_full_config(data):
    global _CONFIG_CACHE
    _CONFIG_CACHE = data
    try:
        _CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        _CONFIG_PATH.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception:
        pass


def load_theme_accent_entry(theme_name=None):
    tname = theme_name or get_active_native_theme_name()
    cfg = _load_full_config()
    entry = cfg["per_theme"].get(tname, {})
    mode = entry.get("mode", "default")
    if mode not in ("default", "custom"):
        mode = "default"
    custom = entry.get("custom", "")
    c = QColor(str(custom)) if custom else QColor()
    return {
        "mode": mode,
        "custom": c.name().upper() if c.isValid() else get_theme_default_accent_hex(tname),
    }


def save_theme_accent_entry(mode, custom_hex=None, theme_name=None):
    tname = theme_name or get_active_native_theme_name()
    cfg = _load_full_config()
    cur = load_theme_accent_entry(tname)
    if mode in ("default", "custom"):
        cur["mode"] = mode
    if custom_hex:
        c = QColor(custom_hex)
        if c.isValid():
            cur["custom"] = c.name().upper()
    cfg["per_theme"][tname] = cur
    _save_full_config(cfg)
    return cur


def get_theme_default_accent_hex(theme_name=None):
    tname = theme_name or get_active_native_theme_name()
    if tname in CURATED_THEME_ACCENTS:
        return CURATED_THEME_ACCENTS[tname]
    if _NATIVE_BASE_COLORS and _NATIVE_BASE_COLORS.get("sel_bg"):
        return _derive_accent_from_color(_NATIVE_BASE_COLORS["sel_bg"], is_auto=True)["accent"]
    return DEFAULT_ACCENT_HEX


def _derive_accent_from_color(base_color, is_auto=True):
    c = QColor(base_color)
    if not c.isValid():
        c = QColor(DEFAULT_ACCENT_HEX)

    h, s, l, _ = c.getHslF()
    if h < 0.0:
        h = 212.0 / 360.0
        s = 0.28 if s < 0.05 else s

    if is_auto:
        s_main = _clamp(s, 0.24, 0.72)
        l_main = _clamp(l, 0.30, 0.48)
    else:
        s_main = s
        l_main = _clamp(l, 0.22, 0.56)

    accent = QColor.fromHslF(h, s_main, l_main)
    accent_border = QColor.fromHslF(h, _clamp(s_main * 0.96, 0.16, 0.80), _clamp(l_main + 0.10, 0.34, 0.70))
    accent_link = QColor.fromHslF(h, _clamp(s_main * 0.95, 0.20, 0.85), _clamp(l_main + 0.20, 0.45, 0.76))
    accent_disabled = QColor.fromHslF(h, _clamp(s_main * 0.38, 0.05, 0.35), 0.26)
    text_on_accent = "#FFFFFF" if _luma(accent) < 0.60 else "#14181D"

    return {
        "accent": accent.name().upper(),
        "accent_border": accent_border.name().upper(),
        "accent_link": accent_link.name().upper(),
        "accent_disabled": accent_disabled.name().upper(),
        "text_on_accent": text_on_accent,
    }


def resolve_active_ui_tokens():
    global _ACTIVE_UI_TOKENS
    tname = get_active_native_theme_name()
    entry = load_theme_accent_entry(tname)

    if entry["mode"] == "custom":
        accent_tokens = _derive_accent_from_color(QColor(entry["custom"]), is_auto=False)
    else:
        default_hex = get_theme_default_accent_hex(tname)
        accent_tokens = _derive_accent_from_color(QColor(default_hex), is_auto=False)

    base = _NATIVE_BASE_COLORS or {}
    win_bg = QColor(base.get("win_bg") or "#323232")
    win_alt = QColor(base.get("win_alt") or win_bg)
    view_bg = QColor(base.get("view_bg") or "#1C1C1C")
    view_alt = QColor(base.get("view_alt") or view_bg)
    btn_bg = QColor(base.get("btn_bg") or win_bg)
    btn_fg = QColor(base.get("btn_fg") or base.get("win_fg") or "#EBEBEB")
    win_fg = QColor(base.get("win_fg") or "#EBEBEB")
    view_fg = QColor(base.get("view_fg") or win_fg)
    inactive_fg = QColor(base.get("win_inactive") or "#888888")
    tip_bg = QColor(base.get("tip_bg") or win_bg)
    tip_fg = QColor(base.get("tip_fg") or win_fg)

    dark_text = _luma(win_fg) < 0.50
    dark_view_text = _luma(view_fg) < 0.50

    if not dark_text:
        bg_panel = win_bg
        bg_gap = _shift_luma(win_bg, -0.24)
        bg_chrome = _mix(bg_gap, bg_panel, 0.50)
        bg_view = view_bg
        bg_view_alt = view_alt if view_alt != view_bg else _shift_luma(view_bg, 0.03)
        bg_input = _shift_luma(view_bg, -0.06)
        bg_chk_off = _shift_luma(view_bg, -0.08)
        bg_btn = _mix(btn_bg, bg_panel, 0.35)
        bg_hover = _shift_luma(bg_panel, 0.08)
        bg_pressed = _shift_luma(bg_panel, -0.14)
        border_subtle = _shift_luma(bg_panel, 0.10)
        border_input = _shift_luma(bg_panel, 0.15)
        border_hover = _shift_luma(bg_panel, 0.24)
        scroll_handle = _shift_luma(bg_panel, 0.18)
        scroll_hover = _shift_luma(bg_panel, 0.28)
        slider_groove = _shift_luma(bg_panel, 0.13)
        slider_handle = _mix(win_fg, bg_panel, 0.12)
        slider_handle_border = _shift_luma(bg_panel, 0.25)
        text_bright = QColor("#FFFFFF")
        text_muted = _mix(win_fg, bg_panel, 0.34)
    else:
        bg_panel = win_bg
        bg_gap = _shift_luma(win_bg, -0.09)
        bg_chrome = _mix(bg_gap, bg_panel, 0.55)
        bg_view = view_bg
        bg_view_alt = view_alt if view_alt != view_bg else _shift_luma(view_bg, -0.03)
        bg_input = _shift_luma(view_bg, 0.04) if _luma(view_bg) < 0.96 else QColor("#FFFFFF")
        bg_chk_off = bg_input
        bg_btn = btn_bg
        bg_hover = _shift_luma(bg_panel, -0.11)
        bg_pressed = _shift_luma(bg_panel, -0.18)
        border_subtle = _shift_luma(bg_panel, -0.14)
        border_input = _shift_luma(bg_panel, -0.22)
        border_hover = _shift_luma(bg_panel, -0.34)
        scroll_handle = _shift_luma(bg_panel, -0.24)
        scroll_hover = _shift_luma(bg_panel, -0.36)
        slider_groove = _shift_luma(bg_panel, -0.18)
        slider_handle = _shift_luma(win_fg, 0.10) if not dark_view_text else _mix(win_fg, bg_panel, 0.12)
        slider_handle_border = _shift_luma(bg_panel, -0.36)
        text_bright = QColor("#101215")
        text_muted = _mix(win_fg, bg_panel, 0.30)

    tokens = {
        "theme_name": tname,
        "bg_gap": bg_gap.name().upper(),
        "bg_chrome": bg_chrome.name().upper(),
        "bg_panel": bg_panel.name().upper(),
        "bg_alt": win_alt.name().upper(),
        "bg_view": bg_view.name().upper(),
        "bg_view_alt": bg_view_alt.name().upper(),
        "bg_input": bg_input.name().upper(),
        "bg_chk_off": bg_chk_off.name().upper(),
        "bg_btn": bg_btn.name().upper(),
        "bg_hover": bg_hover.name().upper(),
        "bg_pressed": bg_pressed.name().upper(),
        "bg_tooltip": tip_bg.name().upper(),
        "border_subtle": border_subtle.name().upper(),
        "border_input": border_input.name().upper(),
        "border_hover": border_hover.name().upper(),
        "scroll_handle": scroll_handle.name().upper(),
        "scroll_hover": scroll_hover.name().upper(),
        "slider_groove": slider_groove.name().upper(),
        "slider_handle": slider_handle.name().upper(),
        "slider_handle_border": slider_handle_border.name().upper(),
        "text_main": win_fg.name().upper(),
        "text_btn": btn_fg.name().upper(),
        "text_view": view_fg.name().upper(),
        "text_bright": text_bright.name().upper(),
        "text_muted": text_muted.name().upper(),
        "text_disabled": inactive_fg.name().upper(),
        "text_tooltip": tip_fg.name().upper(),
    }
    tokens.update(accent_tokens)
    _ACTIVE_UI_TOKENS = tokens
    return dict(tokens)


def get_active_ui_tokens():
    if _ACTIVE_UI_TOKENS is not None:
        return dict(_ACTIVE_UI_TOKENS)
    return resolve_active_ui_tokens()


def generate_runtime_icons(icons_dir, tokens):
    """Generate SVG icon copies matched to the active theme palette."""
    global _LAST_ICON_TINT_KEY, _LAST_ICON_DIR
    tint_key = (tokens["text_muted"], tokens["text_on_accent"])
    active_dir = get_plugin_data_dir() / "icons_cache"
    if _LAST_ICON_TINT_KEY == tint_key and _LAST_ICON_DIR is not None and active_dir.is_dir():
        return _LAST_ICON_DIR

    try:
        active_dir.mkdir(parents=True, exist_ok=True)
        for svg_file in icons_dir.glob("*.svg"):
            raw = svg_file.read_text(encoding="utf-8")
            if svg_file.name == "check.svg":
                tinted = raw.replace("#FFFFFF", tokens["text_on_accent"])
            else:
                tinted = raw.replace("#9AA6B5", tokens["text_muted"]).replace("#8C96A4", tokens["text_muted"])
            (active_dir / svg_file.name).write_text(tinted, encoding="utf-8")
        _LAST_ICON_TINT_KEY = tint_key
        _LAST_ICON_DIR = active_dir
        return active_dir
    except Exception:
        return icons_dir


def build_animoia_palette(tokens=None):
    if tokens is None:
        tokens = resolve_active_ui_tokens()

    palette = QPalette()

    if QT_MAJOR == 6:
        ColorGroup = QPalette.ColorGroup
        ColorRole = QPalette.ColorRole
    else:
        ColorGroup = QPalette
        ColorRole = QPalette

    win_bg = QColor(tokens["bg_panel"])
    win_fg = QColor(tokens["text_main"])
    view_bg = QColor(tokens["bg_view"])
    alt_bg = QColor(tokens["bg_view_alt"])
    view_fg = QColor(tokens["text_view"])
    btn_bg = QColor(tokens["bg_btn"])
    btn_fg = QColor(tokens["text_btn"])
    tip_bg = QColor(tokens["bg_tooltip"])
    tip_fg = QColor(tokens["text_tooltip"])
    accent = QColor(tokens["accent"])
    link = QColor(tokens["accent_border"])
    on_accent = QColor(tokens["text_on_accent"])
    accent_disabled = QColor(tokens["accent_disabled"])
    text_disabled = QColor(tokens["text_disabled"])
    border_subtle = QColor(tokens["border_subtle"])
    border_input = QColor(tokens["border_input"])
    bg_gap = QColor(tokens["bg_gap"])

    for group in (ColorGroup.Active, ColorGroup.Inactive):
        palette.setColor(group, ColorRole.Window, win_bg)
        palette.setColor(group, ColorRole.WindowText, win_fg)
        palette.setColor(group, ColorRole.Base, view_bg)
        palette.setColor(group, ColorRole.AlternateBase, alt_bg)
        palette.setColor(group, ColorRole.ToolTipBase, tip_bg)
        palette.setColor(group, ColorRole.ToolTipText, tip_fg)
        palette.setColor(group, ColorRole.Text, view_fg)
        palette.setColor(group, ColorRole.Button, btn_bg)
        palette.setColor(group, ColorRole.ButtonText, btn_fg)
        palette.setColor(group, ColorRole.BrightText, QColor(tokens["text_bright"]))
        palette.setColor(group, ColorRole.Highlight, accent)
        palette.setColor(group, ColorRole.HighlightedText, on_accent)
        palette.setColor(group, ColorRole.Link, link)
        palette.setColor(group, ColorRole.Light, border_input)
        palette.setColor(group, ColorRole.Midlight, border_subtle)
        palette.setColor(group, ColorRole.Mid, border_subtle)
        palette.setColor(group, ColorRole.Dark, bg_gap)
        palette.setColor(group, ColorRole.Shadow, bg_gap)

        if hasattr(ColorRole, "PlaceholderText"):
            palette.setColor(group, ColorRole.PlaceholderText, QColor(tokens["text_muted"]))

    palette.setColor(ColorGroup.Disabled, ColorRole.WindowText, text_disabled)
    palette.setColor(ColorGroup.Disabled, ColorRole.Text, text_disabled)
    palette.setColor(ColorGroup.Disabled, ColorRole.ButtonText, text_disabled)
    palette.setColor(ColorGroup.Disabled, ColorRole.Highlight, accent_disabled)
    palette.setColor(ColorGroup.Disabled, ColorRole.HighlightedText, text_disabled)

    return palette