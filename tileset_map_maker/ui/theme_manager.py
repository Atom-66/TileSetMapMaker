# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""
Centralized Theme Management System for TileSet Map Maker.

Provides a unified token-based architecture for all built-in and user-created
themes, live QSS generation, WCAG contrast checking, safe JSON import/export,
and optional OS light/dark mode synchronization.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import re
import tempfile
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from PyQt6.QtCore import QObject, QPointF, QSettings, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication, QIcon, QImage, QPainter, QPalette, QPixmap, QPolygonF
from PyQt6.QtWidgets import QApplication

logger = logging.getLogger("tileset_map_maker.theme_manager")

THEME_FORMAT_VERSION = 1
MAX_THEME_FILE_BYTES = 256 * 1024  # 256 KiB safety limit

_HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_HEX_SHORT_RE = re.compile(r"^#([0-9a-fA-F]{3})$")
_RGB_RE = re.compile(r"^(?:rgb\s*\(\s*)?(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)?$", re.IGNORECASE)
_RGBA_RE = re.compile(
    r"^rgba\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3}(?:\.\d+)?)\s*\)$"
)

DEFAULT_UI_FONT_SIZE_PT = 10
MIN_UI_FONT_SIZE_PT = 8
MAX_UI_FONT_SIZE_PT = 20

QUICK_ACCENT_PRESETS: List[Tuple[str, str]] = [
    ("Blue", "#3b82f6"),
    ("Emerald", "#10b981"),
    ("Violet", "#8b5cf6"),
    ("Amber", "#f59e0b"),
    ("Rose", "#f43f5e"),
    ("Cyan", "#06b6d4"),
]

# Token metadata grouped by the 11 logical editor categories
THEME_TOKEN_CATEGORIES: List[Tuple[str, str, List[Tuple[str, str]]]] = [
    (
        "general",
        "theme.cat.general",
        [
            ("app_bg", "theme.tok.app_bg"),
            ("workspace_bg", "theme.tok.workspace_bg"),
            ("accent", "theme.tok.accent"),
            ("accent_hover", "theme.tok.accent_hover"),
            ("accent_pressed", "theme.tok.accent_pressed"),
            ("border", "theme.tok.border"),
            ("separator", "theme.tok.separator"),
        ],
    ),
    (
        "panels",
        "theme.cat.panels",
        [
            ("panel_bg", "theme.tok.panel_bg"),
            ("surface_alt", "theme.tok.surface_alt"),
            ("dock_title_bg", "theme.tok.dock_title_bg"),
            ("dock_title_hover", "theme.tok.dock_title_hover"),
            ("tab_bg", "theme.tok.tab_bg"),
            ("tab_hover_bg", "theme.tok.tab_hover_bg"),
            ("tab_active_bg", "theme.tok.tab_active_bg"),
            ("tab_active_text", "theme.tok.tab_active_text"),
        ],
    ),
    (
        "toolbars",
        "theme.cat.toolbars",
        [
            ("toolbar_bg", "theme.tok.toolbar_bg"),
            ("active_tool_bg", "theme.tok.active_tool_bg"),
            ("active_tool_border", "theme.tok.active_tool_border"),
        ],
    ),
    (
        "buttons",
        "theme.cat.buttons",
        [
            ("button_bg", "theme.tok.button_bg"),
            ("button_hover_bg", "theme.tok.button_hover_bg"),
            ("button_pressed_bg", "theme.tok.button_pressed_bg"),
            ("button_disabled_bg", "theme.tok.button_disabled_bg"),
            ("button_border", "theme.tok.button_border"),
        ],
    ),
    (
        "text",
        "theme.cat.text",
        [
            ("text_primary", "theme.tok.text_primary"),
            ("text_secondary", "theme.tok.text_secondary"),
            ("text_disabled", "theme.tok.text_disabled"),
        ],
    ),
    (
        "icons",
        "theme.cat.icons",
        [
            ("icon_normal", "theme.tok.icon_normal"),
            ("icon_normal_secondary", "theme.tok.icon_normal_secondary"),
            ("icon_active", "theme.tok.icon_active"),
            ("icon_active_secondary", "theme.tok.icon_active_secondary"),
            ("icon_disabled", "theme.tok.icon_disabled"),
            ("icon_disabled_secondary", "theme.tok.icon_disabled_secondary"),
        ],
    ),
    (
        "selection",
        "theme.cat.selection",
        [
            ("selection_bg", "theme.tok.selection_bg"),
            ("selection_text", "theme.tok.selection_text"),
            ("selection_border", "theme.tok.selection_border"),
            ("hover_cursor", "theme.tok.hover_cursor"),
            ("drag_drop_indicator", "theme.tok.drag_drop_indicator"),
        ],
    ),
    (
        "map_editor",
        "theme.cat.map_editor",
        [
            ("canvas_bg", "theme.tok.canvas_bg"),
            ("map_grid", "theme.tok.map_grid"),
            ("hud_bg", "theme.tok.hud_bg"),
            ("hud_border", "theme.tok.hud_border"),
            ("hud_text", "theme.tok.hud_text"),
            ("minimap_bg", "theme.tok.minimap_bg"),
            ("minimap_viewport", "theme.tok.minimap_viewport"),
        ],
    ),
    (
        "tileset_preview",
        "theme.cat.tileset_preview",
        [
            ("tileset_grid", "theme.tok.tileset_grid"),
            ("checker_a", "theme.tok.checker_a"),
            ("checker_b", "theme.tok.checker_b"),
        ],
    ),
    (
        "menus_dialogs",
        "theme.cat.menus_dialogs",
        [
            ("menu_bg", "theme.tok.menu_bg"),
            ("menu_border", "theme.tok.menu_border"),
            ("input_bg", "theme.tok.input_bg"),
            ("input_focus_bg", "theme.tok.input_focus_bg"),
            ("tooltip_bg", "theme.tok.tooltip_bg"),
            ("tooltip_text", "theme.tok.tooltip_text"),
        ],
    ),
    (
        "advanced",
        "theme.cat.advanced",
        [
            ("border_strong", "theme.tok.border_strong"),
            ("scrollbar_bg", "theme.tok.scrollbar_bg"),
            ("scrollbar_handle", "theme.tok.scrollbar_handle"),
            ("scrollbar_handle_hover", "theme.tok.scrollbar_handle_hover"),
            ("error", "theme.tok.error"),
            ("warning", "theme.tok.warning"),
            ("success", "theme.tok.success"),
        ],
    ),
]

ALL_TOKEN_KEYS: List[str] = [
    tok_key for _, _, items in THEME_TOKEN_CATEGORIES for tok_key, _ in items
]


def is_valid_color_value(value: Any) -> bool:
    """Validate that a color string is a safe #RRGGBB, #RRGGBBAA, or rgba(...) string."""
    if not isinstance(value, str):
        return False
    val = value.strip()
    if _HEX_RE.match(val):
        return True
    m = _RGBA_RE.match(val)
    if m:
        r, g, b = int(m.group(1)), int(m.group(2)), int(m.group(3))
        a = float(m.group(4))
        return 0 <= r <= 255 and 0 <= g <= 255 and 0 <= b <= 255 and 0 <= a <= 255
    return False


def parse_color(value: str, fallback: str = "#18191d") -> QColor:
    """Parse #RRGGBB, #RRGGBBAA, or rgba(r,g,b,a) into a QColor."""
    val = (value or "").strip()
    m = _RGBA_RE.match(val)
    if m:
        r, g, b = int(m.group(1)), int(m.group(2)), int(m.group(3))
        a_raw = float(m.group(4))
        a = int(round(a_raw * 255)) if a_raw <= 1.0 and "." in m.group(4) else int(round(a_raw))
        return QColor(r, g, b, max(0, min(255, a)))
    c = QColor(val)
    if c.isValid():
        return c
    return QColor(fallback)


def color_to_rgba_tuple(value: str, default_alpha: int = 89) -> Tuple[int, int, int, int]:
    c = parse_color(value)
    return (c.red(), c.green(), c.blue(), c.alpha() if value.strip().startswith("rgba") or len(value.strip()) == 9 else default_alpha)


def _blend(hex_a: str, hex_b: str, t: float) -> str:
    """Linearly blend two colors (t=0 -> a, t=1 -> b) returning #rrggbb."""
    ca = parse_color(hex_a)
    cb = parse_color(hex_b)
    r = int(round(ca.red() + (cb.red() - ca.red()) * t))
    g = int(round(ca.green() + (cb.green() - ca.green()) * t))
    b = int(round(ca.blue() + (cb.blue() - ca.blue()) * t))
    return f"#{max(0, min(255, r)):02x}{max(0, min(255, g)):02x}{max(0, min(255, b)):02x}"


def _relative_luminance(c: QColor) -> float:
    def _lin(v: int) -> float:
        s = v / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    return 0.2126 * _lin(c.red()) + 0.7152 * _lin(c.green()) + 0.0722 * _lin(c.blue())


def contrast_ratio(color_a: str, color_b: str) -> float:
    """Return WCAG 2.1 contrast ratio between two opaque colors (1.0 .. 21.0)."""
    la = _relative_luminance(parse_color(color_a))
    lb = _relative_luminance(parse_color(color_b))
    lighter, darker = max(la, lb), min(la, lb)
    return (lighter + 0.05) / (darker + 0.05)


@dataclass
class ContrastWarning:
    code: str
    ratio: float
    minimum: float
    fg_token: str
    bg_token: str


@dataclass
class ThemeDefinition:
    id: str
    name: str
    tokens: Dict[str, str]
    builtin: bool = False
    builtin_index: Optional[int] = None
    is_light: bool = False
    author: str = ""
    description: str = ""
    base_theme: str = "dark"

    def token(self, key: str, default: str = "#18191d") -> str:
        return self.tokens.get(key, default)

    def copy(self, new_id: Optional[str] = None, new_name: Optional[str] = None, builtin: bool = False) -> "ThemeDefinition":
        return ThemeDefinition(
            id=new_id or self.id,
            name=new_name or self.name,
            tokens=dict(self.tokens),
            builtin=builtin,
            builtin_index=self.builtin_index if builtin else None,
            is_light=self.is_light,
            author=self.author,
            description=self.description,
            base_theme=self.base_theme,
        )

    def to_export_dict(self) -> Dict[str, Any]:
        return {
            "format_version": THEME_FORMAT_VERSION,
            "id": self.id,
            "name": self.name,
            "author": self.author,
            "description": self.description,
            "base_theme": self.base_theme,
            "is_light": self.is_light,
            "tokens": dict(self.tokens),
        }


# ---------------------------------------------------------------------------
# Four Built-in Themes (preserving each theme's authentic palette & identity)
# ---------------------------------------------------------------------------

BUILTIN_DARK_TOKENS: Dict[str, str] = {
    "app_bg": "#121316",
    "workspace_bg": "#121316",
    "panel_bg": "#18191d",
    "surface_alt": "#16171b",
    "toolbar_bg": "#1c1d22",
    "menu_bg": "#1f2026",
    "menu_border": "#32333d",
    "text_primary": "#e4e4e7",
    "text_secondary": "#a1a1aa",
    "text_disabled": "#52525b",
    "accent": "#9be36a",
    "accent_hover": "#b7f38a",
    "accent_pressed": "#2f7d2b",
    "selection_bg": "#2d4a30",
    "selection_text": "#ffffff",
    "selection_border": "#9be36a",
    "border": "#27272f",
    "border_strong": "#3f404d",
    "separator": "#2e2f38",
    "dock_title_bg": "#1e1f26",
    "dock_title_hover": "#272834",
    "tab_bg": "#16171a",
    "tab_hover_bg": "#242530",
    "tab_active_bg": "#1e1f28",
    "tab_active_text": "#ffffff",
    "button_bg": "#272831",
    "button_hover_bg": "#323440",
    "button_pressed_bg": "#2f7d2b",
    "button_disabled_bg": "#1a1a20",
    "button_border": "#373844",
    "active_tool_bg": "#3f8f35",
    "active_tool_border": "#b7f38a",
    "input_bg": "#141518",
    "input_focus_bg": "#18191e",
    "tooltip_bg": "#1f2026",
    "tooltip_text": "#f4f4f5",
    "scrollbar_bg": "#141518",
    "scrollbar_handle": "#2f303b",
    "scrollbar_handle_hover": "#434453",
    "icon_normal": "#d4d4d8",
    "icon_normal_secondary": "#3f404d",
    "icon_active": "#ffffff",
    "icon_active_secondary": "#b7f38a",
    "icon_disabled": "#52525b",
    "icon_disabled_secondary": "#27272a",
    "hover_cursor": "#b7f38a",
    "drag_drop_indicator": "rgba(155, 227, 106, 85)",
    "error": "#ef4444",
    "warning": "#f59e0b",
    "success": "#22c55e",
    "canvas_bg": "#121316",
    "hud_bg": "#18181b",
    "hud_border": "#3f3f46",
    "hud_text": "#e4e4e7",
    "map_grid": "rgba(255, 255, 255, 89)",
    "tileset_grid": "rgba(255, 255, 255, 64)",
    "checker_a": "#222226",
    "checker_b": "#18181c",
    "minimap_bg": "#18181b",
    "minimap_viewport": "#9be36a",
}

BUILTIN_LIGHT_TOKENS: Dict[str, str] = {
    "app_bg": "#e9edf2",
    "workspace_bg": "#dce1e8",
    "panel_bg": "#f8fafc",
    "surface_alt": "#ffffff",
    "toolbar_bg": "#e2e8f0",
    "menu_bg": "#ffffff",
    "menu_border": "#64748b",
    "text_primary": "#1e293b",
    "text_secondary": "#475569",
    "text_disabled": "#6b7280",
    "accent": "#3a8a32",
    "accent_hover": "#2f7d2b",
    "accent_pressed": "#256b26",
    "selection_bg": "#3a8a32",
    "selection_text": "#ffffff",
    "selection_border": "#3a8a32",
    "border": "#94a3b8",
    "border_strong": "#64748b",
    "separator": "#cbd5e1",
    "dock_title_bg": "#e2e8f0",
    "dock_title_hover": "#cbd5e1",
    "tab_bg": "#e2e8f0",
    "tab_hover_bg": "#cbd5e1",
    "tab_active_bg": "#ffffff",
    "tab_active_text": "#2f7d2b",
    "button_bg": "#e2e8f0",
    "button_hover_bg": "#cbd5e1",
    "button_pressed_bg": "#2f7d2b",
    "button_disabled_bg": "#e5e7eb",
    "button_border": "#64748b",
    "active_tool_bg": "#2f7d2b",
    "active_tool_border": "#b7f38a",
    "input_bg": "#ffffff",
    "input_focus_bg": "#ffffff",
    "tooltip_bg": "#0f172a",
    "tooltip_text": "#ffffff",
    "scrollbar_bg": "#e2e8f0",
    "scrollbar_handle": "#94a3b8",
    "scrollbar_handle_hover": "#64748b",
    "icon_normal": "#1e293b",
    "icon_normal_secondary": "#475569",
    "icon_active": "#ffffff",
    "icon_active_secondary": "#2f7d2b",
    "icon_disabled": "#64748b",
    "icon_disabled_secondary": "#e2e8f0",
    "hover_cursor": "#2f7d2b",
    "drag_drop_indicator": "rgba(47, 125, 43, 80)",
    "error": "#dc2626",
    "warning": "#d97706",
    "success": "#16a34a",
    "canvas_bg": "#dce1e8",
    "hud_bg": "#ffffff",
    "hud_border": "#8993a1",
    "hud_text": "#252a33",
    "map_grid": "rgba(47, 125, 43, 65)",
    "tileset_grid": "rgba(30, 41, 59, 64)",
    "checker_a": "#e2e8f0",
    "checker_b": "#f8fafc",
    "minimap_bg": "#e2e8f0",
    "minimap_viewport": "#2f7d2b",
}

BUILTIN_HIGH_CONTRAST_TOKENS: Dict[str, str] = {
    "app_bg": "#000000",
    "workspace_bg": "#000000",
    "panel_bg": "#050505",
    "surface_alt": "#050505",
    "toolbar_bg": "#080808",
    "menu_bg": "#0b0b0b",
    "menu_border": "#555555",
    "text_primary": "#ffffff",
    "text_secondary": "#e6e6e6",
    "text_disabled": "#a3a3a3",
    "accent": "#00e5ff",
    "accent_hover": "#33eeff",
    "accent_pressed": "#0057ff",
    "selection_bg": "#003b4a",
    "selection_text": "#ffffff",
    "selection_border": "#00e5ff",
    "border": "#444444",
    "border_strong": "#777777",
    "separator": "#333333",
    "dock_title_bg": "#0d0d0d",
    "dock_title_hover": "#1c1c1c",
    "tab_bg": "#050505",
    "tab_hover_bg": "#191919",
    "tab_active_bg": "#111111",
    "tab_active_text": "#00e5ff",
    "button_bg": "#141414",
    "button_hover_bg": "#202020",
    "button_pressed_bg": "#0057ff",
    "button_disabled_bg": "#030303",
    "button_border": "#666666",
    "active_tool_bg": "#0057ff",
    "active_tool_border": "#00ffff",
    "input_bg": "#000000",
    "input_focus_bg": "#0a0a0a",
    "tooltip_bg": "#000000",
    "tooltip_text": "#ffffff",
    "scrollbar_bg": "#000000",
    "scrollbar_handle": "#555555",
    "scrollbar_handle_hover": "#888888",
    "icon_normal": "#ffffff",
    "icon_normal_secondary": "#00e5ff",
    "icon_active": "#000000",
    "icon_active_secondary": "#00e5ff",
    "icon_disabled": "#a3a3a3",
    "icon_disabled_secondary": "#1a1a1a",
    "hover_cursor": "#00e5ff",
    "drag_drop_indicator": "rgba(0, 229, 255, 100)",
    "error": "#ff4d4d",
    "warning": "#ffd600",
    "success": "#00e676",
    "canvas_bg": "#000000",
    "hud_bg": "#080808",
    "hud_border": "#00e5ff",
    "hud_text": "#ffffff",
    "map_grid": "rgba(0, 229, 255, 100)",
    "tileset_grid": "rgba(0, 229, 255, 110)",
    "checker_a": "#1a1a1a",
    "checker_b": "#050505",
    "minimap_bg": "#050505",
    "minimap_viewport": "#00e5ff",
}

BUILTIN_FOREST_TOKENS: Dict[str, str] = {
    "app_bg": "#172b22",
    "workspace_bg": "#203326",
    "panel_bg": "#172b22",
    "surface_alt": "#12241c",
    "toolbar_bg": "#60452d",
    "menu_bg": "#1b3529",
    "menu_border": "#b39a60",
    "text_primary": "#eee2c2",
    "text_secondary": "#d8c99f",
    "text_disabled": "#8c8a77",
    "accent": "#b69a57",
    "accent_hover": "#dfc477",
    "accent_pressed": "#806735",
    "selection_bg": "#526638",
    "selection_text": "#fff8df",
    "selection_border": "#dfc477",
    "border": "#8e794b",
    "border_strong": "#b39a60",
    "separator": "#80683f",
    "dock_title_bg": "#60452d",
    "dock_title_hover": "#735437",
    "tab_bg": "#1b3529",
    "tab_hover_bg": "#34543b",
    "tab_active_bg": "#60452d",
    "tab_active_text": "#fff0c8",
    "button_bg": "#294936",
    "button_hover_bg": "#3a6044",
    "button_pressed_bg": "#806735",
    "button_disabled_bg": "#15281f",
    "button_border": "#9a824d",
    "active_tool_bg": "#806735",
    "active_tool_border": "#dfc477",
    "input_bg": "#10231b",
    "input_focus_bg": "#162f24",
    "tooltip_bg": "#10231b",
    "tooltip_text": "#fff0c8",
    "scrollbar_bg": "#10231b",
    "scrollbar_handle": "#80683f",
    "scrollbar_handle_hover": "#b69a57",
    "icon_normal": "#eee2c2",
    "icon_normal_secondary": "#b69a57",
    "icon_active": "#fff8df",
    "icon_active_secondary": "#806735",
    "icon_disabled": "#8c8a77",
    "icon_disabled_secondary": "#294936",
    "hover_cursor": "#dfc477",
    "drag_drop_indicator": "rgba(182, 154, 87, 95)",
    "error": "#e06c58",
    "warning": "#e6b84c",
    "success": "#74b85e",
    "canvas_bg": "#203326",
    "hud_bg": "#12241c",
    "hud_border": "#b69a57",
    "hud_text": "#fff0c8",
    "map_grid": "rgba(214, 188, 112, 75)",
    "tileset_grid": "rgba(214, 188, 112, 75)",
    "checker_a": "#1e382b",
    "checker_b": "#12241c",
    "minimap_bg": "#12241c",
    "minimap_viewport": "#dfc477",
}

BUILTIN_THEMES: List[ThemeDefinition] = [
    ThemeDefinition(
        id="dark",
        name="Modern Dark",
        tokens=BUILTIN_DARK_TOKENS,
        builtin=True,
        builtin_index=0,
        is_light=False,
        author="TileSet Map Maker",
        description="Neutral dark studio theme for long map-editing sessions.",
        base_theme="dark",
    ),
    ThemeDefinition(
        id="light",
        name="Studio Light",
        tokens=BUILTIN_LIGHT_TOKENS,
        builtin=True,
        builtin_index=1,
        is_light=True,
        author="TileSet Map Maker",
        description="High-clarity light studio theme with crisp slate contrast.",
        base_theme="light",
    ),
    ThemeDefinition(
        id="high_contrast",
        name="High Contrast",
        tokens=BUILTIN_HIGH_CONTRAST_TOKENS,
        builtin=True,
        builtin_index=2,
        is_light=False,
        author="TileSet Map Maker",
        description="Pure black surfaces with bright cyan accents for maximum legibility.",
        base_theme="high_contrast",
    ),
    ThemeDefinition(
        id="forest_adventure",
        name="Forest Adventure",
        tokens=BUILTIN_FOREST_TOKENS,
        builtin=True,
        builtin_index=3,
        is_light=False,
        author="TileSet Map Maker",
        description="Warm RPG woodland palette with deep moss, timber, and parchment gold.",
        base_theme="forest_adventure",
    ),
]

BUILTIN_INDEX_TO_ID: Dict[int, str] = {t.builtin_index: t.id for t in BUILTIN_THEMES if t.builtin_index is not None}
BUILTIN_ID_TO_INDEX: Dict[str, int] = {t.id: t.builtin_index for t in BUILTIN_THEMES if t.builtin_index is not None}


def derive_basic_tokens(
    base: ThemeDefinition,
    app_bg: str,
    panel_bg: str,
    text_primary: str,
    accent: str,
) -> Dict[str, str]:
    """
    Derive a cohesive full token dictionary from 4 primary colors (Basic Mode).
    Automatically adapts hover, borders, tabs, inputs, icons, and grid contrast
    depending on whether the chosen panel background is dark or light.
    """
    tokens = dict(base.tokens)
    is_light = _relative_luminance(parse_color(panel_bg)) > 0.45
    fg_opp = "#0f172a" if is_light else "#ffffff"
    bg_opp = "#ffffff" if is_light else "#000000"

    tokens["app_bg"] = app_bg
    tokens["workspace_bg"] = _blend(app_bg, bg_opp, 0.05)
    tokens["panel_bg"] = panel_bg
    tokens["surface_alt"] = _blend(panel_bg, bg_opp, 0.08 if not is_light else 0.35)
    tokens["toolbar_bg"] = _blend(panel_bg, text_primary, 0.05)
    tokens["menu_bg"] = _blend(panel_bg, bg_opp, 0.04 if not is_light else 0.5)
    tokens["border"] = _blend(panel_bg, text_primary, 0.18 if not is_light else 0.28)
    tokens["border_strong"] = _blend(panel_bg, text_primary, 0.32 if not is_light else 0.48)
    tokens["menu_border"] = tokens["border_strong"]
    tokens["separator"] = _blend(panel_bg, text_primary, 0.14 if not is_light else 0.22)

    tokens["text_primary"] = text_primary
    tokens["text_secondary"] = _blend(text_primary, panel_bg, 0.32)
    tokens["text_disabled"] = _blend(text_primary, panel_bg, 0.58)

    tokens["accent"] = accent
    tokens["accent_hover"] = _blend(accent, "#ffffff", 0.18)
    tokens["accent_pressed"] = _blend(accent, "#000000", 0.20)
    tokens["active_tool_bg"] = accent
    tokens["active_tool_border"] = _blend(accent, "#ffffff" if not is_light else "#000000", 0.38)

    tokens["dock_title_bg"] = _blend(panel_bg, text_primary, 0.06)
    tokens["dock_title_hover"] = _blend(panel_bg, text_primary, 0.12)
    tokens["tab_bg"] = _blend(panel_bg, app_bg, 0.45)
    tokens["tab_hover_bg"] = _blend(panel_bg, text_primary, 0.10)
    tokens["tab_active_bg"] = _blend(panel_bg, bg_opp, 0.06 if not is_light else 0.65)
    tokens["tab_active_text"] = accent if is_light else text_primary

    tokens["button_bg"] = _blend(panel_bg, text_primary, 0.08)
    tokens["button_hover_bg"] = _blend(panel_bg, text_primary, 0.16)
    tokens["button_pressed_bg"] = tokens["accent_pressed"]
    tokens["button_disabled_bg"] = _blend(panel_bg, app_bg, 0.35)
    tokens["button_border"] = tokens["border_strong"]

    tokens["input_bg"] = _blend(panel_bg, bg_opp, 0.18 if not is_light else 0.85)
    tokens["input_focus_bg"] = _blend(panel_bg, bg_opp, 0.10 if not is_light else 0.95)
    tokens["tooltip_bg"] = "#0f172a" if is_light else _blend(panel_bg, "#000000", 0.25)
    tokens["tooltip_text"] = "#ffffff" if is_light else text_primary

    tokens["scrollbar_bg"] = _blend(panel_bg, app_bg, 0.5)
    tokens["scrollbar_handle"] = _blend(panel_bg, text_primary, 0.24)
    tokens["scrollbar_handle_hover"] = _blend(panel_bg, text_primary, 0.40)

    # Icon palette with guaranteed contrast
    active_icon_fg = "#ffffff" if contrast_ratio("#ffffff", accent) >= contrast_ratio("#000000", accent) else "#000000"
    tokens["icon_normal"] = text_primary
    tokens["icon_normal_secondary"] = tokens["text_secondary"]
    tokens["icon_active"] = active_icon_fg
    tokens["icon_active_secondary"] = accent
    tokens["icon_disabled"] = tokens["text_disabled"]
    tokens["icon_disabled_secondary"] = tokens["button_bg"]

    sel_bg = accent if is_light else _blend(accent, panel_bg, 0.62)
    sel_txt = "#ffffff" if contrast_ratio("#ffffff", sel_bg) >= contrast_ratio("#000000", sel_bg) else "#000000"
    tokens["selection_bg"] = sel_bg
    tokens["selection_text"] = sel_txt
    tokens["selection_border"] = accent
    tokens["hover_cursor"] = tokens["accent_hover"]
    ac = parse_color(accent)
    tokens["drag_drop_indicator"] = f"rgba({ac.red()}, {ac.green()}, {ac.blue()}, 90)"

    tokens["canvas_bg"] = app_bg
    tokens["hud_bg"] = panel_bg
    tokens["hud_border"] = tokens["border_strong"]
    tokens["hud_text"] = text_primary
    gc = parse_color(fg_opp)
    tokens["map_grid"] = f"rgba({gc.red()}, {gc.green()}, {gc.blue()}, 78)"
    tokens["tileset_grid"] = f"rgba({gc.red()}, {gc.green()}, {gc.blue()}, 64)"
    tokens["checker_a"] = _blend(panel_bg, text_primary, 0.08)
    tokens["checker_b"] = _blend(panel_bg, app_bg, 0.35)
    tokens["minimap_bg"] = tokens["surface_alt"]
    tokens["minimap_viewport"] = tokens["accent_hover"]
    return tokens


def check_theme_contrast(theme: ThemeDefinition) -> List[ContrastWarning]:
    """Run non-blocking WCAG readability & contrast checks on a theme."""
    t = theme.tokens
    checks = [
        ("text_bg", t.get("text_primary", "#fff"), t.get("panel_bg", "#000"), 4.5, "text_primary", "panel_bg"),
        ("text_sec_bg", t.get("text_secondary", "#ccc"), t.get("panel_bg", "#000"), 3.0, "text_secondary", "panel_bg"),
        ("icon_btn", t.get("icon_normal", "#fff"), t.get("button_bg", "#222"), 3.0, "icon_normal", "button_bg"),
        ("active_icon", t.get("icon_active", "#fff"), t.get("active_tool_bg", "#00f"), 3.0, "icon_active", "active_tool_bg"),
        ("selection_text", t.get("selection_text", "#fff"), t.get("selection_bg", "#00f"), 4.5, "selection_text", "selection_bg"),
        ("active_vs_panel", t.get("accent", "#00f"), t.get("panel_bg", "#000"), 2.0, "accent", "panel_bg"),
        ("border_vis", t.get("border_strong", "#555"), t.get("panel_bg", "#000"), 1.3, "border_strong", "panel_bg"),
    ]
    warnings: List[ContrastWarning] = []
    for code, fg, bg, minimum, fg_tok, bg_tok in checks:
        r = contrast_ratio(fg, bg)
        if r < minimum:
            warnings.append(ContrastWarning(code=code, ratio=round(r, 2), minimum=minimum, fg_token=fg_tok, bg_token=bg_tok))
    return warnings


def parse_user_color(text: str) -> Optional[str]:
    """Parse user-entered HEX (#rrggbb, #rgb) or RGB (rgb(r,g,b) / r,g,b) into #rrggbb."""
    if not isinstance(text, str):
        return None
    val = text.strip()
    if not val:
        return None
    if _HEX_RE.match(val):
        return val[:7].lower()
    m_short = _HEX_SHORT_RE.match(val)
    if m_short:
        h = m_short.group(1)
        return f"#{h[0]*2}{h[1]*2}{h[2]*2}".lower()
    m_rgb = _RGB_RE.match(val)
    if m_rgb:
        r, g, b = int(m_rgb.group(1)), int(m_rgb.group(2)), int(m_rgb.group(3))
        if 0 <= r <= 255 and 0 <= g <= 255 and 0 <= b <= 255:
            return f"#{r:02x}{g:02x}{b:02x}"
    return None


def apply_accent_override(theme: ThemeDefinition, accent_hex: str) -> ThemeDefinition:
    """
    Return a non-destructive copy of `theme` with all accent-derived tokens
    recomputed from `accent_hex`, automatically preserving text/icon contrast.
    """
    norm = parse_user_color(accent_hex)
    if not norm:
        return theme
    out = theme.copy(new_id=theme.id, new_name=theme.name, builtin=theme.builtin)
    out.builtin_index = theme.builtin_index
    t = out.tokens
    is_light = out.is_light
    panel_bg = t.get("panel_bg", "#18191d")

    hover = _blend(norm, "#ffffff", 0.18) if not is_light else _blend(norm, "#000000", 0.12)
    pressed = _blend(norm, "#000000", 0.22)
    border_hi = _blend(norm, "#ffffff" if not is_light else "#000000", 0.38)
    icon_on_accent = "#ffffff" if contrast_ratio("#ffffff", norm) >= contrast_ratio("#000000", norm) else "#000000"

    sel_bg = norm if is_light else _blend(norm, panel_bg, 0.55)
    sel_txt = "#ffffff" if contrast_ratio("#ffffff", sel_bg) >= contrast_ratio("#000000", sel_bg) else "#000000"

    ac = parse_color(norm)
    t["accent"] = norm
    t["accent_hover"] = hover
    t["accent_pressed"] = pressed
    t["active_tool_bg"] = norm
    t["active_tool_border"] = border_hi
    t["button_pressed_bg"] = pressed
    t["selection_bg"] = sel_bg
    t["selection_text"] = sel_txt
    t["selection_border"] = norm
    t["icon_active"] = icon_on_accent
    t["icon_active_secondary"] = norm
    t["hover_cursor"] = hover
    t["drag_drop_indicator"] = f"rgba({ac.red()}, {ac.green()}, {ac.blue()}, 90)"
    t["minimap_viewport"] = hover
    if is_light:
        t["tab_active_text"] = norm
    return out


_SPINBOX_ARROW_CACHE: Dict[Tuple[str, str], str] = {}


def _ensure_spinbox_arrow_icon(direction: str, color_value: str) -> str:
    """Render and cache a crisp HiDPI-ready PNG triangle icon for QSpinBox arrows.

    Qt QSS does not render CSS border-triangle hacks (`width: 0; border-*: transparent`),
    which previously produced small solid squares on QSpinBox / QDoubleSpinBox step buttons.
    Using a 24x24 antialiased PNG scales cleanly at 100%-200% DPI and works on all Qt6 builds
    (Linux, Windows, Wayland, X11, PyInstaller) without requiring QtSvg imageformat plugins.
    """
    color = QColor(color_value)
    if not color.isValid():
        color = QColor("#e6edf3")
    rgba_key = f"{color.red():02x}{color.green():02x}{color.blue():02x}{color.alpha():02x}"
    cache_key = (direction, rgba_key)
    cached = _SPINBOX_ARROW_CACHE.get(cache_key)
    if cached and os.path.isfile(cached):
        return cached

    icon_dir = os.path.join(tempfile.gettempdir(), "tmm_qss_icons")
    try:
        os.makedirs(icon_dir, exist_ok=True)
    except OSError:
        return ""

    file_path = os.path.join(icon_dir, f"spin_arrow_{direction}_{rgba_key}.png")
    if not os.path.isfile(file_path):
        img = QImage(24, 24, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        painter = QPainter(img)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        if direction == "up":
            poly = QPolygonF([
                QPointF(12.0, 5.5),
                QPointF(20.5, 17.5),
                QPointF(3.5, 17.5),
            ])
        else:
            poly = QPolygonF([
                QPointF(3.5, 6.5),
                QPointF(20.5, 6.5),
                QPointF(12.0, 18.5),
            ])
        painter.drawPolygon(poly)
        painter.end()
        if not img.save(file_path, "PNG"):
            return ""

    posix_path = file_path.replace("\\", "/")
    _SPINBOX_ARROW_CACHE[cache_key] = posix_path
    return posix_path


_QSS_LRU_CACHE: Dict[Tuple[Any, ...], str] = {}
_QSS_LRU_MAX: int = 32


def build_qss(
    theme: ThemeDefinition,
    font_size_pt: int = DEFAULT_UI_FONT_SIZE_PT,
    *,
    use_palette_accent: bool = False,
) -> str:
    """
    Generate a single, consistent desktop-grade Qt stylesheet from a ThemeDefinition
    and global UI font size (8..20 pt).

    When `use_palette_accent=True`, accent color rules reference Qt palette roles
    (`palette(highlight)`, `palette(link)`, `palette(link-visited)`, `palette(bright-text)`),
    enabling fast accent-only live updates without reparsing the entire QSS stylesheet.
    """
    pt = max(MIN_UI_FONT_SIZE_PT, min(MAX_UI_FONT_SIZE_PT, int(font_size_pt)))
    raw_accent = theme.tokens.get("accent", "#9be36a")
    if use_palette_accent:
        t = dict(theme.tokens)
        t["accent"] = "palette(highlight)"
        t["selection_bg"] = "palette(highlight)"
        t["selection_text"] = "palette(highlighted-text)"
        t["accent_hover"] = "palette(link)"
        t["accent_pressed"] = "palette(link-visited)"
        t["button_pressed_bg"] = "palette(link-visited)"
        t["active_tool_bg"] = "palette(highlight)"
        t["active_tool_border"] = "palette(bright-text)"
        if hasattr(QPalette.ColorRole, "Accent"):
            t["drag_drop_indicator"] = "palette(accent)"
        if theme.is_light:
            t["tab_active_text"] = "palette(highlight)"
    else:
        t = theme.tokens

    cache_key = (theme.id, pt, bool(use_palette_accent), raw_accent if use_palette_accent else "", tuple(sorted(t.items())))
    cached = _QSS_LRU_CACHE.get(cache_key)
    if cached is not None:
        return cached

    btn_border = t["button_border"]
    body_px = max(10, int(round(pt * 1.2)))
    small_px = max(9, body_px - 1)
    pad_v = max(3, int(round((body_px - 8) * 0.6)))
    status_h = max(22, body_px + 10)
    up_arrow_url = _ensure_spinbox_arrow_icon("up", t["text_primary"])
    down_arrow_url = _ensure_spinbox_arrow_icon("down", t["text_primary"])
    up_arrow_disabled_url = _ensure_spinbox_arrow_icon("up", t["text_disabled"])
    down_arrow_disabled_url = _ensure_spinbox_arrow_icon("down", t["text_disabled"])
    up_arrow_pressed_url = _ensure_spinbox_arrow_icon("up", t["icon_active"])
    down_arrow_pressed_url = _ensure_spinbox_arrow_icon("down", t["icon_active"])
    up_arrow_img = f'image: url("{up_arrow_url}");' if up_arrow_url else ""
    down_arrow_img = f'image: url("{down_arrow_url}");' if down_arrow_url else ""
    up_arrow_disabled_img = f'image: url("{up_arrow_disabled_url}");' if up_arrow_disabled_url else ""
    down_arrow_disabled_img = f'image: url("{down_arrow_disabled_url}");' if down_arrow_disabled_url else ""
    up_arrow_pressed_img = f'image: url("{up_arrow_pressed_url}");' if up_arrow_pressed_url else ""
    down_arrow_pressed_img = f'image: url("{down_arrow_pressed_url}");' if down_arrow_pressed_url else ""
    accent_comment = f"/* accent: {raw_accent} */\n" if use_palette_accent else ""
    qss = accent_comment + f"""
QMainWindow {{
    background-color: {t["app_bg"]};
    color: {t["text_primary"]};
}}

QWidget {{
    background-color: {t["panel_bg"]};
    color: {t["text_primary"]};
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    font-size: {body_px}px;
    selection-background-color: {t["selection_bg"]};
    selection-color: {t["selection_text"]};
}}

QWidget:disabled {{
    color: {t["text_disabled"]};
}}

/* Menu Bar & Menus */
QMenuBar {{
    background-color: {t["toolbar_bg"]};
    color: {t["text_primary"]};
    border-bottom: 1px solid {t["border"]};
    padding: 1px 4px;
}}

QMenuBar::item {{
    background-color: transparent;
    color: {t["text_primary"]};
    padding: 4px 9px;
    border-radius: 3px;
}}

QMenuBar::item:selected {{
    background-color: {t["button_hover_bg"]};
    color: {t["text_primary"]};
}}

QMenu {{
    background-color: {t["menu_bg"]};
    color: {t["text_primary"]};
    border: 1px solid {t["menu_border"]};
    border-radius: 4px;
    padding: 3px;
}}

QMenu::item {{
    padding: 5px 24px 5px 10px;
    border-radius: 3px;
}}

QMenu::item:selected {{
    background-color: {t["active_tool_bg"]};
    color: {t["icon_active"]};
}}

QMenu::item:disabled {{
    color: {t["text_disabled"]};
}}

QMenu::separator {{
    height: 1px;
    background-color: {t["separator"]};
    margin: 3px 6px;
}}

/* Toolbars & Tool Buttons */
QToolBar {{
    background-color: {t["toolbar_bg"]};
    color: {t["text_primary"]};
    border-bottom: 1px solid {t["border"]};
    padding: 2px 6px;
    spacing: 4px;
}}

QToolButton {{
    background-color: transparent;
    color: {t["text_primary"]};
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 3px 6px;
    font-weight: 500;
}}

QToolButton:hover {{
    background-color: {t["button_hover_bg"]};
    border: 1px solid {btn_border};
    color: {t["text_primary"]};
}}

QToolButton:pressed {{
    background-color: {t["button_pressed_bg"]};
    border: 1px solid {t["active_tool_border"]};
    color: {t["icon_active"]};
}}

QToolButton:checked {{
    background-color: {t["active_tool_bg"]};
    border: 1px solid {t["active_tool_border"]};
    color: {t["icon_active"]};
}}

QToolButton:checked:hover {{
    background-color: {t["accent_pressed"]};
    border: 1px solid {t["active_tool_border"]};
    color: {t["icon_active"]};
}}

QToolButton:disabled {{
    background-color: transparent;
    color: {t["text_disabled"]};
    border-color: transparent;
}}

QToolButton[collapsibleHeader="true"],
QToolButton[collapsibleHeader="true"]:checked {{
    background-color: transparent;
    color: {t["text_primary"]};
    border: none;
    font-weight: 600;
    font-size: {small_px}px;
    padding: {pad_v}px 4px;
    text-align: left;
}}

QToolButton[collapsibleHeader="true"]:hover,
QToolButton[collapsibleHeader="true"]:checked:hover {{
    background-color: {t["button_hover_bg"]};
    color: {t["text_primary"]};
    border: none;
    border-radius: 3px;
}}

/* Status Bar */
QStatusBar {{
    background-color: {t["toolbar_bg"]};
    border-top: 1px solid {t["border"]};
    color: {t["text_secondary"]};
    font-size: {small_px}px;
    min-height: {status_h}px;
}}

QStatusBar::item {{
    border: none;
}}

QStatusBar QLabel {{
    background: transparent;
    color: {t["text_secondary"]};
    padding: 1px 6px;
}}

QLabel {{
    background: transparent;
    color: {t["text_primary"]};
}}

/* Dock Widgets & Floating Panels */
QDockWidget {{
    color: {t["text_primary"]};
    font-weight: 600;
    border: 1px solid {t["border_strong"]};
    border-radius: 3px;
}}

QDockWidget::title {{
    background-color: {t["dock_title_bg"]};
    border-bottom: 1px solid {t["border"]};
    padding: {pad_v}px 52px {pad_v}px 8px;
    font-size: {small_px}px;
    letter-spacing: 0.3px;
    font-weight: 600;
    color: {t["text_primary"]};
}}

QDockWidget::title:hover {{
    background-color: {t["dock_title_hover"]};
}}

QDockWidget::close-button, QDockWidget::float-button {{
    background-color: {t["button_bg"]};
    border: 1px solid {btn_border};
    border-radius: 3px;
    subcontrol-position: center right;
    subcontrol-origin: padding;
    width: 18px;
    height: 18px;
}}

QDockWidget::close-button:hover, QDockWidget::float-button:hover {{
    background-color: {t["button_hover_bg"]};
    border-color: {t["accent"]};
}}

QDockWidget::close-button:pressed, QDockWidget::float-button:pressed {{
    background-color: {t["active_tool_bg"]};
    border-color: {t["accent_pressed"]};
}}

#CompactToolDockTitleBar {{
    background-color: {t["dock_title_bg"]};
    border-bottom: 1px solid {t["border"]};
}}

#CompactToolDockTitleBar:hover {{
    background-color: {t["dock_title_hover"]};
}}

#CompactToolDockTitleBar QLabel {{
    background-color: transparent;
    color: {t["text_primary"]};
    font-size: {small_px}px;
    font-weight: 600;
    letter-spacing: 0.3px;
}}

#CompactToolDockTitleBar QToolButton {{
    background-color: {t["button_bg"]};
    border: 1px solid {btn_border};
    border-radius: 3px;
    padding: 0px;
}}

#CompactToolDockTitleBar QToolButton:hover {{
    background-color: {t["button_hover_bg"]};
    border-color: {t["accent"]};
}}

#CompactToolDockTitleBar QToolButton:pressed {{
    background-color: {t["active_tool_bg"]};
    border-color: {t["accent_pressed"]};
}}

#ToolPanel QToolButton {{
    background-color: {t["button_bg"]};
    border: 1px solid {btn_border};
    border-radius: 5px;
    padding: 4px;
}}

#ToolPanel QToolButton:hover {{
    background-color: {t["button_hover_bg"]};
    border-color: {t["accent_hover"]};
}}

#ToolPanel QToolButton:pressed {{
    background-color: {t["accent_pressed"]};
    border-color: {t["accent"]};
}}

#ToolPanel QToolButton:checked {{
    background-color: {t["active_tool_bg"]};
    border: 2px solid {t["accent_hover"]};
    color: {t["icon_active"]};
}}

#ToolPanel QToolButton:checked:hover {{
    background-color: {t["accent_pressed"]};
    border-color: {t["selection_text"]};
}}

#ToolPanelSeparator {{
    background-color: {t["border_strong"]};
    border: none;
}}

#ContextToolBar {{
    background-color: {t["toolbar_bg"]};
    border-bottom: 1px solid {t["border"]};
}}

#ContextToolBar QLabel {{
    background-color: transparent;
    color: {t["text_secondary"]};
    font-size: {small_px}px;
}}

#ContextToolBar #ContextToolTitle {{
    background-color: transparent;
    color: {t["text_primary"]};
    font-size: {small_px}px;
    font-weight: 600;
}}

#ContextToolBar #ContextToolSeparator {{
    background-color: {t["separator"]};
    border: none;
}}

#ContextToolBar QToolButton,
#ContextToolBar QPushButton {{
    background-color: {t["button_bg"]};
    color: {t["text_primary"]};
    border: 1px solid {btn_border};
    border-radius: 4px;
    padding: 2px 7px;
    font-size: {small_px}px;
    font-weight: 500;
}}

#ContextToolBar QToolButton:hover,
#ContextToolBar QPushButton:hover {{
    background-color: {t["button_hover_bg"]};
    border: 1px solid {t["accent"]};
    color: {t["text_primary"]};
}}

#ContextToolBar QToolButton:pressed,
#ContextToolBar QPushButton:pressed {{
    background-color: {t["accent_pressed"]};
    border: 1px solid {t["accent"]};
    color: {t["selection_text"]};
}}

#ContextToolBar QToolButton:checked,
#ContextToolBar QPushButton:checked {{
    background-color: {t["active_tool_bg"]};
    border: 1px solid {t["accent_hover"]};
    color: {t["selection_text"]};
}}

#ContextToolBar QToolButton:checked:hover,
#ContextToolBar QPushButton:checked:hover {{
    background-color: {t["accent_pressed"]};
    border: 1px solid {t["selection_text"]};
    color: {t["selection_text"]};
}}

#ContextToolBar QToolButton:disabled,
#ContextToolBar QPushButton:disabled {{
    background-color: {t["app_bg"]};
    color: {t["text_disabled"]};
    border: 1px solid {t["border"]};
}}

#ContextToolBar #ContextOverflowButton {{
    padding: 2px 4px;
}}

#ContextToolBar #ContextOverflowButton::menu-indicator {{
    image: none;
    width: 0px;
}}

#ContextToolBar QComboBox,
#ContextToolBar QSpinBox {{
    background-color: {t["input_bg"]};
    color: {t["text_primary"]};
    border: 1px solid {btn_border};
    border-radius: 4px;
    padding: 1px 6px;
    font-size: {small_px}px;
}}

#ContextToolBar QSpinBox {{
    padding-right: 22px;
}}

#ContextToolBar QComboBox:hover,
#ContextToolBar QSpinBox:hover {{
    border-color: {t["accent"]};
}}

#ContextToolBar QComboBox:focus,
#ContextToolBar QSpinBox:focus {{
    border-color: {t["accent_hover"]};
}}

#ContextToolBar QComboBox:disabled,
#ContextToolBar QSpinBox:disabled {{
    background-color: {t["app_bg"]};
    color: {t["text_disabled"]};
    border-color: {t["border"]};
}}

#ContextToolBar QSlider::groove:horizontal {{
    background-color: {t["border_strong"]};
    height: 4px;
    border-radius: 2px;
}}

#ContextToolBar QSlider::handle:horizontal {{
    background-color: {t["accent"]};
    border: 1px solid {t["accent_hover"]};
    width: 12px;
    height: 12px;
    margin: -4px 0;
    border-radius: 6px;
}}

QDockWidget::close-button {{ right: 4px; }}
QDockWidget::float-button {{ right: 26px; }}

/* Drag & Drop / Docking Preview */
QRubberBand {{
    background-color: {t["drag_drop_indicator"]};
    border: 2px solid {t["accent"]};
    border-radius: 3px;
}}

/* Main Window & Splitter Handles */
QMainWindow::separator, QSplitter::handle {{
    background-color: {t["separator"]};
    width: 4px;
    height: 4px;
}}

QMainWindow::separator:hover, QSplitter::handle:hover {{
    background-color: {t["accent"]};
}}

QMainWindow::separator:pressed, QSplitter::handle:pressed {{
    background-color: {t["accent_pressed"]};
}}

/* Docked Tab Bars */
QMainWindow > QTabBar, QDockWidget QTabBar {{
    background-color: {t["app_bg"]};
    border-bottom: 1px solid {t["border"]};
    padding-top: 2px;
}}

QMainWindow > QTabBar::tab, QDockWidget QTabBar::tab {{
    background-color: {t["tab_bg"]};
    border: 1px solid {t["border"]};
    border-bottom: 2px solid transparent;
    padding: {pad_v}px 7px;
    margin-right: 1px;
    font-size: {small_px}px;
    font-weight: 500;
    color: {t["text_secondary"]};
    border-top-left-radius: 3px;
    border-top-right-radius: 3px;
}}

QMainWindow > QTabBar::tab:hover, QDockWidget QTabBar::tab:hover {{
    background-color: {t["tab_hover_bg"]};
    color: {t["text_primary"]};
}}

QMainWindow > QTabBar::tab:selected, QDockWidget QTabBar::tab:selected {{
    background-color: {t["tab_active_bg"]};
    color: {t["tab_active_text"]};
    font-weight: 600;
    border-bottom: 2px solid {t["accent"]};
}}

/* Standard Tabs */
QTabWidget::pane {{
    border: 1px solid {t["border_strong"]};
    background-color: {t["panel_bg"]};
    border-radius: 3px;
}}

QTabBar::tab {{
    background-color: {t["tab_bg"]};
    border: 1px solid {t["border"]};
    border-bottom: none;
    padding: 5px 12px;
    margin-right: 2px;
    border-top-left-radius: 3px;
    border-top-right-radius: 3px;
    color: {t["text_secondary"]};
}}

QTabBar::tab:hover {{
    background-color: {t["tab_hover_bg"]};
    color: {t["text_primary"]};
}}

QTabBar::tab:selected {{
    background-color: {t["tab_active_bg"]};
    color: {t["tab_active_text"]};
    border-color: {t["accent"]};
    font-weight: 600;
}}

/* Push Buttons */
QPushButton {{
    background-color: {t["button_bg"]};
    color: {t["text_primary"]};
    border: 1px solid {btn_border};
    border-radius: 4px;
    padding: 5px 12px;
    font-weight: 500;
}}

QPushButton:hover {{
    background-color: {t["button_hover_bg"]};
    border-color: {t["accent"]};
    color: {t["text_primary"]};
}}

QPushButton:pressed {{
    background-color: {t["button_pressed_bg"]};
    border-color: {t["accent_pressed"]};
    color: {t["icon_active"]};
}}

QPushButton:disabled {{
    background-color: {t["button_disabled_bg"]};
    color: {t["text_disabled"]};
    border-color: {t["border"]};
}}

QPushButton.primary {{
    background-color: {t["active_tool_bg"]};
    color: {t["selection_text"]};
    border: 1px solid {t["accent_pressed"]};
}}

QPushButton.primary:hover {{
    background-color: {t["accent_pressed"]};
    border-color: {t["accent_hover"]};
}}

/* Inputs */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTextEdit, QPlainTextEdit {{
    background-color: {t["input_bg"]};
    border: 1px solid {btn_border};
    border-radius: 4px;
    padding: 4px 8px;
    color: {t["text_primary"]};
    selection-background-color: {t["selection_bg"]};
    selection-color: {t["selection_text"]};
}}

QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus,
QTextEdit:focus, QPlainTextEdit:focus {{
    border: 1px solid {t["accent"]};
    background-color: {t["input_focus_bg"]};
}}

/* Unified cross-platform QSpinBox / QDoubleSpinBox step buttons (Windows 11 + Linux) */
QSpinBox, QDoubleSpinBox {{
    padding: 2px 22px 2px 6px;
}}

QSpinBox::up-button, QDoubleSpinBox::up-button {{
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 18px;
    border-left: 1px solid {btn_border};
    border-bottom: 1px solid {btn_border};
    border-top-right-radius: 3px;
    background-color: {t["button_bg"]};
}}

QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 18px;
    border-left: 1px solid {btn_border};
    border-bottom-right-radius: 3px;
    background-color: {t["button_bg"]};
}}

QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{
    background-color: {t["button_hover_bg"]};
}}

QSpinBox::up-button:pressed, QDoubleSpinBox::up-button:pressed,
QSpinBox::down-button:pressed, QDoubleSpinBox::down-button:pressed {{
    background-color: {t["active_tool_bg"]};
}}

QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
    {up_arrow_img}
    width: 9px;
    height: 9px;
    border: none;
    background: transparent;
}}

QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
    {down_arrow_img}
    width: 9px;
    height: 9px;
    border: none;
    background: transparent;
}}

QSpinBox::up-arrow:disabled, QDoubleSpinBox::up-arrow:disabled {{
    {up_arrow_disabled_img}
}}

QSpinBox::down-arrow:disabled, QDoubleSpinBox::down-arrow:disabled {{
    {down_arrow_disabled_img}
}}

QSpinBox::up-arrow:pressed, QDoubleSpinBox::up-arrow:pressed {{
    {up_arrow_pressed_img}
}}

QSpinBox::down-arrow:pressed, QDoubleSpinBox::down-arrow:pressed {{
    {down_arrow_pressed_img}
}}

QComboBox QAbstractItemView {{
    background-color: {t["menu_bg"]};
    color: {t["text_primary"]};
    border: 1px solid {t["menu_border"]};
    selection-background-color: {t["active_tool_bg"]};
    selection-color: {t["icon_active"]};
}}

/* Group Boxes */
QGroupBox {{
    border: 1px solid {t["border"]};
    border-radius: 4px;
    margin-top: 8px;
    padding-top: 6px;
    font-weight: 600;
    color: {t["text_secondary"]};
}}

QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 8px;
    padding: 0 4px;
    color: {t["text_secondary"]};
}}

/* Trees, Lists, Tables */
QTreeWidget, QListWidget, QTableView, QTableWidget {{
    background-color: {t["surface_alt"]};
    color: {t["text_primary"]};
    border: 1px solid {btn_border};
    border-radius: 4px;
    padding: 2px;
    outline: none;
    selection-background-color: {t["selection_bg"]};
    selection-color: {t["selection_text"]};
}}

QTreeWidget::item, QListWidget::item, QTableWidget::item {{
    padding: 4px 6px;
    border-radius: 3px;
}}

QTreeWidget::item:hover, QListWidget::item:hover, QTableWidget::item:hover {{
    background-color: {t["button_hover_bg"]};
    color: {t["text_primary"]};
}}

QTreeWidget::item:selected, QListWidget::item:selected, QTableWidget::item:selected {{
    background-color: {t["selection_bg"]};
    color: {t["selection_text"]};
}}

QHeaderView::section {{
    background-color: {t["dock_title_bg"]};
    color: {t["text_secondary"]};
    border: 1px solid {t["border"]};
    padding: 4px 6px;
    font-weight: 600;
}}

/* Checkboxes & Radio */
QCheckBox, QRadioButton {{
    color: {t["text_primary"]};
    spacing: 6px;
}}

/* Scrollbars */
QScrollBar:vertical {{
    background-color: {t["scrollbar_bg"]};
    width: 10px;
    margin: 0;
}}

QScrollBar::handle:vertical {{
    background-color: {t["scrollbar_handle"]};
    border-radius: 4px;
    min-height: 24px;
    margin: 1px;
}}

QScrollBar::handle:vertical:hover {{
    background-color: {t["scrollbar_handle_hover"]};
}}

QScrollBar:horizontal {{
    background-color: {t["scrollbar_bg"]};
    height: 10px;
    margin: 0;
}}

QScrollBar::handle:horizontal {{
    background-color: {t["scrollbar_handle"]};
    border-radius: 4px;
    min-width: 24px;
    margin: 1px;
}}

QScrollBar::handle:horizontal:hover {{
    background-color: {t["scrollbar_handle_hover"]};
}}

QScrollBar::add-line, QScrollBar::sub-line {{
    width: 0;
    height: 0;
}}

/* Sliders */
QSlider::groove:horizontal {{
    height: 5px;
    background-color: {t["separator"]};
    border-radius: 2px;
}}

QSlider::sub-page:horizontal {{
    background-color: {t["accent"]};
    border-radius: 2px;
}}

QSlider::handle:horizontal {{
    background-color: {t["text_primary"]};
    border: 2px solid {t["accent"]};
    width: 12px;
    margin: -4px 0;
    border-radius: 6px;
}}

/* Informational & muted labels (theme-token driven) */
QLabel[infoText="true"] {{
    background: transparent;
    color: {t["text_secondary"]};
    font-size: {small_px}px;
}}

QLabel[sectionLabel="true"] {{
    background: transparent;
    color: {t["text_secondary"]};
    font-weight: 600;
}}

QLabel[emptyHint="true"] {{
    background: transparent;
    color: {t["text_secondary"]};
    font-size: {small_px}px;
    padding: 12px;
}}

/* Progress bars use the theme success token */
QProgressBar {{
    border: 1px solid {t["border_strong"]};
    border-radius: 4px;
    background-color: {t["surface_alt"]};
    color: {t["text_primary"]};
    text-align: center;
    font-size: {small_px}px;
    min-height: 16px;
}}

QProgressBar::chunk {{
    background-color: {t["success"]};
    border-radius: 3px;
}}

/* Layers panel controls */
#LayerPanel QLabel[layerInfo="true"] {{
    background: transparent;
    color: {t["text_secondary"]};
    font-size: {small_px}px;
}}

#LayerPanel QComboBox {{
    background-color: {t["input_bg"]};
    color: {t["text_primary"]};
    border: 1px solid {t["button_border"]};
    border-radius: 3px;
    padding: 1px 4px;
    font-size: {small_px}px;
}}

#LayerPanel QComboBox::drop-down {{
    border: none;
}}

#LayerPanel QToolButton {{
    background-color: {t["button_bg"]};
    color: {t["text_primary"]};
    border: 1px solid {t["button_border"]};
    border-radius: 4px;
    padding: 4px 7px;
    font-size: {body_px}px;
    font-weight: 500;
}}

#LayerPanel QToolButton:hover {{
    background-color: {t["accent"]};
    color: {t["icon_active"]};
    border-color: {t["accent_hover"]};
}}

#LayerPanel QToolButton:pressed {{
    background-color: {t["accent_pressed"]};
    color: {t["icon_active"]};
    border-color: {t["accent"]};
}}

#LayerPanel QToolButton:disabled {{
    background-color: {t["button_disabled_bg"]};
    color: {t["text_disabled"]};
    border-color: {t["border"]};
}}

/* Update toast notification */
#UpdateToastWidget {{
    background-color: {t["panel_bg"]};
    color: {t["text_primary"]};
    border: 1px solid {t["border_strong"]};
    border-radius: 8px;
}}

#UpdateToastWidget QLabel {{
    background: transparent;
    color: {t["text_primary"]};
    border: none;
}}

#UpdateToastWidget QLabel#UpdateToastTitle {{
    font-weight: 600;
}}

#UpdateToastWidget QLabel#UpdateToastDetail {{
    color: {t["text_secondary"]};
    font-size: {small_px}px;
}}

#UpdateToastWidget QLabel[successBadge="true"] {{
    background-color: {t["success"]};
    border-radius: 10px;
    padding: 2px;
}}

/* Tooltips */
QToolTip {{
    background-color: {t["tooltip_bg"]};
    color: {t["tooltip_text"]};
    border: 1px solid {t["menu_border"]};
    border-radius: 3px;
    padding: 4px 7px;
    font-size: {small_px}px;
}}
"""
    if len(_QSS_LRU_CACHE) >= _QSS_LRU_MAX:
        _QSS_LRU_CACHE.pop(next(iter(_QSS_LRU_CACHE)))
    _QSS_LRU_CACHE[cache_key] = qss
    return qss


_THUMBNAIL_LRU_CACHE: Dict[Tuple[Any, ...], QPixmap] = {}
_THUMBNAIL_LRU_MAX: int = 64


def render_theme_thumbnail(theme: ThemeDefinition, width: int = 84, height: int = 52) -> QPixmap:
    """Render a crisp miniature UI preview pixmap of a theme for the Theme Manager (LRU-cached)."""
    t = theme.tokens
    cache_key = (
        theme.id,
        width,
        height,
        t["app_bg"],
        t["toolbar_bg"],
        t["panel_bg"],
        t["active_tool_bg"],
        t["canvas_bg"],
        t["selection_border"],
        t["text_primary"],
        t["selection_bg"],
    )
    cached = _THUMBNAIL_LRU_CACHE.get(cache_key)
    if cached is not None:
        return cached
    pm = QPixmap(width, height)
    p = QPainter(pm)
    p.fillRect(0, 0, width, height, parse_color(t["app_bg"]))
    # Top toolbar
    p.fillRect(1, 1, width - 2, 9, parse_color(t["toolbar_bg"]))
    # Left panel
    p.fillRect(1, 11, 20, height - 18, parse_color(t["panel_bg"]))
    # Active tool accent block
    p.fillRect(3, 13, 16, 6, parse_color(t["active_tool_bg"]))
    # Center canvas
    p.fillRect(22, 11, width - 44, height - 18, parse_color(t["canvas_bg"]))
    # Subtle grid cross inside canvas
    p.setPen(parse_color(t["map_grid"]))
    cx = 22 + (width - 44) // 2
    cy = 11 + (height - 18) // 2
    p.drawLine(cx, 12, cx, height - 8)
    p.drawLine(23, cy, width - 23, cy)
    # Selection box on canvas
    p.setPen(parse_color(t["selection_border"]))
    p.drawRect(27, 16, 14, 12)
    # Right panel
    p.fillRect(width - 21, 11, 20, height - 18, parse_color(t["panel_bg"]))
    p.fillRect(width - 21, 11, 20, 6, parse_color(t["dock_title_bg"]))
    # Text lines inside right panel
    p.fillRect(width - 19, 20, 14, 2, parse_color(t["text_primary"]))
    p.fillRect(width - 19, 24, 11, 2, parse_color(t["text_secondary"]))
    p.fillRect(width - 19, 28, 15, 3, parse_color(t["selection_bg"]))
    # Status bar
    p.fillRect(1, height - 6, width - 2, 5, parse_color(t["toolbar_bg"]))
    # Outer border
    p.setPen(parse_color(t["border_strong"]))
    p.drawRect(0, 0, width - 1, height - 1)
    p.end()
    if len(_THUMBNAIL_LRU_CACHE) >= _THUMBNAIL_LRU_MAX:
        _THUMBNAIL_LRU_CACHE.pop(next(iter(_THUMBNAIL_LRU_CACHE)))
    _THUMBNAIL_LRU_CACHE[cache_key] = pm
    return pm


class ThemeManager(QObject):
    """Central manager for built-in themes, custom user themes, persistence, and OS sync."""

    theme_changed = pyqtSignal(object)  # emits ThemeDefinition
    themes_list_changed = pyqtSignal()

    def __init__(self, storage_path: Optional[str] = None, parent: Optional[QObject] = None):
        super().__init__(parent)
        self.storage_path = storage_path or os.path.expanduser("~/.tileset_map_maker_themes.json")
        self._builtins: Dict[str, ThemeDefinition] = {t.id: t.copy(builtin=True) for t in BUILTIN_THEMES}
        self._custom: Dict[str, ThemeDefinition] = {}
        self._active_theme_id: str = "dark"
        self._live_preview_theme: Optional[ThemeDefinition] = None
        self._system_follow: bool = False
        self._system_light_id: str = "light"
        self._system_dark_id: str = "dark"
        self._accent_mode: str = "theme"  # "theme" | "custom"
        self._custom_accent: str = "#9be36a"
        self._ui_font_size: int = DEFAULT_UI_FONT_SIZE_PT
        self._os_listener_connected: bool = False
        self._qss_cache: Dict[str, str] = {}

        self.load_custom_themes()
        self._load_settings()
        self.connect_system_color_scheme_listener()

    # ------------------------------------------------------------------
    # Accessors
    # ------------------------------------------------------------------
    def all_themes(self) -> List[ThemeDefinition]:
        return [self._builtins[t.id] for t in BUILTIN_THEMES] + list(self._custom.values())

    def builtin_themes(self) -> List[ThemeDefinition]:
        return [self._builtins[t.id] for t in BUILTIN_THEMES]

    def custom_themes(self) -> List[ThemeDefinition]:
        return list(self._custom.values())

    def get_theme(self, theme_id: str) -> Optional[ThemeDefinition]:
        if theme_id in self._builtins:
            return self._builtins[theme_id]
        return self._custom.get(theme_id)

    def get_theme_by_index(self, index: int) -> ThemeDefinition:
        tid = BUILTIN_INDEX_TO_ID.get(index, "dark")
        return self._builtins[tid]

    def get_base_active_theme(self) -> ThemeDefinition:
        if self._live_preview_theme is not None:
            return self._live_preview_theme
        if self._system_follow:
            target_id = self._system_dark_id if self.detect_system_dark_mode() else self._system_light_id
            found = self.get_theme(target_id)
            if found is not None:
                return found
        return self.get_theme(self._active_theme_id) or self._builtins["dark"]

    def get_active_theme(self) -> ThemeDefinition:
        base = self.get_base_active_theme()
        if self._live_preview_theme is None and self._accent_mode == "custom":
            return apply_accent_override(base, self._custom_accent)
        return base

    def get_accent_mode(self) -> str:
        return self._accent_mode

    def get_custom_accent(self) -> str:
        return self._custom_accent

    def get_ui_font_size(self) -> int:
        return self._ui_font_size

    def _effective_visual_key(self) -> Tuple[Any, ...]:
        active = self.get_active_theme()
        return (active.id, self._ui_font_size, tuple(sorted(active.tokens.items())))

    def set_accent_override(
        self,
        mode: str,
        color_hex: Optional[str] = None,
        persist: bool = True,
    ) -> ThemeDefinition:
        before_key = self._effective_visual_key()
        self._accent_mode = "custom" if mode == "custom" else "theme"
        if color_hex is not None:
            parsed = parse_user_color(color_hex)
            if parsed:
                self._custom_accent = parsed
        if persist:
            self._save_settings()
        active = self.get_active_theme()
        if self._effective_visual_key() != before_key:
            self._apply_to_app(active)
            self.theme_changed.emit(active)
        return active

    def set_ui_font_size(self, size_pt: int, persist: bool = True) -> int:
        before_key = self._effective_visual_key()
        clamped = max(MIN_UI_FONT_SIZE_PT, min(MAX_UI_FONT_SIZE_PT, int(size_pt)))
        self._ui_font_size = clamped
        if persist:
            self._save_settings()
        if self._effective_visual_key() != before_key:
            active = self.get_active_theme()
            self._apply_to_app(active)
            self.theme_changed.emit(active)
        return clamped

    def apply_appearance_settings(
        self,
        *,
        active_theme_id: Optional[str] = None,
        system_follow: Optional[bool] = None,
        system_light_id: Optional[str] = None,
        system_dark_id: Optional[str] = None,
        accent_mode: Optional[str] = None,
        custom_accent: Optional[str] = None,
        ui_font_size: Optional[int] = None,
        persist: bool = True,
    ) -> bool:
        """Atomically update multiple appearance properties with at most ONE stylesheet rebuild."""
        before_state = self.snapshot_state()
        before_key = self._effective_visual_key()
        self._live_preview_theme = None

        if system_follow is not None:
            self._system_follow = bool(system_follow)
        if system_light_id and self.get_theme(system_light_id):
            self._system_light_id = system_light_id
        if system_dark_id and self.get_theme(system_dark_id):
            self._system_dark_id = system_dark_id
        if accent_mode is not None:
            self._accent_mode = "custom" if accent_mode == "custom" else "theme"
        if custom_accent is not None:
            parsed = parse_user_color(custom_accent)
            if parsed:
                self._custom_accent = parsed
        if ui_font_size is not None:
            self._ui_font_size = max(
                MIN_UI_FONT_SIZE_PT, min(MAX_UI_FONT_SIZE_PT, int(ui_font_size))
            )
        if active_theme_id and self.get_theme(active_theme_id):
            self._active_theme_id = active_theme_id

        state_changed = self.snapshot_state() != before_state
        if persist:
            self._save_settings()

        visual_changed = self._effective_visual_key() != before_key
        if visual_changed:
            active = self.get_active_theme()
            self._apply_to_app(active)
            self.theme_changed.emit(active)
        return state_changed or visual_changed

    def snapshot_state(self) -> Dict[str, Any]:
        return {
            "active_theme_id": self._active_theme_id,
            "system_follow": self._system_follow,
            "system_light_id": self._system_light_id,
            "system_dark_id": self._system_dark_id,
            "accent_mode": self._accent_mode,
            "custom_accent": self._custom_accent,
            "ui_font_size": self._ui_font_size,
        }

    def restore_state(self, state: Dict[str, Any], persist: bool = False) -> ThemeDefinition:
        before_key = self._effective_visual_key()
        had_preview = self._live_preview_theme is not None
        self._live_preview_theme = None
        tid = state.get("active_theme_id", "dark")
        if self.get_theme(tid):
            self._active_theme_id = tid
        self._system_follow = bool(state.get("system_follow", False))
        if self.get_theme(state.get("system_light_id", "")):
            self._system_light_id = state["system_light_id"]
        if self.get_theme(state.get("system_dark_id", "")):
            self._system_dark_id = state["system_dark_id"]
        self._accent_mode = "custom" if state.get("accent_mode") == "custom" else "theme"
        parsed = parse_user_color(str(state.get("custom_accent", "#9be36a")))
        if parsed:
            self._custom_accent = parsed
        self._ui_font_size = max(
            MIN_UI_FONT_SIZE_PT,
            min(MAX_UI_FONT_SIZE_PT, int(state.get("ui_font_size", DEFAULT_UI_FONT_SIZE_PT))),
        )
        if persist:
            self._save_settings()
        active = self.get_active_theme()
        if had_preview or self._effective_visual_key() != before_key:
            self._apply_to_app(active)
            self.theme_changed.emit(active)
        return active

    def get_active_theme_id(self) -> str:
        return self.get_active_theme().id

    def get_active_builtin_index(self) -> int:
        active = self.get_active_theme()
        if active.builtin_index is not None:
            return active.builtin_index
        return BUILTIN_ID_TO_INDEX.get(active.base_theme, 0)

    def get_qss(self, theme: Optional[ThemeDefinition] = None) -> str:
        t = theme or self.get_active_theme()
        if t.builtin and t.id in self._qss_cache and self._live_preview_theme is None:
            return self._qss_cache[t.id]
        qss = build_qss(t)
        if t.builtin and self._live_preview_theme is None:
            self._qss_cache[t.id] = qss
        return qss

    def get_canvas_colors(self, theme: Optional[ThemeDefinition] = None) -> Dict[str, Any]:
        t = (theme or self.get_active_theme()).tokens
        return {
            "background": t["canvas_bg"],
            "hud_background": t["hud_bg"],
            "hud_border": t["hud_border"],
            "hud_text": t["hud_text"],
            "grid": color_to_rgba_tuple(t["map_grid"], 89),
            "tileset_grid": color_to_rgba_tuple(t["tileset_grid"], 64),
            "accent": t["accent"],
            "accent_hover": t["accent_hover"],
            "accent_pressed": t["accent_pressed"],
            "selection_border": t["selection_border"],
            "canvas_border": t["selection_border"],
            "checker_a": t["checker_a"],
            "checker_b": t["checker_b"],
            "minimap_bg": t["minimap_bg"],
            "minimap_viewport": t["minimap_viewport"],
        }

    def get_icon_palette_for(self, theme: ThemeDefinition, mode: Any, state: Any) -> Tuple[str, str]:
        t = theme.tokens
        active = mode in (QIcon.Mode.Active, QIcon.Mode.Selected) or state == QIcon.State.On
        if active:
            return (t["icon_active"], t["icon_active_secondary"])
        if mode == QIcon.Mode.Normal:
            return (t["icon_normal"], t["icon_normal_secondary"])
        return (t["icon_disabled"], t["icon_disabled_secondary"])

    # ------------------------------------------------------------------
    # Activation & Live Preview
    # ------------------------------------------------------------------
    def set_active_theme(self, theme_id: str, persist: bool = True) -> ThemeDefinition:
        before_key = self._effective_visual_key()
        had_preview = self._live_preview_theme is not None
        theme = self.get_theme(theme_id) or self._builtins["dark"]
        self._live_preview_theme = None
        self._active_theme_id = theme.id
        if persist:
            self._save_settings()
        effective = self.get_active_theme()
        if had_preview or self._effective_visual_key() != before_key:
            self._apply_to_app(effective)
            self.theme_changed.emit(effective)
        return effective

    def set_active_by_index(self, index: int, persist: bool = True) -> ThemeDefinition:
        tid = BUILTIN_INDEX_TO_ID.get(index, "dark")
        return self.set_active_theme(tid, persist=persist)

    def preview_theme(self, theme: ThemeDefinition) -> None:
        """Apply a temporary live preview without saving or mutating stored settings."""
        self._live_preview_theme = theme
        self._apply_to_app(theme)
        self.theme_changed.emit(theme)

    def cancel_preview(self) -> None:
        """Restore the previously active theme cleanly after cancelling live preview."""
        if self._live_preview_theme is not None:
            self._live_preview_theme = None
            active = self.get_active_theme()
            self._apply_to_app(active)
            self.theme_changed.emit(active)

    def _apply_to_app(self, theme: ThemeDefinition) -> None:
        app = QApplication.instance()
        if app is None:
            return
        from .styles import apply_theme_definition
        apply_theme_definition(app, theme)

    # ------------------------------------------------------------------
    # System Dark/Light Mode Sync
    # ------------------------------------------------------------------
    @staticmethod
    def detect_system_dark_mode() -> bool:
        try:
            hints = QGuiApplication.styleHints()
            if hints is not None and hasattr(hints, "colorScheme"):
                scheme = hints.colorScheme()
                if scheme == Qt.ColorScheme.Light:
                    return False
                if scheme == Qt.ColorScheme.Dark:
                    return True
        except Exception:
            pass
        # Linux / desktop fallback: inspect GTK_THEME env or Qt palette luminance
        gtk_theme = os.environ.get("GTK_THEME", "").lower()
        if gtk_theme:
            if "dark" in gtk_theme:
                return True
            if "light" in gtk_theme:
                return False
        try:
            app = QGuiApplication.instance()
            if app is not None:
                win_col = app.palette().window().color()
                return _relative_luminance(win_col) < 0.45
        except Exception:
            pass
        return True

    def connect_system_color_scheme_listener(self) -> None:
        if self._os_listener_connected:
            return
        try:
            hints = QGuiApplication.styleHints()
            if hints is not None and hasattr(hints, "colorSchemeChanged"):
                hints.colorSchemeChanged.connect(self._on_system_color_scheme_changed)
                self._os_listener_connected = True
        except Exception:
            pass

    def _on_system_color_scheme_changed(self, *_args) -> None:
        if not self._system_follow:
            return
        active = self.get_active_theme()
        self._apply_to_app(active)
        self.theme_changed.emit(active)

    def is_system_follow_enabled(self) -> bool:
        return self._system_follow

    def get_system_theme_mapping(self) -> Tuple[str, str]:
        return (self._system_light_id, self._system_dark_id)

    def set_system_follow(
        self,
        enabled: bool,
        light_id: Optional[str] = None,
        dark_id: Optional[str] = None,
        persist: bool = True,
    ) -> None:
        before_key = self._effective_visual_key()
        self._system_follow = bool(enabled)
        if light_id and self.get_theme(light_id):
            self._system_light_id = light_id
        if dark_id and self.get_theme(dark_id):
            self._system_dark_id = dark_id
        if persist:
            self._save_settings()
        if self._effective_visual_key() != before_key:
            active = self.get_active_theme()
            self._apply_to_app(active)
            self.theme_changed.emit(active)

    # ------------------------------------------------------------------
    # Custom Theme CRUD
    # ------------------------------------------------------------------
    def _unique_id(self, base_name: str) -> str:
        slug = re.sub(r"[^a-z0-9_]+", "_", base_name.strip().lower()).strip("_") or "custom_theme"
        cand = f"custom_{slug}"
        idx = 2
        while cand in self._builtins or cand in self._custom:
            cand = f"custom_{slug}_{idx}"
            idx += 1
        return cand

    def _unique_name(self, name: str, exclude_id: Optional[str] = None) -> str:
        clean = (name or "Custom Theme").strip() or "Custom Theme"
        existing = {
            t.name.lower()
            for t in self.all_themes()
            if t.id != exclude_id
        }
        if clean.lower() not in existing:
            return clean
        idx = 2
        while f"{clean} ({idx})".lower() in existing:
            idx += 1
        return f"{clean} ({idx})"

    def save_custom_theme(self, theme: ThemeDefinition) -> ThemeDefinition:
        """Create or update a custom theme (built-in themes are never overwritten)."""
        if theme.builtin or theme.id in self._builtins:
            new_id = self._unique_id(theme.name)
            new_name = self._unique_name(theme.name)
            saved = theme.copy(new_id=new_id, new_name=new_name, builtin=False)
        else:
            tid = theme.id or self._unique_id(theme.name)
            new_name = self._unique_name(theme.name, exclude_id=tid)
            saved = theme.copy(new_id=tid, new_name=new_name, builtin=False)
        # Ensure all tokens exist and are valid
        base = self._builtins.get(saved.base_theme, self._builtins["dark"])
        merged = dict(base.tokens)
        for k, v in saved.tokens.items():
            if k in merged and is_valid_color_value(v):
                merged[k] = v.strip()
        saved.tokens = merged
        saved.is_light = _relative_luminance(parse_color(saved.tokens["panel_bg"])) > 0.45
        self._custom[saved.id] = saved
        self.persist_custom_themes()
        self.themes_list_changed.emit()
        return saved

    def duplicate_theme(self, source_id: str, new_name: Optional[str] = None) -> ThemeDefinition:
        source = self.get_theme(source_id) or self._builtins["dark"]
        name = self._unique_name(new_name or f"{source.name} Copy")
        copy_theme = source.copy(new_id=self._unique_id(name), new_name=name, builtin=False)
        return self.save_custom_theme(copy_theme)

    def delete_custom_theme(self, theme_id: str) -> bool:
        if theme_id in self._builtins or theme_id not in self._custom:
            return False
        del self._custom[theme_id]
        self.persist_custom_themes()
        if self._active_theme_id == theme_id:
            self.set_active_theme("dark")
        self.themes_list_changed.emit()
        return True

    # ------------------------------------------------------------------
    # Safe JSON Import / Export
    # ------------------------------------------------------------------
    def export_theme_to_file(self, theme_id: str, file_path: str) -> None:
        theme = self.get_theme(theme_id)
        if theme is None:
            raise ValueError(f"Unknown theme: {theme_id}")
        payload = theme.to_export_dict()
        parent = os.path.dirname(os.path.abspath(file_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)

    def import_theme_from_file(self, file_path: str) -> ThemeDefinition:
        if not os.path.isfile(file_path):
            raise ValueError("Theme file does not exist.")
        if os.path.getsize(file_path) > MAX_THEME_FILE_BYTES:
            raise ValueError("Theme file exceeds maximum allowed size (256 KiB).")
        with open(file_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        return self.import_theme_from_dict(raw)

    def import_theme_from_dict(self, data: Any) -> ThemeDefinition:
        if not isinstance(data, dict):
            raise ValueError("Theme file must contain a JSON object.")
        fmt_ver = data.get("format_version", 1)
        if not isinstance(fmt_ver, int) or fmt_ver < 1 or fmt_ver > THEME_FORMAT_VERSION:
            raise ValueError(f"Unsupported theme format version: {fmt_ver}")
        name = data.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Theme JSON must contain a non-empty 'name'.")
        raw_tokens = data.get("tokens")
        if not isinstance(raw_tokens, dict) or not raw_tokens:
            raise ValueError("Theme JSON must contain a non-empty 'tokens' object.")

        base_id = data.get("base_theme", "dark")
        if base_id not in self._builtins:
            base_id = "dark"
        base = self._builtins[base_id]
        merged = dict(base.tokens)
        valid_count = 0
        for key, val in raw_tokens.items():
            if key in merged:
                if not is_valid_color_value(val):
                    raise ValueError(f"Invalid color value for token '{key}': {val!r}")
                merged[key] = val.strip()
                valid_count += 1
        if valid_count == 0:
            raise ValueError("Theme JSON contains no recognized color tokens.")

        author = data.get("author", "")
        description = data.get("description", "")
        theme = ThemeDefinition(
            id=self._unique_id(name),
            name=self._unique_name(name),
            tokens=merged,
            builtin=False,
            is_light=_relative_luminance(parse_color(merged["panel_bg"])) > 0.45,
            author=author if isinstance(author, str) else "",
            description=description if isinstance(description, str) else "",
            base_theme=base_id,
        )
        return self.save_custom_theme(theme)

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------
    def persist_custom_themes(self) -> None:
        try:
            parent = os.path.dirname(os.path.abspath(self.storage_path))
            if parent:
                os.makedirs(parent, exist_ok=True)
            payload = {
                "format_version": THEME_FORMAT_VERSION,
                "themes": [t.to_export_dict() for t in self._custom.values()],
            }
            with open(self.storage_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.error("Failed to save custom themes: %s", e)

    def load_custom_themes(self) -> None:
        self._custom.clear()
        if not os.path.isfile(self.storage_path):
            return
        try:
            with open(self.storage_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            entries = data.get("themes", []) if isinstance(data, dict) else []
            for item in entries:
                if not isinstance(item, dict):
                    continue
                tid = item.get("id")
                name = item.get("name")
                raw_tokens = item.get("tokens")
                if not isinstance(tid, str) or not isinstance(name, str) or not isinstance(raw_tokens, dict):
                    continue
                if tid in self._builtins:
                    continue
                base_id = item.get("base_theme", "dark")
                base = self._builtins.get(base_id, self._builtins["dark"])
                merged = dict(base.tokens)
                for k, v in raw_tokens.items():
                    if k in merged and is_valid_color_value(v):
                        merged[k] = v.strip()
                self._custom[tid] = ThemeDefinition(
                    id=tid,
                    name=name,
                    tokens=merged,
                    builtin=False,
                    is_light=_relative_luminance(parse_color(merged["panel_bg"])) > 0.45,
                    author=item.get("author", "") if isinstance(item.get("author"), str) else "",
                    description=item.get("description", "") if isinstance(item.get("description"), str) else "",
                    base_theme=base_id if base_id in self._builtins else "dark",
                )
        except Exception as e:
            logger.error("Failed to load custom themes: %s", e)

    def _load_settings(self) -> None:
        settings = QSettings("TileSetMapMaker", "TileSetMapMaker")
        saved_id = settings.value("appearance/theme_id", "")
        if isinstance(saved_id, str) and saved_id and self.get_theme(saved_id):
            self._active_theme_id = saved_id
        else:
            legacy_idx = int(settings.value("appearance/theme", 0) or 0)
            self._active_theme_id = BUILTIN_INDEX_TO_ID.get(legacy_idx, "dark")
        self._system_follow = str(settings.value("appearance/theme_system_follow", "false")).lower() == "true"
        light_id = str(settings.value("appearance/theme_system_light", "light") or "light")
        dark_id = str(settings.value("appearance/theme_system_dark", "dark") or "dark")
        if self.get_theme(light_id):
            self._system_light_id = light_id
        if self.get_theme(dark_id):
            self._system_dark_id = dark_id
        acc_mode = str(settings.value("appearance/accent_mode", "theme") or "theme")
        self._accent_mode = "custom" if acc_mode == "custom" else "theme"
        saved_acc = parse_user_color(str(settings.value("appearance/custom_accent", "#9be36a") or "#9be36a"))
        if saved_acc:
            self._custom_accent = saved_acc
        try:
            saved_pt = int(settings.value("appearance/ui_font_size", DEFAULT_UI_FONT_SIZE_PT) or DEFAULT_UI_FONT_SIZE_PT)
        except Exception:
            saved_pt = DEFAULT_UI_FONT_SIZE_PT
        self._ui_font_size = max(MIN_UI_FONT_SIZE_PT, min(MAX_UI_FONT_SIZE_PT, saved_pt))

    def _save_settings(self) -> None:
        settings = QSettings("TileSetMapMaker", "TileSetMapMaker")
        settings.setValue("appearance/theme_id", self._active_theme_id)
        settings.setValue("appearance/theme", self.get_active_builtin_index())
        settings.setValue("appearance/theme_system_follow", self._system_follow)
        settings.setValue("appearance/theme_system_light", self._system_light_id)
        settings.setValue("appearance/theme_system_dark", self._system_dark_id)
        settings.setValue("appearance/accent_mode", self._accent_mode)
        settings.setValue("appearance/custom_accent", self._custom_accent)
        settings.setValue("appearance/ui_font_size", self._ui_font_size)


_GLOBAL_THEME_MANAGER: Optional[ThemeManager] = None


def get_theme_manager() -> ThemeManager:
    global _GLOBAL_THEME_MANAGER
    if _GLOBAL_THEME_MANAGER is None:
        _GLOBAL_THEME_MANAGER = ThemeManager()
    return _GLOBAL_THEME_MANAGER
