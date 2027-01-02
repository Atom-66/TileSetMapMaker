# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
from typing import Dict, Iterable, List, Tuple

from PyQt6.QtGui import QAction, QKeySequence


# Single source of truth for configurable QAction shortcuts. Every key in this
# table is registered on a real QAction in MainWindow._apply_shortcuts() and is
# editable in Preferences. Alternative key sequences for one action are stored
# separated by ";".
DEFAULT_SHORTCUTS: Dict[str, str] = {
    "new_project": "Ctrl+N",
    "open_project": "Ctrl+O",
    "save_project": "Ctrl+S",
    "save_as": "Ctrl+Shift+S",
    "export": "Ctrl+E",
    "exit": "Ctrl+Q",
    "undo": "Ctrl+Z",
    "redo": "Ctrl+Y",
    "copy": "Ctrl+C",
    "cut": "Ctrl+X",
    "paste": "Ctrl+V",
    "delete": "Delete; Backspace",
    "select_all": "Ctrl+A",
    "brush": "B",
    "eraser": "E",
    "fill": "G",
    "line": "L",
    "rectangle": "U",
    "selection": "S",
    "wand": "W",
    "free_object": "V",
    "collision": "C",
    "eyedropper": "I",
    "stamp": "T",
    "command_search": "Ctrl+K",
    "fullscreen": "F11",
    "grid": "Ctrl+G",
    "fit": "Ctrl+F",
    "zoom_in": "Ctrl+=",
    "zoom_out": "Ctrl+-",
    "zoom_reset": "Ctrl+0",
    "preferences": "Ctrl+,",
}

# Display order shared by the Shortcuts reference dialog and Preferences.
SHORTCUT_ORDER: Tuple[str, ...] = (
    "brush",
    "eraser",
    "fill",
    "line",
    "rectangle",
    "selection",
    "wand",
    "free_object",
    "collision",
    "eyedropper",
    "stamp",
    "undo",
    "redo",
    "copy",
    "cut",
    "paste",
    "delete",
    "select_all",
    "new_project",
    "open_project",
    "save_project",
    "save_as",
    "export",
    "exit",
    "command_search",
    "fullscreen",
    "grid",
    "fit",
    "zoom_in",
    "zoom_out",
    "zoom_reset",
    "preferences",
)

# Canvas-local shortcuts handled in MapCanvas.keyPressEvent(). Each entry is
# (action_key, working key combinations, translated label key for gesture
# values shown instead of key names). They are listed in the Shortcuts dialog
# together with the registered QAction shortcuts so the reference matches
# reality without exposing dead mappings in DEFAULT_SHORTCUTS.
CANVAS_SHORTCUTS: Tuple[Tuple[str, Tuple[str, ...], str], ...] = (
    ("radial", ("Q",), ""),
    ("rotate", ("R", "Shift+R"), ""),
    ("flip_h", ("H", "Shift+H"), ""),
    ("flip_v", ("Shift+V",), ""),
    ("scale", ("+", "-"), ""),
    ("duplicate", ("Ctrl+D",), ""),
    ("pan", (), "dialog.shortcuts.key_pan"),
    ("zoom", (), "dialog.shortcuts.key_zoom"),
)


def shortcut_alternatives(value: str) -> List[str]:
    """Splits a shortcut value into its alternative key sequences."""
    return [part.strip() for part in str(value).split(";") if part.strip()]


def display_shortcut(value: str) -> str:
    """Human-readable shortcut text used by the Shortcuts dialog."""
    alternatives = shortcut_alternatives(value)
    return " / ".join(alternatives) if alternatives else str(value).strip()


def normalize_shortcut(sequence: str) -> str:
    """Normalizes one key sequence for conflict detection."""
    return (
        QKeySequence(sequence.strip())
        .toString(QKeySequence.SequenceFormat.PortableText)
        .casefold()
    )


class ShortcutManager:
    def __init__(self, settings):
        self.settings = settings
        saved = settings.value("keyboard_shortcuts", {}, type=dict)
        self.shortcuts = dict(DEFAULT_SHORTCUTS)
        if isinstance(saved, dict):
            self.shortcuts.update(
                {
                    key: str(value)
                    for key, value in saved.items()
                    if key in self.shortcuts
                }
            )
        self.actions: Dict[str, QAction] = {}

    @staticmethod
    def apply_to_action(action: QAction, shortcut: str) -> None:
        sequences = [
            QKeySequence(part)
            for part in shortcut_alternatives(shortcut)
        ]
        sequences = [sequence for sequence in sequences if not sequence.isEmpty()]
        if sequences:
            action.setShortcuts(sequences)
        else:
            action.setShortcut(QKeySequence())

    def register(self, key: str, action: QAction) -> None:
        self.actions[key] = action
        if key in self.shortcuts:
            self.apply_to_action(action, self.shortcuts[key])

    def register_many(self, actions: Dict[str, QAction]) -> None:
        for key, action in actions.items():
            self.register(key, action)

    def set_shortcuts(self, shortcuts: Dict[str, str]) -> None:
        updates = {
            key: str(value)
            for key, value in shortcuts.items()
            if key in self.shortcuts
        }
        conflicts = self.conflicts(updates.values())
        if conflicts:
            raise ValueError("Konflikt skrótów: " + ", ".join(conflicts))
        self.shortcuts.update(updates)
        self.settings.setValue("keyboard_shortcuts", self.shortcuts)
        for key, action in self.actions.items():
            self.apply_to_action(action, self.shortcuts.get(key, ""))

    @staticmethod
    def conflicts(shortcuts: Iterable[str]) -> list[str]:
        seen = set()
        conflicts = set()
        for shortcut in shortcuts:
            for alternative in shortcut_alternatives(shortcut):
                normalized = normalize_shortcut(alternative)
                if not normalized:
                    continue
                if normalized in seen:
                    conflicts.add(normalized)
                seen.add(normalized)
        return sorted(conflicts)

    def for_dialog(self) -> Dict[str, str]:
        return dict(self.shortcuts)

    def dialog_rows(self) -> List[Tuple[str, str]]:
        """Returns (localized label key, shortcut text) pairs for the dialog."""
        rows: List[Tuple[str, str]] = []
        for key in SHORTCUT_ORDER:
            if key in self.shortcuts:
                rows.append(
                    (f"dialog.shortcuts.{key}", display_shortcut(self.shortcuts[key]))
                )
        return rows
