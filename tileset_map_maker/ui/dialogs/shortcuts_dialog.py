# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
from typing import List, Optional, Tuple
from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QPushButton,
    QWidget,
    QLabel,
)
from PyQt6.QtCore import Qt
from ..icons import IconFactory
from ...core.localization import get_localization, tr
from ...core.shortcuts import (
    CANVAS_SHORTCUTS,
    DEFAULT_SHORTCUTS,
    SHORTCUT_ORDER,
    ShortcutManager,
    display_shortcut,
)


class ShortcutsDialog(QDialog):
    """Reference dialog showing all active keyboard shortcuts.

    The table is built from the live ShortcutManager (or DEFAULT_SHORTCUTS when
    opened standalone) plus the canvas-local shortcuts handled by
    MapCanvas.keyPressEvent(), so it always mirrors the shortcuts that really
    work.
    """

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        shortcut_manager: Optional[ShortcutManager] = None,
    ):
        super().__init__(parent)
        self._shortcut_manager = shortcut_manager
        self.setWindowTitle(tr("dialog.shortcuts.title"))
        from ..dock_manager import configure_resizable_dialog
        configure_resizable_dialog(self)
        self.resize(560, 560)
        self._init_ui()
        get_localization().languageChanged.connect(self._retranslate)

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)

        self.lbl_description = QLabel(tr("dialog.shortcuts.description"))
        self.lbl_description.setStyleSheet("font-weight: 600; color: #a1a1aa;")
        self.lbl_description.setWordWrap(True)
        layout.addWidget(self.lbl_description)

        self.table = QTableWidget()
        self.table.setObjectName("ShortcutsTable")
        self.table.setColumnCount(2)
        self.table.setHorizontalHeaderLabels(
            [tr("dialog.shortcuts.action"), tr("dialog.shortcuts.shortcut")]
        )
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)

        self._rows: List[Tuple[str, str]] = []
        self._populate()
        layout.addWidget(self.table)

        self.btn_close = QPushButton(f" {tr('dialog.shortcuts.close')}")
        self.btn_close.setIcon(IconFactory.get_icon("close", 14))
        self.btn_close.clicked.connect(self.accept)
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_close)
        layout.addLayout(btn_layout)

    def _entries(self) -> List[Tuple[str, str]]:
        values = (
            self._shortcut_manager.for_dialog()
            if self._shortcut_manager is not None
            else dict(DEFAULT_SHORTCUTS)
        )
        entries: List[Tuple[str, str]] = []
        for key in SHORTCUT_ORDER:
            if key in values:
                entries.append(
                    (
                        tr(f"dialog.shortcuts.{key}"),
                        display_shortcut(values[key]),
                    )
                )
        for key, combinations, translated_value_key in CANVAS_SHORTCUTS:
            value = (
                tr(translated_value_key)
                if translated_value_key
                else " / ".join(combinations)
            )
            entries.append((tr(f"dialog.shortcuts.{key}"), value))
        return entries

    def _populate(self) -> None:
        entries = self._entries()
        self._rows = entries
        self.table.setRowCount(len(entries))
        for row, (label, shortcut) in enumerate(entries):
            item_act = QTableWidgetItem(label)
            item_key = QTableWidgetItem(shortcut)
            item_key.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 0, item_act)
            self.table.setItem(row, 1, item_key)

    def _retranslate(self, _language: str = "") -> None:
        self.setWindowTitle(tr("dialog.shortcuts.title"))
        self.lbl_description.setText(tr("dialog.shortcuts.description"))
        self.table.setHorizontalHeaderLabels(
            [tr("dialog.shortcuts.action"), tr("dialog.shortcuts.shortcut")]
        )
        self.btn_close.setText(f" {tr('dialog.shortcuts.close')}")
        self._populate()

    def rows(self) -> List[Tuple[str, str]]:
        """Returns the currently displayed (action label, shortcut) rows."""
        return list(self._rows)
