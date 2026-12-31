# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Shared, theme-aware drag & drop helpers for library folder trees."""

from typing import Iterable, List, Optional, Tuple

from PyQt6.QtCore import QEvent, QMimeData, QPoint, QRect, QRectF, Qt
from PyQt6.QtGui import QColor, QDrag, QFont, QFontMetrics, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QApplication, QTreeWidget, QTreeWidgetItem

from ..core.localization import tr
from .theme_manager import get_theme_manager


def theme_token_color(token: str, fallback: str = "#9be36a") -> QColor:
    """Return a color from the active central theme token set."""
    try:
        theme = get_theme_manager().get_active_theme()
        value = theme.tokens.get(token) or theme.tokens.get("accent") or fallback
        color = QColor(value)
        if color.isValid():
            return color
    except Exception:
        pass
    fallback_color = QColor(fallback)
    return fallback_color if fallback_color.isValid() else QColor("#9be36a")


def accent_color() -> QColor:
    return theme_token_color("accent", "#9be36a")


def accent_hover_color() -> QColor:
    return theme_token_color("accent_hover", "#b7f38a")


def contrast_text_color(background: QColor) -> QColor:
    """Pick readable black or white text for an arbitrary accent color."""
    r, g, b = background.redF(), background.greenF(), background.blueF()
    luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return QColor("#000000") if luminance > 0.55 else QColor("#ffffff")


def normalize_folder_path(path: Optional[str]) -> str:
    raw = str(path or "").replace("\\", "/")
    parts = [part.strip() for part in raw.split("/") if part.strip()]
    return "/".join(parts)


def folder_parent(path: str) -> str:
    clean = normalize_folder_path(path)
    if not clean or "/" not in clean:
        return ""
    return clean.rsplit("/", 1)[0]


def folder_name(path: str) -> str:
    clean = normalize_folder_path(path)
    return clean.rsplit("/", 1)[-1] if clean else ""


def folder_ancestors(path: str) -> List[str]:
    clean = normalize_folder_path(path)
    if not clean:
        return []
    parts = clean.split("/")
    return ["/".join(parts[:idx]) for idx in range(1, len(parts) + 1)]


def folder_is_same_or_descendant(candidate: str, folder: str) -> bool:
    candidate = normalize_folder_path(candidate)
    folder = normalize_folder_path(folder)
    if not folder:
        return candidate == ""
    return candidate == folder or candidate.startswith(folder + "/")


def remap_folder_path(path: str, mapping: dict) -> str:
    clean = normalize_folder_path(path)
    for old, new in mapping.items():
        old_clean = normalize_folder_path(old)
        if not old_clean:
            continue
        if clean == old_clean or clean.startswith(old_clean + "/"):
            return normalize_folder_path(new) + clean[len(old_clean):]
    return clean


def collect_folder_paths(paths: Iterable[str]) -> List[str]:
    """Return every folder path plus all of its ancestor segments, sorted."""
    result = set()
    for raw in paths:
        clean = normalize_folder_path(raw)
        for ancestor in folder_ancestors(clean):
            result.add(ancestor)
    return sorted(result, key=str.casefold)


def build_drag_pixmap(
    icon: Optional[QIcon],
    title: str,
    count: int = 1,
    *,
    subtitle: str = "",
    width: int = 270,
    height: int = 56,
) -> QPixmap:
    """Create a readable drag preview with a thumbnail, item name and multi-count badge."""
    accent = accent_color()
    background = theme_token_color("menu_bg", "#1f2026")
    if background.lightness() > 160:
        background = theme_token_color("panel_bg", "#18191d")
    text_color = theme_token_color("text_primary", "#e4e4e7").lighter(110)
    if text_color.lightness() > 235:
        text_color = QColor("#f4f4f5")
    muted_color = theme_token_color("text_secondary", "#a1a1aa")

    pixmap = QPixmap(width, height)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    body = QRectF(1.0, 1.0, width - 2.0, height - 2.0)
    painter.setBrush(background)
    painter.setPen(QPen(accent, 2.0))
    painter.drawRoundedRect(body, 7.0, 7.0)

    icon_size = 38
    icon_rect = QRect(8, (height - icon_size) // 2, icon_size, icon_size)
    if icon is not None and not icon.isNull():
        pm = icon.pixmap(icon_size, icon_size)
        if not pm.isNull():
            painter.drawPixmap(icon_rect, pm)
    else:
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(muted_color, 1.0))
        painter.drawRoundedRect(QRectF(icon_rect), 4.0, 4.0)

    badge_text = tr("drag.item_count", count=max(1, int(count))) if int(count) > 1 else ""
    badge_width = 0
    badge_font = QFont(painter.font())
    badge_font.setBold(True)
    badge_font.setPointSizeF(max(7.5, badge_font.pointSizeF() - 0.5))
    if badge_text:
        badge_metrics = QFontMetrics(badge_font)
        badge_width = min(112, badge_metrics.horizontalAdvance(badge_text) + 14)

    text_left = icon_rect.right() + 9
    text_right = width - 10 - (badge_width + 7 if badge_text else 0)
    title_font = QFont(painter.font())
    title_font.setBold(True)
    painter.setFont(title_font)
    title_metrics = QFontMetrics(title_font)
    elided_title = title_metrics.elidedText(str(title or ""), Qt.TextElideMode.ElideRight, max(20, text_right - text_left))
    if subtitle:
        painter.setPen(text_color)
        painter.drawText(
            QRect(text_left, 8, max(20, text_right - text_left), 22),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            elided_title,
        )
        sub_font = QFont(title_font)
        sub_font.setBold(False)
        sub_font.setPointSizeF(max(7.0, sub_font.pointSizeF() - 1.0))
        painter.setFont(sub_font)
        painter.setPen(muted_color)
        elided_sub = QFontMetrics(sub_font).elidedText(subtitle, Qt.TextElideMode.ElideRight, max(20, text_right - text_left))
        painter.drawText(
            QRect(text_left, 28, max(20, text_right - text_left), 18),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            elided_sub,
        )
    else:
        painter.setPen(text_color)
        painter.drawText(
            QRect(text_left, 0, max(20, text_right - text_left), height),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            elided_title,
        )

    if badge_text:
        badge_rect = QRectF(width - badge_width - 8, (height - 24) / 2.0, badge_width, 24.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(accent)
        painter.drawRoundedRect(badge_rect, 9.0, 9.0)
        painter.setFont(badge_font)
        painter.setPen(contrast_text_color(accent))
        painter.drawText(badge_rect, int(Qt.AlignmentFlag.AlignCenter), badge_text)

    painter.end()
    return pixmap


def create_item_drag(
    source,
    mime_type: str,
    payload: bytes,
    pixmap: QPixmap,
    hotspot: QPoint = QPoint(16, 16),
    *,
    drag_class=None,
) -> QDrag:
    drag = (drag_class or QDrag)(source)
    mime = QMimeData()
    mime.setData(mime_type, payload)
    drag.setMimeData(mime)
    if pixmap is not None and not pixmap.isNull():
        drag.setPixmap(pixmap)
        if hasattr(drag, "setHotSpot"):
            drag.setHotSpot(hotspot)
    return drag


def paint_folder_drop_highlight(painter: QPainter, rect: QRect, accent: QColor) -> None:
    """Paint a full-row highlight indicating drop INTO a folder."""
    if rect.isEmpty():
        return
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    fill = QColor(accent)
    fill.setAlpha(55)
    painter.setBrush(fill)
    painter.setPen(QPen(accent, 2.0))
    painter.drawRoundedRect(QRectF(rect).adjusted(1.0, 1.0, -1.0, -1.0), 4.0, 4.0)
    painter.restore()


def paint_between_drop_indicator(painter: QPainter, rect: QRect, accent: QColor, after: bool) -> None:
    """Paint a thin insertion line indicating reordering BETWEEN items."""
    if rect.isEmpty():
        return
    painter.save()
    y = rect.bottom() if after else rect.top()
    painter.setPen(QPen(accent, 3.0))
    painter.drawLine(rect.left() + 2, y, rect.right() - 2, y)
    painter.setBrush(accent)
    painter.setPen(Qt.PenStyle.NoPen)
    radius = 3
    painter.drawEllipse(QPoint(rect.left() + 3, y), radius, radius)
    painter.drawEllipse(QPoint(rect.right() - 3, y), radius, radius)
    painter.restore()


def paint_between_drop_indicator_vertical(painter: QPainter, rect: QRect, accent: QColor, after: bool) -> None:
    """Paint a vertical insertion bar indicating reordering between grid tiles."""
    if rect.isEmpty():
        return
    painter.save()
    x = rect.right() if after else rect.left()
    painter.setPen(QPen(accent, 3.0))
    painter.drawLine(x, rect.top() + 2, x, rect.bottom() - 2)
    painter.setBrush(accent)
    painter.setPen(Qt.PenStyle.NoPen)
    radius = 3
    painter.drawEllipse(QPoint(x, rect.top() + 3), radius, radius)
    painter.drawEllipse(QPoint(x, rect.bottom() - 3), radius, radius)
    painter.restore()


def resolve_between_drop(
    rect: QRect,
    pos: QPoint,
    *,
    vertical: bool = True,
    edge_only: bool = False,
    edge_ratio: float = 0.28,
    center_after: Optional[bool] = None,
) -> Tuple[bool, bool]:
    """Return (is_between_zone, after) for a pointer inside an item rect.

    ``edge_only=True`` reserves the middle of the rect for a folder drop target,
    while ``edge_only=False`` treats the whole item as an insertion target.
    """
    if rect.isEmpty():
        return False, False
    ratio = max(0.1, min(0.45, float(edge_ratio)))
    if vertical:
        relative = (pos.y() - rect.top()) / float(max(1, rect.height()))
    else:
        relative = (pos.x() - rect.left()) / float(max(1, rect.width()))
    relative = max(0.0, min(1.0, relative))
    if edge_only and ratio < relative < (1.0 - ratio):
        return False, False
    if abs(relative - 0.5) <= 0.03 and center_after is not None:
        return True, bool(center_after)
    return True, relative >= 0.5


class DropHighlightTreeWidget(QTreeWidget):
    """QTreeWidget with theme-accented drop target highlight and Escape cleanup."""

    def __init__(self, parent=None, *, show_root_badge: bool = True):
        super().__init__(parent)
        self.setDropIndicatorShown(False)
        self._drop_target_item: Optional[QTreeWidgetItem] = None
        self._drop_target_root = False
        self._drop_between_item: Optional[QTreeWidgetItem] = None
        self._drop_between_after = False
        self._escape_filter_installed = False
        self._show_root_badge = show_root_badge

    # -- highlight state -------------------------------------------------
    def set_drop_target_item(self, item: Optional[QTreeWidgetItem]) -> None:
        changed = item is not self._drop_target_item or self._drop_target_root or self._drop_between_item is not None
        self._drop_target_item = item
        self._drop_target_root = False
        self._drop_between_item = None
        self._drop_between_after = False
        if item is not None:
            self._install_escape_filter()
        else:
            self._remove_escape_filter()
        if changed:
            self.viewport().update()

    def set_drop_target_root(self) -> None:
        changed = not self._drop_target_root or self._drop_target_item is not None
        self._drop_target_item = None
        self._drop_target_root = True
        self._drop_between_item = None
        self._drop_between_after = False
        self._install_escape_filter()
        if changed:
            self.viewport().update()

    def set_drop_between_target(self, item: Optional[QTreeWidgetItem], after: bool = False) -> None:
        changed = item is not self._drop_between_item or after != self._drop_between_after
        self._drop_target_item = None
        self._drop_target_root = False
        self._drop_between_item = item
        self._drop_between_after = bool(after)
        if item is not None:
            self._install_escape_filter()
        else:
            self._remove_escape_filter()
        if changed:
            self.viewport().update()

    def clear_drop_target(self) -> None:
        if (
            self._drop_target_item is None
            and not self._drop_target_root
            and self._drop_between_item is None
            and not self._escape_filter_installed
        ):
            return
        self._drop_target_item = None
        self._drop_target_root = False
        self._drop_between_item = None
        self._drop_between_after = False
        self._remove_escape_filter()
        self.viewport().update()

    def has_drop_target(self) -> bool:
        return (
            self._drop_target_item is not None
            or self._drop_target_root
            or self._drop_between_item is not None
        )

    @property
    def drop_target_item(self) -> Optional[QTreeWidgetItem]:
        return self._drop_target_item

    @property
    def drop_target_is_root(self) -> bool:
        return self._drop_target_root

    # -- Escape / app focus cleanup --------------------------------------
    def _install_escape_filter(self) -> None:
        app = QApplication.instance()
        if app is not None and not self._escape_filter_installed:
            app.installEventFilter(self)
            self._escape_filter_installed = True

    def _remove_escape_filter(self) -> None:
        app = QApplication.instance()
        if app is not None and self._escape_filter_installed:
            app.removeEventFilter(self)
        self._escape_filter_installed = False

    def eventFilter(self, watched, event) -> bool:
        if self._escape_filter_installed and watched is QApplication.instance():
            if event.type() in (QEvent.Type.ApplicationDeactivate, QEvent.Type.WindowDeactivate):
                self.clear_drop_target()
            elif event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
                self.clear_drop_target()
        return super().eventFilter(watched, event)

    # -- paint / lifecycle -----------------------------------------------
    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self.has_drop_target():
            return
        painter = QPainter(self.viewport())
        accent = accent_color()
        if self._drop_target_root and self._show_root_badge:
            viewport_rect = self.viewport().rect().adjusted(2, 2, -2, -2)
            fill = QColor(accent)
            fill.setAlpha(24)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setBrush(fill)
            painter.setPen(QPen(accent, 2.0))
            painter.drawRoundedRect(QRectF(viewport_rect), 4.0, 4.0)
            badge_text = tr("drag.drop_to_root")
            badge_font = QFont(painter.font())
            badge_font.setBold(True)
            painter.setFont(badge_font)
            metrics = QFontMetrics(badge_font)
            badge_w = min(viewport_rect.width() - 12, metrics.horizontalAdvance(badge_text) + 18)
            badge_h = 24
            badge_rect = QRectF(
                viewport_rect.right() - badge_w - 6,
                viewport_rect.bottom() - badge_h - 6,
                badge_w,
                badge_h,
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(accent)
            painter.drawRoundedRect(badge_rect, 9.0, 9.0)
            painter.setPen(contrast_text_color(accent))
            painter.drawText(badge_rect, int(Qt.AlignmentFlag.AlignCenter), badge_text)
        elif self._drop_target_item is not None:
            try:
                if not self._drop_target_item.isHidden():
                    item_rect = self.visualItemRect(self._drop_target_item)
                    if item_rect.height() > 0:
                        row_rect = QRect(
                            2,
                            item_rect.top(),
                            max(0, self.viewport().width() - 4),
                            item_rect.height(),
                        )
                        paint_folder_drop_highlight(painter, row_rect, accent)
            except RuntimeError:
                self._drop_target_item = None
        elif self._drop_between_item is not None:
            try:
                if not self._drop_between_item.isHidden():
                    item_rect = self.visualItemRect(self._drop_between_item)
                    if item_rect.height() > 0:
                        paint_between_drop_indicator(
                            painter,
                            QRect(2, item_rect.top(), self.viewport().width() - 4, item_rect.height()),
                            accent,
                            self._drop_between_after,
                        )
            except RuntimeError:
                self._drop_between_item = None
        painter.end()

    def dragLeaveEvent(self, event) -> None:
        self.clear_drop_target()
        super().dragLeaveEvent(event)

    def hideEvent(self, event) -> None:
        self.clear_drop_target()
        super().hideEvent(event)
