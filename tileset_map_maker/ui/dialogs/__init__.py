# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
from .map_settings_dialog import MapSettingsDialog, NewMapDialog
from .export_dialog import ExportDialog, TmxExportScopeDialog
from .animated_export_dialog import AnimatedExportDialog
from .shortcuts_dialog import ShortcutsDialog
from .tileset_import_dialog import TilesetImportDialog
from .preferences_dialog import PreferencesDialog
from .terrain_generator_dialog import TerrainGeneratorDialog
from .update_dialog import UpdateDialog

__all__ = [
    "MapSettingsDialog",
    "NewMapDialog",
    "ExportDialog",
    "TmxExportScopeDialog",
    "AnimatedExportDialog",
    "ShortcutsDialog",
    "TilesetImportDialog",
    "PreferencesDialog",
    "TerrainGeneratorDialog",
    "UpdateDialog",
]
