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
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QApplication,
    QDockWidget,
    QProgressBar,
    QRubberBand,
    QSlider,
    QSplitter,
    QSplitterHandle,
    QTabBar,
    QWidget,
)

from .theme_manager import (
    BUILTIN_THEMES,
    DEFAULT_UI_FONT_SIZE_PT,
    ThemeDefinition,
    build_qss,
    contrast_ratio,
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
    "#38bdf8": "accent_hover",
    "#2563eb": "active_tool_bg",
    "#1d4ed8": "accent_pressed",
    "#1e3a8a": "accent_pressed",
    "#1e3a5f": "accent_pressed",
    "#93c5fd": "active_tool_border",
    "#bfdbfe": "active_tool_border",
    # Tile-green default accent literals (dark + light built-ins)
    "#9be36a": "accent",
    "#b7f38a": "accent_hover",
    "#3f8f35": "active_tool_bg",
    "#3a8a32": "accent",
    "#2f7d2b": "accent_pressed",
    "#256b26": "accent_pressed",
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

_DARK_INLINE_ACCENT_KEYS: Dict[str, str] = {
    "#3b82f6": "accent",
    "#60a5fa": "accent_hover",
    "#38bdf8": "accent_hover",
    "#2563eb": "active_tool_bg",
    "#1d4ed8": "accent_pressed",
    "#1e3a8a": "accent_pressed",
    "#1e3a5f": "accent_pressed",
    "#93c5fd": "active_tool_border",
    "#bfdbfe": "active_tool_border",
    "#9be36a": "accent",
    "#b7f38a": "accent_hover",
    "#3f8f35": "active_tool_bg",
    "#3a8a32": "accent",
    "#2f7d2b": "accent_pressed",
    "#256b26": "accent_pressed",
}

_INLINE_COLOR_PATTERN = re.compile(
    "|".join(re.escape(color) for color in sorted(_DARK_HEX_TO_TOKEN, key=len, reverse=True)),
    re.IGNORECASE,
)


_INLINE_FONT_SIZE_RE = re.compile(r"(font-size\s*:\s*)(\d+)(px)", re.IGNORECASE)


def _inline_map_for_theme(theme: ThemeDefinition) -> Dict[str, str]:
    t = theme.tokens
    if theme.id == "dark" and theme.builtin:
        # Recolor only accent-bearing legacy inline literals; keep other dark hexes untouched.
        return {hex_code: t.get(tok, hex_code) for hex_code, tok in _DARK_INLINE_ACCENT_KEYS.items()}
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
    stylesheet: str,
    theme_or_index: Any,
    font_size_pt: Optional[int] = None,
    *,
    replacements: Optional[Dict[str, str]] = None,
) -> str:
    if not stylesheet:
        return stylesheet
    mgr = get_theme_manager()
    if replacements is None:
        if isinstance(theme_or_index, ThemeDefinition):
            theme = theme_or_index
        elif isinstance(theme_or_index, int) and theme_or_index in (0, 1, 2, 3):
            theme = mgr.get_theme_by_index(theme_or_index)
        else:
            theme = mgr.get_active_theme()
        replacements = _inline_map_for_theme(theme)
    out = stylesheet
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


_ACCENT_TOKEN_KEYS = frozenset(
    {
        "accent",
        "accent_hover",
        "accent_pressed",
        "active_tool_bg",
        "active_tool_border",
        "button_pressed_bg",
        "selection_bg",
        "selection_text",
        "selection_border",
        "icon_active",
        "icon_active_secondary",
        "hover_cursor",
        "drag_drop_indicator",
        "minimap_viewport",
        "tab_active_border",
        "tab_active_text",
        "focus_ring",
    }
)

_ACCENT_HEX_RE = re.compile(
    r"#(?:3b82f6|60a5fa|38bdf8|2563eb|1d4ed8|1e3a8a|1e3a5f|93c5fd|bfdbfe|9be36a|b7f38a|3f8f35|3a8a32|2f7d2b|256b26)",
    re.IGNORECASE,
)


def _theme_visual_signature(theme: ThemeDefinition, font_pt: int) -> Tuple[Any, ...]:
    return (theme.id, int(font_pt), tuple(sorted(theme.tokens.items())))


def _non_accent_visual_signature(theme: ThemeDefinition, font_pt: int) -> Tuple[Any, ...]:
    return (
        theme.id,
        int(font_pt),
        tuple(sorted((k, v) for k, v in theme.tokens.items() if k not in _ACCENT_TOKEN_KEYS)),
    )


def _sync_app_accent_palette(app: QApplication, theme: ThemeDefinition) -> None:
    """Sync dynamic accent color roles into QApplication QPalette for zero-QSS-reparse accent updates."""
    t = theme.tokens
    pal = app.palette()
    accent = t["accent"]
    on_accent = (
        "#ffffff"
        if contrast_ratio("#ffffff", accent) >= contrast_ratio("#000000", accent)
        else "#000000"
    )
    pal.setColor(QPalette.ColorRole.Highlight, QColor(accent))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor(on_accent))
    pal.setColor(QPalette.ColorRole.Link, QColor(t["accent_hover"]))
    pal.setColor(QPalette.ColorRole.LinkVisited, QColor(t["accent_pressed"]))
    pal.setColor(QPalette.ColorRole.BrightText, QColor(t["active_tool_border"]))
    if hasattr(QPalette.ColorRole, "Accent"):
        ac = QColor(accent)
        pal.setColor(QPalette.ColorRole.Accent, QColor(ac.red(), ac.green(), ac.blue(), 90))
    app.setPalette(pal)


def _apply_accent_only_fast(
    root: QWidget,
    theme: ThemeDefinition,
    *,
    theme_index: int,
    replacements: Dict[str, str],
    font_size_pt: int,
) -> None:
    """Fast-path accent update: re-polish ONLY visible accent-bearing widgets & accent inline styles."""
    for child in root.findChildren(QWidget):
        if not child.isVisible():
            continue
        # 1. Custom-painted accent widgets (SwitchToggle, etc.) or explicit theme hooks
        apply_theme = getattr(child, "_apply_application_theme", None)
        if callable(apply_theme):
            try:
                apply_theme(theme_index)
            except TypeError:
                apply_theme(theme)
            continue

        # 2. Inline stylesheets that actually reference an accent color hex
        if not child.property("_tmm_skip_theme_recolor") and not child.property("_tmm_has_full_theme_qss"):
            current = child.styleSheet()
            original = child.property("_tmm_original_theme_stylesheet")
            if current or original:
                src = original if original is not None else current
                if _ACCENT_HEX_RE.search(src):
                    last_applied = child.property("_tmm_applied_theme_stylesheet")
                    if original is None or (last_applied is not None and current != last_applied):
                        original = current
                        child.setProperty("_tmm_original_theme_stylesheet", original)
                    themed = _recolor_inline_stylesheet(
                        original,
                        theme,
                        font_size_pt=font_size_pt,
                        replacements=replacements,
                    )
                    if current != themed:
                        child.setStyleSheet(themed)
                    child.setProperty("_tmm_applied_theme_stylesheet", themed)
                    continue

        # 3. Selectively re-polish QSS-styled widgets that visibly display palette(highlight)/link/accent
        if isinstance(
            child,
            (QTabBar, QSlider, QProgressBar, QAbstractItemView, QSplitter, QSplitterHandle, QRubberBand),
        ) or (
            isinstance(child, QAbstractButton) and (child.isCheckable() or child.isChecked())
        ) or (
            isinstance(child, QWidget)
            and (
                bool(child.property("_tmm_polish_on_accent"))
                or (isinstance(child, QAbstractButton) and child.property("class") == "primary")
            )
        ):
            st = child.style()
            if st is not None:
                st.unpolish(child)
                st.polish(child)
            child.update()


def _icon_palette_signature(theme: ThemeDefinition) -> Tuple[str, ...]:
    t = theme.tokens
    return (
        t.get("icon_normal", ""),
        t.get("icon_normal_secondary", ""),
        t.get("icon_active", ""),
        t.get("icon_active_secondary", ""),
        t.get("icon_disabled", ""),
        t.get("icon_disabled_secondary", ""),
    )


def _apply_theme_to_widget(
    widget: QWidget,
    theme: ThemeDefinition,
    recursive: bool = True,
    *,
    theme_index: Optional[int] = None,
    replacements: Optional[Dict[str, str]] = None,
    font_size_pt: Optional[int] = None,
    update_dock_icons: bool = True,
) -> None:
    if theme_index is None:
        theme_index = theme.builtin_index if theme.builtin_index is not None else -1
    if replacements is None:
        replacements = _inline_map_for_theme(theme)
    if font_size_pt is None:
        font_size_pt = get_theme_manager().get_ui_font_size()

    apply_theme = getattr(widget, "_apply_application_theme", None)
    if callable(apply_theme):
        try:
            apply_theme(theme_index)
        except TypeError:
            apply_theme(theme)
    elif not widget.property("_tmm_skip_theme_recolor") and not widget.property("_tmm_has_full_theme_qss"):
        current = widget.styleSheet()
        original = widget.property("_tmm_original_theme_stylesheet")
        if current or original:
            last_applied = widget.property("_tmm_applied_theme_stylesheet")
            if original is None or (last_applied is not None and current != last_applied):
                original = current
                widget.setProperty("_tmm_original_theme_stylesheet", original)
            themed = _recolor_inline_stylesheet(
                original,
                theme,
                font_size_pt=font_size_pt,
                replacements=replacements,
            )
            if current != themed:
                widget.setStyleSheet(themed)
            widget.setProperty("_tmm_applied_theme_stylesheet", themed)

    if update_dock_icons and isinstance(widget, QDockWidget):
        from .icons import IconFactory

        for name, icon_name in (("qt_dockwidget_closebutton", "close"), ("qt_dockwidget_floatbutton", "copy")):
            button = widget.findChild(QAbstractButton, name)
            if button is not None:
                button.setIcon(IconFactory.get_icon(icon_name, 16))
                button.setIconSize(QSize(14, 14))

    app = QApplication.instance()
    if app is not None:
        applied_sig = getattr(app, "_tmm_applied_theme_sig", None)
        if applied_sig is not None:
            widget.setProperty("_tmm_widget_theme_sig", applied_sig)

    if recursive:
        for child in widget.findChildren(
            QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly
        ):
            _apply_theme_to_widget(
                child,
                theme,
                recursive=True,
                theme_index=theme_index,
                replacements=replacements,
                font_size_pt=font_size_pt,
                update_dock_icons=update_dock_icons,
            )


def sync_widget_theme(widget: QWidget, *, recursive: bool = True) -> None:
    """Apply the currently active theme/accent to a dynamically created or rebuilt widget subtree.

    Does not touch unrelated windows, global QSS, or canvas/tileset/minimap caches.
    """
    if widget is None:
        return
    app = QApplication.instance()
    if app is None:
        return
    mgr = get_theme_manager()
    active = mgr.get_active_theme()
    _apply_theme_to_widget(
        widget,
        active,
        recursive=recursive,
        update_dock_icons=isinstance(widget, QDockWidget),
    )


class _ThemeStyleFilter(QObject):
    def __init__(self) -> None:
        super().__init__()
        self._in_filter = False

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            not self._in_filter
            and event.type() == QEvent.Type.Show
            and isinstance(watched, QWidget)
        ):
            app = QApplication.instance()
            if app is not None:
                applied_sig = getattr(app, "_tmm_applied_theme_sig", None)
                if applied_sig is not None and watched.property("_tmm_widget_theme_sig") != applied_sig:
                    # Skip redundant work for plain child widgets (no local inline stylesheet or
                    # custom theme hook) when their top-level window is already styled for this sig.
                    # Dynamically created or previously hidden widgets WITH an inline stylesheet
                    # or custom theme hook MUST still be re-themed so custom accents are never lost.
                    win = watched.window()
                    if (
                        win is not None
                        and win is not watched
                        and win.property("_tmm_widget_theme_sig") == applied_sig
                    ):
                        has_inline = bool(
                            watched.styleSheet()
                            or watched.property("_tmm_original_theme_stylesheet")
                        )
                        has_hook = callable(getattr(watched, "_apply_application_theme", None))
                        if not has_inline and not has_hook:
                            watched.setProperty("_tmm_widget_theme_sig", applied_sig)
                            return False
                    self._in_filter = True
                    try:
                        watched.setProperty("_tmm_widget_theme_sig", applied_sig)
                        mgr = get_theme_manager()
                        active = mgr.get_active_theme()
                        is_top = watched.isWindow()
                        if is_top and watched.parentWidget() is None:
                            applied_qss = getattr(app, "_tmm_applied_qss", None)
                            if applied_qss and getattr(app, "_tmm_window_scoped_qss", False):
                                if watched.property("_tmm_window_qss_sig") != applied_sig:
                                    watched.setProperty("_tmm_has_full_theme_qss", True)
                                    watched.setStyleSheet(applied_qss)
                                    watched.setProperty("_tmm_window_qss_sig", applied_sig)
                        _apply_theme_to_widget(
                            watched,
                            active,
                            recursive=is_top,
                            update_dock_icons=is_top,
                        )
                    finally:
                        self._in_filter = False
        return False


def _is_hidden_transient_window(widget: QWidget) -> bool:
    if widget.isVisible():
        return False
    wtype = widget.windowFlags() & Qt.WindowType.WindowType_Mask
    return (
        wtype in (Qt.WindowType.Popup, Qt.WindowType.ToolTip)
        or widget.inherits("QDialog")
        or widget.inherits("QMenu")
    )


def apply_theme_definition(app: QApplication, theme: ThemeDefinition) -> None:
    """Apply a ThemeDefinition and global UI font size across QApplication without resetting UI layout."""
    mgr = get_theme_manager()
    font_pt = mgr.get_ui_font_size()
    sig = _theme_visual_signature(theme, font_pt)

    theme_index = theme.builtin_index if theme.builtin_index is not None else -1
    applied_sig = getattr(app, "_tmm_applied_theme_sig", None)
    applied_qss = getattr(app, "_tmm_applied_qss", None)
    window_scoped = bool(getattr(app, "_tmm_window_scoped_qss", False))
    qss_matches = (
        (applied_sig == sig)
        and bool(applied_qss)
        and (window_scoped or app.styleSheet() == applied_qss)
    )

    if qss_matches:
        # Fast no-op path: check if any non-transient top-level widget still needs styling
        pending = [
            w for w in app.topLevelWidgets()
            if w.property("_tmm_widget_theme_sig") != sig
            and not _is_hidden_transient_window(w)
        ]
        if not pending:
            return
        replacements = _inline_map_for_theme(theme)
        from .icons import IconFactory
        for widget in pending:
            _apply_theme_to_widget(
                widget,
                theme,
                recursive=True,
                theme_index=theme_index,
                replacements=replacements,
                font_size_pt=font_pt,
                update_dock_icons=True,
            )
            widget.setProperty("_tmm_widget_theme_sig", sig)
            IconFactory.refresh_widget_icons(widget, theme_index)
            if widget.isVisible():
                widget.update()
        return

    app.setProperty("theme_index", theme_index)
    app.setProperty("theme_id", theme.id)
    app.setProperty("ui_font_size", font_pt)

    font = app.font()
    if font.pointSize() != font_pt:
        font.setPointSize(font_pt)
        app.setFont(font)

    qss = build_qss(theme, font_size_pt=font_pt, use_palette_accent=True)
    top_widgets = app.topLevelWidgets()
    has_main_window = any(w.inherits("QMainWindow") for w in top_widgets)

    _sync_app_accent_palette(app, theme)

    non_accent_sig = _non_accent_visual_signature(theme, font_pt)
    prev_non_accent_sig = getattr(app, "_tmm_applied_non_accent_sig", None)
    accent_only_change = (
        has_main_window
        and prev_non_accent_sig == non_accent_sig
        and bool(getattr(app, "_tmm_palette_accent_qss_active", False))
    )
    app._tmm_last_change_accent_only = accent_only_change

    if accent_only_change:
        app._tmm_applied_theme_sig = sig
        icon_sig = _icon_palette_signature(theme)
        icons_changed = getattr(app, "_tmm_applied_icon_sig", None) != icon_sig
        if icons_changed:
            app._tmm_applied_icon_sig = icon_sig
        replacements = _inline_map_for_theme(theme)
        from .icons import IconFactory
        for w in top_widgets:
            if not w.isVisible():
                continue
            if w.parentWidget() is not None and not w.inherits("QMainWindow"):
                continue
            # Re-polish the top-level window itself so QMainWindow::separator:hover/:pressed
            # and QRubberBand immediately resolve the updated QPalette accent roles without
            # reparsing the full QSS stylesheet.
            st = w.style()
            if st is not None:
                st.unpolish(w)
                st.polish(w)
            _apply_accent_only_fast(
                w,
                theme,
                theme_index=theme_index,
                replacements=replacements,
                font_size_pt=font_pt,
            )
            if icons_changed:
                # Accent changes can flip contrast-derived icon tokens
                # (e.g. icon_active switching between black and white).
                IconFactory.refresh_widget_icons(w, theme_index)
            w.setProperty("_tmm_widget_theme_sig", sig)
            w.update()
        return

    if has_main_window:
        # Window-scoped palette-backed QSS: future accent-only changes skip setStyleSheet() entirely!
        app._tmm_window_scoped_qss = True
        app._tmm_palette_accent_qss_active = True
        for w in top_widgets:
            if not w.isVisible():
                continue
            if w.parentWidget() is None or w.inherits("QMainWindow"):
                w.setProperty("_tmm_has_full_theme_qss", True)
                w.setUpdatesEnabled(False)
                try:
                    w.setStyleSheet(qss)
                finally:
                    w.setUpdatesEnabled(True)
                w.setProperty("_tmm_window_qss_sig", sig)
        app._tmm_applied_qss = qss
    else:
        app._tmm_window_scoped_qss = False
        app._tmm_palette_accent_qss_active = True
        if app.styleSheet() != qss:
            app.setStyleSheet(qss)
        app._tmm_applied_qss = qss

    app._tmm_applied_non_accent_sig = non_accent_sig

    icon_sig = _icon_palette_signature(theme)
    icons_changed = getattr(app, "_tmm_applied_icon_sig", None) != icon_sig
    if icons_changed:
        app._tmm_applied_icon_sig = icon_sig

    app._tmm_applied_theme_sig = sig

    style_filter = getattr(app, "_tmm_theme_style_filter", None)
    if style_filter is None:
        style_filter = _ThemeStyleFilter()
        app.installEventFilter(style_filter)
        app._tmm_theme_style_filter = style_filter

    replacements = _inline_map_for_theme(theme)
    from .icons import IconFactory

    for widget in app.topLevelWidgets():
        if _is_hidden_transient_window(widget):
            continue
        if has_main_window and widget.parentWidget() is not None and not widget.inherits("QMainWindow"):
            widget.setProperty("_tmm_widget_theme_sig", sig)
            continue
        _apply_theme_to_widget(
            widget,
            theme,
            recursive=True,
            theme_index=theme_index,
            replacements=replacements,
            font_size_pt=font_pt,
            update_dock_icons=icons_changed or widget.property("_tmm_widget_theme_sig") != sig,
        )
        widget.setProperty("_tmm_widget_theme_sig", sig)
        if icons_changed or widget.property("_tmm_widget_icon_sig") != icon_sig:
            IconFactory.refresh_widget_icons(widget, theme_index)
            widget.setProperty("_tmm_widget_icon_sig", icon_sig)
        if widget.isVisible():
            widget.update()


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
