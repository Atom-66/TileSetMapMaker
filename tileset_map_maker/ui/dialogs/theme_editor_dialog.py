# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""
Interactive Theme Editor Dialog for TileSet Map Maker.

Supports Basic (4-color auto-derived) and Advanced (full token categories)
editing, live preview on the running application, WCAG readability warnings,
and clean cancel/restore semantics.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QColorDialog,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ...core.localization import get_localization, tr
from ..icons import IconFactory
from ..theme_manager import (
    THEME_TOKEN_CATEGORIES,
    ThemeDefinition,
    ThemeManager,
    check_theme_contrast,
    derive_basic_tokens,
    get_theme_manager,
    is_valid_color_value,
    parse_color,
)


class _ColorRowWidget(QWidget):
    """Single color parameter row: swatch button, HEX/rgba input, reset button."""

    def __init__(
        self,
        token_key: str,
        initial_value: str,
        default_value: str,
        on_changed,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.token_key = token_key
        self.default_value = default_value
        self._on_changed = on_changed
        self._updating = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.btn_swatch = QPushButton(self)
        self.btn_swatch.setFixedSize(26, 22)
        self.btn_swatch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_swatch.clicked.connect(self._pick_color)
        layout.addWidget(self.btn_swatch)

        self.edit_hex = QLineEdit(initial_value, self)
        self.edit_hex.setFixedWidth(135)
        self.edit_hex.editingFinished.connect(self._on_text_edited)
        layout.addWidget(self.edit_hex)

        self.btn_reset = QToolButton(self)
        self.btn_reset.setIcon(IconFactory.get_icon("refresh", 14))
        self.btn_reset.setFixedSize(22, 22)
        self.btn_reset.setToolTip(tr("theme.editor.reset_color"))
        self.btn_reset.clicked.connect(self._reset_to_default)
        layout.addWidget(self.btn_reset)

        layout.addStretch()
        self.set_color_value(initial_value, notify=False)

    def set_color_value(self, value: str, notify: bool = False) -> None:
        self._updating = True
        self.edit_hex.setText(value)
        c = parse_color(value)
        self.btn_swatch.setStyleSheet(
            f"background-color: {c.name(QColor.NameFormat.HexArgb)}; border: 1px solid #71717a; border-radius: 3px;"
        )
        self._updating = False
        if notify:
            self._on_changed(self.token_key, value)

    def _pick_color(self) -> None:
        initial = parse_color(self.edit_hex.text())
        options = QColorDialog.ColorDialogOption.ShowAlphaChannel
        chosen = QColorDialog.getColor(initial, self, tr("theme.editor.pick_color"), options)
        if chosen.isValid():
            if chosen.alpha() < 255:
                val = f"rgba({chosen.red()}, {chosen.green()}, {chosen.blue()}, {chosen.alpha()})"
            else:
                val = chosen.name()
            self.set_color_value(val, notify=True)

    def _on_text_edited(self) -> None:
        if self._updating:
            return
        val = self.edit_hex.text().strip()
        if is_valid_color_value(val):
            self.set_color_value(val, notify=True)
        else:
            # Revert visually to previous valid color
            self.edit_hex.setText(self.default_value)

    def _reset_to_default(self) -> None:
        self.set_color_value(self.default_value, notify=True)


class ThemeEditorDialog(QDialog):
    """
    Theme editor with Basic & Advanced tabs, real-time contrast warnings,
    and live preview with full rollback on Cancel.
    """

    BASIC_KEYS: List[Tuple[str, str]] = [
        ("app_bg", "theme.tok.app_bg"),
        ("panel_bg", "theme.tok.panel_bg"),
        ("text_primary", "theme.tok.text_primary"),
        ("accent", "theme.tok.accent"),
    ]

    def __init__(
        self,
        source_theme: ThemeDefinition,
        theme_manager: Optional[ThemeManager] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.theme_manager = theme_manager or get_theme_manager()
        self._base_theme = self.theme_manager.get_theme(source_theme.base_theme) or self.theme_manager.get_theme("dark")
        self._working = source_theme.copy(
            new_id="" if source_theme.builtin else source_theme.id,
            new_name=(f"{source_theme.name} Custom" if source_theme.builtin else source_theme.name),
            builtin=False,
        )
        self.saved_theme: Optional[ThemeDefinition] = None
        self._basic_rows: Dict[str, _ColorRowWidget] = {}
        self._adv_rows: Dict[str, _ColorRowWidget] = {}

        self.setWindowTitle(tr("theme.editor.title"))
        from ..dock_manager import configure_resizable_dialog
        configure_resizable_dialog(self)
        self.resize(680, 620)
        self._init_ui()
        self._update_contrast_panel()
        self.theme_manager.preview_theme(self._working)
        get_localization().languageChanged.connect(self._retranslate)

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        # Metadata row
        meta_form = QFormLayout()
        meta_form.setSpacing(6)
        self.edit_name = QLineEdit(self._working.name, self)
        self.edit_name.textChanged.connect(self._on_meta_changed)
        meta_form.addRow(tr("theme.editor.name"), self.edit_name)

        meta_row2 = QHBoxLayout()
        self.edit_author = QLineEdit(self._working.author, self)
        self.edit_author.setPlaceholderText(tr("theme.editor.author_placeholder"))
        self.edit_author.textChanged.connect(self._on_meta_changed)
        self.edit_desc = QLineEdit(self._working.description, self)
        self.edit_desc.setPlaceholderText(tr("theme.editor.desc_placeholder"))
        self.edit_desc.textChanged.connect(self._on_meta_changed)
        meta_row2.addWidget(QLabel(tr("theme.editor.author")))
        meta_row2.addWidget(self.edit_author, 1)
        meta_row2.addWidget(QLabel(tr("theme.editor.description")))
        meta_row2.addWidget(self.edit_desc, 2)
        meta_form.addRow("", meta_row2)
        root.addLayout(meta_form)

        # Basic / Advanced tabs
        self.tabs = QTabWidget(self)
        self.tabs.addTab(self._build_basic_tab(), tr("theme.editor.basic"))
        self.tabs.addTab(self._build_advanced_tab(), tr("theme.editor.advanced"))
        root.addWidget(self.tabs, 1)

        # Contrast / Readability feedback banner
        self.contrast_frame = QFrame(self)
        cf_layout = QVBoxLayout(self.contrast_frame)
        cf_layout.setContentsMargins(8, 6, 8, 6)
        cf_layout.setSpacing(2)
        self.lbl_contrast = QLabel(self.contrast_frame)
        self.lbl_contrast.setWordWrap(True)
        cf_layout.addWidget(self.lbl_contrast)
        root.addWidget(self.contrast_frame)

        # Footer action buttons
        btn_row = QHBoxLayout()
        self.btn_reset_all = QPushButton(tr("theme.editor.reset_defaults"), self)
        self.btn_reset_all.clicked.connect(self._reset_all)
        btn_row.addWidget(self.btn_reset_all)
        btn_row.addStretch()

        self.btn_cancel = QPushButton(tr("button.cancel"), self)
        self.btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_cancel)

        self.btn_save = QPushButton(tr("theme.editor.save"), self)
        self.btn_save.setProperty("class", "primary")
        self.btn_save.clicked.connect(self._save_and_accept)
        btn_row.addWidget(self.btn_save)
        root.addLayout(btn_row)

    def _build_basic_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        hint = QLabel(tr("theme.editor.basic_hint"))
        hint.setWordWrap(True)
        layout.addWidget(hint)

        form = QFormLayout()
        form.setSpacing(8)
        for tok_key, label_key in self.BASIC_KEYS:
            row = _ColorRowWidget(
                tok_key,
                self._working.token(tok_key),
                self._base_theme.token(tok_key),
                self._on_basic_color_changed,
                w,
            )
            self._basic_rows[tok_key] = row
            form.addRow(tr(label_key), row)
        layout.addLayout(form)
        layout.addStretch()
        return w

    def _build_advanced_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget()
        v = QVBoxLayout(content)
        v.setContentsMargins(8, 8, 8, 8)
        v.setSpacing(10)

        for _cat_id, cat_label_key, items in THEME_TOKEN_CATEGORIES:
            hdr = QLabel(tr(cat_label_key))
            hdr.setStyleSheet("font-weight: 600; font-size: 12px; padding-top: 4px;")
            v.addWidget(hdr)

            form = QFormLayout()
            form.setContentsMargins(10, 0, 0, 0)
            form.setSpacing(4)
            for tok_key, label_key in items:
                row = _ColorRowWidget(
                    tok_key,
                    self._working.token(tok_key),
                    self._base_theme.token(tok_key),
                    self._on_advanced_color_changed,
                    content,
                )
                self._adv_rows[tok_key] = row
                form.addRow(tr(label_key), row)
            v.addLayout(form)

        v.addStretch()
        scroll.setWidget(content)
        return scroll

    def _on_meta_changed(self) -> None:
        self._working.name = self.edit_name.text().strip() or "Custom Theme"
        self._working.author = self.edit_author.text().strip()
        self._working.description = self.edit_desc.text().strip()

    def _on_basic_color_changed(self, token_key: str, value: str) -> None:
        self._working.tokens[token_key] = value
        derived = derive_basic_tokens(
            self._base_theme,
            app_bg=self._working.tokens["app_bg"],
            panel_bg=self._working.tokens["panel_bg"],
            text_primary=self._working.tokens["text_primary"],
            accent=self._working.tokens["accent"],
        )
        self._working.tokens = derived
        for k, row in self._adv_rows.items():
            if k in derived:
                row.set_color_value(derived[k], notify=False)
        self._apply_live_preview()

    def _on_advanced_color_changed(self, token_key: str, value: str) -> None:
        self._working.tokens[token_key] = value
        if token_key in self._basic_rows:
            self._basic_rows[token_key].set_color_value(value, notify=False)
        self._apply_live_preview()

    def _apply_live_preview(self) -> None:
        self._update_contrast_panel()
        self.theme_manager.preview_theme(self._working)

    def _update_contrast_panel(self) -> None:
        warnings = check_theme_contrast(self._working)
        if not warnings:
            self.lbl_contrast.setText(tr("theme.contrast.ok"))
        else:
            lines = [
                f"• {w.fg_token} / {w.bg_token}: {w.ratio}:1 (< {w.minimum}:1)"
                for w in warnings[:4]
            ]
            more = f" (+{len(warnings) - 4})" if len(warnings) > 4 else ""
            self.lbl_contrast.setText(
                tr("theme.contrast.warn_header") + "\n" + "\n".join(lines) + more
            )

    def _reset_all(self) -> None:
        self._working.tokens = dict(self._base_theme.tokens)
        for k, row in self._basic_rows.items():
            row.set_color_value(self._working.tokens[k], notify=False)
        for k, row in self._adv_rows.items():
            row.set_color_value(self._working.tokens[k], notify=False)
        self._apply_live_preview()

    def _save_and_accept(self) -> None:
        self._on_meta_changed()
        self.saved_theme = self.theme_manager.save_custom_theme(self._working)
        self.theme_manager.set_active_theme(self.saved_theme.id, persist=True)
        super().accept()

    def reject(self) -> None:
        self.theme_manager.cancel_preview()
        super().reject()

    def _retranslate(self, *_args) -> None:
        self.setWindowTitle(tr("theme.editor.title"))
        self.tabs.setTabText(0, tr("theme.editor.basic"))
        self.tabs.setTabText(1, tr("theme.editor.advanced"))
        self.btn_reset_all.setText(tr("theme.editor.reset_defaults"))
        self.btn_cancel.setText(tr("button.cancel"))
        self.btn_save.setText(tr("theme.editor.save"))
        self._update_contrast_panel()
