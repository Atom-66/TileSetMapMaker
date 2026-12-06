# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""
Unified Theme Stylesheet & Runtime Application Bridge.

Delegates all theme definitions, QSS generation, canvas palettes, and icon
palettes to the central ThemeManager (`theme_manager.py`) while preserving full
backward compatibility with existing callers and tests.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional, Tuple

from PyQt6.QtCore import QEvent, QObject, QSize, Qt
from PyQt6.QtWidgets import QApplication, QAbstractButton, QDockWidget, QWidget

from .theme_manager import (
    BUILTIN_THEMES,
    DEFAULT_UI_FONT_SIZE_PT,
    ThemeDefinition,
    build_qss,
    get_theme_manager,
)

# Pre-rendered built-in QSS constants (generated from the single unified template)
DARK_THEME_QSS: str = build_qss(BUILTIN_THEMES[0])
LIGHT_THEME_QSS: str = build_qss(BUILTIN_THEMES[1])
HIGH_CONTRAST_THEME_QSS: str = build_qss(BUILTIN_THEMES[2])
FOREST_ADVENTURE_THEME_QSS: str = build_qss(BUILTIN_THEMES[3])

CANVAS_THEME_COLORS: Dict[int, Dict[str, Any]] = {
    idx: get_theme_manager().get_canvas_colors(theme)
    for idx, theme in enumerate(BUILTIN_THEMES)
}

# Mapping from legacy dark hex literals (used in legacy inline styles) to token names
_DARK_HEX_TO_TOKEN: Dict[str, str] = {
    "#121316": "app_bg",
    "#18191d": "panel_bg",
    "#18181b": "surface_alt",
    "#1e1e24": "panel_bg",
    "#141417": "surface_alt",
    "#27272a": "button_bg",
    "#272730": "button_bg",
    "#272831": "button_bg",
    "#1d1e24": "toolbar_bg",
    "#3f3f46": "border_strong",
    "#2e2e38": "border_strong",
    "#34363e": "border_strong",
    "#4b4d58": "border_strong",
    "#3b82f6": "accent",
    "#60a5fa": "accent_hover",
    "#2563eb": "active_tool_bg",
    "#1d4ed8": "accent_pressed",
    "#1e3a8a": "accent_pressed",
    "#1e3a5f": "accent_pressed",
    "#93c5fd": "active_tool_border",
    "#bfdbfe": "active_tool_border",
    "#a1a1aa": "text_secondary",
    "#b8bac2": "text_secondary",
    "#71717a": "text_secondary",
    "#e4e4e7": "text_primary",
    "#f4f4f5": "text_primary",
    "#ffffff": "icon_active",
    "#52525b": "text_disabled",
    "#27272f": "separator",
    "#2b2b36": "button_hover_bg",
    "#25252d": "button_bg",
    "#30323a": "button_hover_bg",
    "#1a1b22": "tab_bg",
    "#202024": "panel_bg",
    "#2e2e33": "button_bg",
    "#1f1f23": "panel_bg",
    "#475569": "border_strong",
}

_INLINE_COLOR_PATTERN = re.compile(
    "|".join(re.escape(color) for color in sorted(_DARK_HEX_TO_TOKEN, key=len, reverse=True)),
    re.IGNORECASE,
)


_INLINE_FONT_SIZE_RE = re.compile(r"(font-size\s*:\s*)(\d+)(px)", re.IGNORECASE)


def _inline_map_for_theme(theme: ThemeDefinition) -> Dict[str, str]:
    t = theme.tokens
    if theme.id == "dark" and theme.builtin:
        # Only recolor accent tokens if custom accent override changed them
        if t.get("accent", "#3b82f6").lower() == "#3b82f6":
            return {}
        return {
            "#3b82f6": t["accent"],
            "#60a5fa": t["accent_hover"],
            "#2563eb": t["active_tool_bg"],
            "#1d4ed8": t["accent_pressed"],
            "#1e3a8a": t["accent_pressed"],
            "#1e3a5f": t["accent_pressed"],
            "#93c5fd": t["active_tool_border"],
            "#bfdbfe": t["active_tool_border"],
        }
    mapping = {hex_code: t.get(tok, hex_code) for hex_code, tok in _DARK_HEX_TO_TOKEN.items()}
    # Preserve crisp white on buttons/accent badges for light themes
    if theme.is_light:
        mapping["#ffffff"] = "#ffffff"
        mapping["#b8bac2"] = "#334155"
    return mapping


def get_canvas_theme_colors(theme_index: Optional[int] = None) -> Dict[str, Any]:
    """Return canvas, grid, HUD, and minimap colors for the active or indexed theme."""
    mgr = get_theme_manager()
    if theme_index is None:
        return mgr.get_canvas_colors(mgr.get_active_theme())
    if isinstance(theme_index, ThemeDefinition):
        return mgr.get_canvas_colors(theme_index)
    active = mgr.get_active_theme()
    if active.builtin_index == theme_index:
        return mgr.get_canvas_colors(active)
    if theme_index in (0, 1, 2, 3):
        return mgr.get_canvas_colors(mgr.get_theme_by_index(theme_index))
    return mgr.get_canvas_colors(active)


def get_icon_palette(theme_index: int, mode: Any, state: Any) -> Tuple[str, str]:
    """Return foreground and secondary icon colors for a theme and QIcon mode/state."""
    mgr = get_theme_manager()
    active = mgr.get_active_theme()
    if not active.builtin and theme_index == -1:
        theme = active
    elif active.builtin_index == theme_index:
        theme = active
    elif theme_index in (0, 1, 2, 3):
        theme = mgr.get_theme_by_index(theme_index)
    else:
        theme = active
    return mgr.get_icon_palette_for(theme, mode, state)


def _recolor_inline_stylesheet(
    stylesheet: str, theme_or_index: Any, font_size_pt: Optional[int] = None
) -> str:
    if not stylesheet:
        return stylesheet
    mgr = get_theme_manager()
    if isinstance(theme_or_index, ThemeDefinition):
        theme = theme_or_index
    elif isinstance(theme_or_index, int) and theme_or_index in (0, 1, 2, 3):
        theme = mgr.get_theme_by_index(theme_or_index)
    else:
        theme = mgr.get_active_theme()
    out = stylesheet
    replacements = _inline_map_for_theme(theme)
    if replacements:
        out = _INLINE_COLOR_PATTERN.sub(
            lambda match: replacements.get(match.group(0).lower(), match.group(0)),
            out,
        )
    pt = font_size_pt if font_size_pt is not None else mgr.get_ui_font_size()
    if pt != DEFAULT_UI_FONT_SIZE_PT:
        scale = pt / float(DEFAULT_UI_FONT_SIZE_PT)
        out = _INLINE_FONT_SIZE_RE.sub(
            lambda m: f"{m.group(1)}{max(8, int(round(int(m.group(2)) * scale)))}{m.group(3)}",
            out,
        )
    return out


def _apply_theme_to_widget(
    widget: QWidget, theme: ThemeDefinition, recursive: bool = True
) -> None:
    theme_index = theme.builtin_index if theme.builtin_index is not None else -1
    apply_theme = getattr(widget, "_apply_application_theme", None)
    if callable(apply_theme):
        try:
            apply_theme(theme_index)
        except TypeError:
            apply_theme(theme)
    elif not widget.property("_tmm_skip_theme_recolor"):
        original = widget.property("_tmm_original_theme_stylesheet")
        current = widget.styleSheet()
        last_applied = widget.property("_tmm_applied_theme_stylesheet")
        if original is None or (last_applied is not None and current != last_applied):
            original = current
            widget.setProperty("_tmm_original_theme_stylesheet", original)
        themed = _recolor_inline_stylesheet(original, theme)
        if current != themed:
            widget.setStyleSheet(themed)
        widget.setProperty("_tmm_applied_theme_stylesheet", themed)

    if isinstance(widget, QDockWidget):
        from .icons import IconFactory

        for name, icon_name in (("qt_dockwidget_closebutton", "close"), ("qt_dockwidget_floatbutton", "copy")):
            button = widget.findChild(QAbstractButton, name)
            if button is not None:
                button.setIcon(IconFactory.get_icon(icon_name, 16))
                button.setIconSize(QSize(14, 14))

    widget.update()
    if recursive:
        for child in widget.findChildren(
            QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly
        ):
            _apply_theme_to_widget(child, theme, recursive=True)


class _ThemeStyleFilter(QObject):
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Show and isinstance(watched, QWidget):
            app = QApplication.instance()
            if app is not None:
                mgr = get_theme_manager()
                _apply_theme_to_widget(watched, mgr.get_active_theme(), recursive=False)
        return False


def apply_theme_definition(app: QApplication, theme: ThemeDefinition) -> None:
    """Apply a ThemeDefinition and global UI font size across QApplication without resetting UI layout."""
    mgr = get_theme_manager()
    font_pt = mgr.get_ui_font_size()
    theme_index = theme.builtin_index if theme.builtin_index is not None else -1
    app.setProperty("theme_index", theme_index)
    app.setProperty("theme_id", theme.id)
    app.setProperty("ui_font_size", font_pt)

    font = app.font()
    if font.pointSize() != font_pt:
        font.setPointSize(font_pt)
        app.setFont(font)

    app.setStyleSheet(build_qss(theme, font_size_pt=font_pt))

    from .icons import IconFactory
    # Clear icon cache when custom theme or custom accent is active so icons reflect immediately
    if not theme.builtin or mgr.get_accent_mode() == "custom":
        IconFactory._cache.clear()

    style_filter = getattr(app, "_tmm_theme_style_filter", None)
    if style_filter is None:
        style_filter = _ThemeStyleFilter()
        app.installEventFilter(style_filter)
        app._tmm_theme_style_filter = style_filter

    for widget in app.topLevelWidgets():
        _apply_theme_to_widget(widget, theme, recursive=True)
        IconFactory.refresh_widget_icons(widget, theme_index)


def apply_application_theme(app: QApplication, theme_index: int) -> None:
    """Apply a built-in theme by index (0=Dark, 1=Light, 2=High Contrast, 3=Forest)."""
    mgr = get_theme_manager()
    idx = theme_index if theme_index in range(4) else 0
    theme = mgr.get_theme_by_index(idx)
    mgr._live_preview_theme = None
    mgr._active_theme_id = theme.id
    apply_theme_definition(app, theme)


def get_theme_stylesheet(theme_index: int) -> str:
    """Return the stylesheet for a saved built-in appearance theme index."""
    return {
        0: DARK_THEME_QSS,
        1: LIGHT_THEME_QSS,
        2: HIGH_CONTRAST_THEME_QSS,
        3: FOREST_ADVENTURE_THEME_QSS,
    }.get(theme_index, DARK_THEME_QSS)
