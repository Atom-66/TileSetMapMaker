# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import os
import sys
import json
import time
import shutil
import logging
import tempfile
from typing import Dict, Any, Optional, List, Tuple
from PyQt6.QtCore import QStandardPaths

logger = logging.getLogger("ConfigManager")

CONFIG_VERSION = 2

DEFAULT_MAP_TILE_SIZE_MIN = 8
DEFAULT_MAP_TILE_SIZE_MAX = 512
DEFAULT_MAP_TILE_WIDTH = 32
DEFAULT_MAP_TILE_HEIGHT = 32
DEFAULT_MAP_TILE_PRESETS: Tuple[Tuple[int, int], ...] = (
    (16, 16),
    (24, 24),
    (32, 32),
    (32, 48),
    (48, 48),
    (64, 64),
    (96, 96),
    (128, 128),
)

# Single source of truth for validated global user preferences.
APP_SETTING_SCHEMA: Dict[str, Dict[str, Any]] = {
    # General / Startup
    "language": {"type": "str", "default": "en", "choices": ("en", "pl"), "category": "general"},
    "startup_behavior": {"type": "str", "default": "new_map", "choices": ("new_map", "restore_last"), "category": "general"},
    "default_projects_dir": {"type": "str", "default": "", "category": "general"},
    "recent_projects_limit": {"type": "int", "default": 10, "min": 3, "max": 30, "category": "general"},
    # Appearance (legacy keys preserved for compatibility)
    "theme": {"type": "str", "default": "Ciemny profesjonalny (Domyślny)", "category": "appearance"},
    "accent": {"type": "str", "default": "Zielony (#9be36a)", "category": "appearance"},
    "font_size": {"type": "str", "default": "Standardowy (12 pt)", "category": "appearance"},
    # Maps & Projects
    "tile_size": {"type": "str", "default": "32x32", "category": "maps_projects"},
    "default_map_tile_width": {"type": "int", "default": DEFAULT_MAP_TILE_WIDTH, "min": DEFAULT_MAP_TILE_SIZE_MIN, "max": DEFAULT_MAP_TILE_SIZE_MAX, "category": "maps_projects"},
    "default_map_tile_height": {"type": "int", "default": DEFAULT_MAP_TILE_HEIGHT, "min": DEFAULT_MAP_TILE_SIZE_MIN, "max": DEFAULT_MAP_TILE_SIZE_MAX, "category": "maps_projects"},
    "default_map_width": {"type": "int", "default": 30, "min": 1, "max": 4096, "category": "maps_projects"},
    "default_map_height": {"type": "int", "default": 20, "min": 1, "max": 4096, "category": "maps_projects"},
    "default_layer_count": {"type": "int", "default": 1, "min": 1, "max": 10, "category": "maps_projects"},
    "default_map_bg_color": {"type": "hex_color", "default": "#22242a", "category": "maps_projects"},
    "default_map_bg_transparent": {"type": "bool", "default": False, "category": "maps_projects"},
    "default_canvas_zoom": {"type": "int", "default": 100, "min": 25, "max": 400, "category": "maps_projects"},
    "show_grid": {"type": "bool", "default": True, "category": "maps_projects"},
    "grid_opacity": {"type": "int", "default": 35, "min": 5, "max": 100, "category": "maps_projects"},
    "show_hud": {"type": "bool", "default": False, "category": "maps_projects"},
    "checkerboard": {"type": "bool", "default": True, "category": "maps_projects"},
    "autosave_interval": {"type": "int", "default": 3, "choices": (0, 1, 3, 5, 10), "category": "maps_projects"},
    "project_backup_enabled": {"type": "bool", "default": False, "category": "maps_projects"},
    "project_backup_max_count": {"type": "int", "default": 5, "min": 1, "max": 20, "category": "maps_projects"},
    # Tilesets & Preview
    "default_tileset_import_dir": {"type": "str", "default": "", "category": "tilesets"},
    "tileset_preview_show_grid": {"type": "bool", "default": True, "category": "tilesets"},
    "tileset_preview_default_zoom": {"type": "int", "default": 100, "min": 50, "max": 400, "category": "tilesets"},
    # Tools & Editing
    "brush_size": {"type": "int", "default": 1, "min": 1, "max": 10, "category": "tools"},
    "eraser_size": {"type": "int", "default": 1, "min": 1, "max": 10, "category": "tools"},
    "show_brush_preview": {"type": "bool", "default": True, "category": "tools"},
    "show_eraser_preview": {"type": "bool", "default": True, "category": "tools"},
    "brush_preview_opacity": {"type": "int", "default": 60, "min": 15, "max": 100, "category": "tools"},
    "right_click_action": {"type": "str", "default": "erase", "choices": ("erase", "eyedropper", "pan"), "category": "tools"},
    "mouse_wheel_mode": {"type": "str", "default": "zoom", "choices": ("zoom", "scroll"), "category": "tools"},
    "zoom_speed": {"type": "int", "default": 15, "min": 5, "max": 50, "category": "tools"},
    "rotation_step": {"type": "int", "default": 90, "choices": (90, 45, 15), "category": "tools"},
    "snap_default": {"type": "bool", "default": False, "category": "tools"},
    "undo_history_limit": {"type": "int", "default": 100, "min": 10, "max": 500, "category": "tools"},
    # Paths & Export
    "paths_default_mode": {"type": "str", "default": "auto", "choices": ("auto", "prebuilt", "synthesis"), "category": "paths_export"},
    "paths_default_width": {"type": "int", "default": 1, "min": 1, "max": 5, "category": "paths_export"},
    "paths_show_grid": {"type": "bool", "default": True, "category": "paths_export"},
    "export_default_dir": {"type": "str", "default": "", "category": "paths_export"},
    "export_default_mode": {"type": "str", "default": "individual", "choices": ("individual", "single"), "category": "paths_export"},
    "export_skip_empty_tiles": {"type": "bool", "default": True, "category": "paths_export"},
    "export_default_prefix": {"type": "str", "default": "tile", "category": "paths_export"},
    # Workspace & Performance
    "remember_workspace_layout": {"type": "bool", "default": True, "category": "workspace_perf"},
    "show_diagnostics_status": {"type": "bool", "default": False, "category": "workspace_perf"},
    "tile_cache_limit_mb": {"type": "int", "default": 128, "min": 32, "max": 1024, "category": "workspace_perf"},
    "pause_animations_when_inactive": {"type": "bool", "default": True, "category": "workspace_perf"},
    # Updates & Notifications
    "update_mode": {"type": "str", "default": "auto_install_next_launch", "choices": ("auto_install_next_launch", "auto_download_ask", "notify_only", "manual"), "category": "updates"},
    "update_include_prereleases": {"type": "bool", "default": False, "category": "updates"},
    "update_show_notifications": {"type": "bool", "default": True, "category": "updates"},
    # Internal / Runtime state (not reset by category/all reset)
    "last_project_path": {"type": "str", "default": "", "category": "_internal"},
    "recent_projects": {"type": "list_str", "default": [], "category": "_internal"},
    "update_last_check": {"type": "str", "default": "", "category": "_internal"},
    "update_latest_version": {"type": "str", "default": "", "category": "_internal"},
    "_qsettings_migrated": {"type": "bool", "default": False, "category": "_internal"},
}


def validate_app_setting(key: str, value: Any) -> Any:
    """Validates and coerces a single app_settings value according to APP_SETTING_SCHEMA."""
    spec = APP_SETTING_SCHEMA.get(key)
    if spec is None:
        return value
    default = spec["default"]
    stype = spec["type"]

    if stype == "bool":
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return bool(value)
        if isinstance(value, str):
            low = value.strip().lower()
            if low in ("true", "1", "yes", "on"):
                return True
            if low in ("false", "0", "no", "off"):
                return False
        return default

    if stype == "int":
        # Handle legacy string values such as "90°" for rotation_step
        if isinstance(value, str):
            cleaned = value.strip().rstrip("°px% ").strip()
            try:
                parsed = int(cleaned)
            except ValueError:
                return default
        else:
            try:
                parsed = int(value)
            except (TypeError, ValueError):
                return default
        if "choices" in spec:
            return parsed if parsed in spec["choices"] else default
        if "min" in spec:
            parsed = max(int(spec["min"]), parsed)
        if "max" in spec:
            parsed = min(int(spec["max"]), parsed)
        return parsed

    if stype == "hex_color":
        if isinstance(value, str):
            s = value.strip()
            if len(s) == 7 and s.startswith("#"):
                try:
                    int(s[1:], 16)
                    return s.lower()
                except ValueError:
                    pass
        return default

    if stype == "list_str":
        if isinstance(value, list):
            return [str(x) for x in value if isinstance(x, str) and x.strip()]
        return list(default)

    # stype == "str"
    s_val = str(value) if value is not None else str(default)
    if "choices" in spec:
        return s_val if s_val in spec["choices"] else default
    return s_val


def clamp_map_tile_dimension(value: Any, fallback: int = DEFAULT_MAP_TILE_WIDTH) -> int:
    """Clamps a map tile dimension (px) to the supported engine range."""
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = fallback
    return max(DEFAULT_MAP_TILE_SIZE_MIN, min(DEFAULT_MAP_TILE_SIZE_MAX, parsed))


def parse_tile_size_string(text: Any) -> Optional[Tuple[int, int]]:
    """Parses a 'WxH' / 'W×H' or single integer string into (width, height)."""
    if not isinstance(text, str):
        return None
    cleaned = text.strip().lower().replace("×", "x")
    if not cleaned:
        return None
    if "x" in cleaned:
        parts = cleaned.split("x", 1)
        try:
            w = clamp_map_tile_dimension(int(parts[0].strip()))
            h = clamp_map_tile_dimension(int(parts[1].strip()))
            return (w, h)
        except ValueError:
            return None
    try:
        v = clamp_map_tile_dimension(int(cleaned))
        return (v, v)
    except ValueError:
        return None


def get_config_dir() -> str:
    """Returns directory where persistent application configuration is stored."""
    env_dir = os.environ.get("TILESET_CONFIG_DIR")
    if env_dir:
        os.makedirs(env_dir, exist_ok=True)
        return env_dir
    if "unittest" in sys.modules or "pytest" in sys.modules:
        test_dir = os.path.join(tempfile.gettempdir(), "tileset_map_maker_test_config")
        os.makedirs(test_dir, exist_ok=True)
        return test_dir
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation)
    if not base or base == os.path.expanduser("~/.config"):
        base = os.path.expanduser("~/.config/tileset_map_maker")
    os.makedirs(base, exist_ok=True)
    return base


def get_default_config() -> Dict[str, Any]:
    """Returns safe default configuration for the application and tileset library."""
    return {
        "version": CONFIG_VERSION,
        "import_settings": {
            "default_tile_width": 32,
            "default_tile_height": 32,
            "default_margin_x": 0,
            "default_margin_y": 0,
            "default_spacing_x": 0,
            "default_spacing_y": 0,
            "default_start_x": 0,
            "default_start_y": 0,
            "skip_dialog_on_single": False,
        },
        "app_settings": {
            key: (list(spec["default"]) if isinstance(spec["default"], list) else spec["default"])
            for key, spec in APP_SETTING_SCHEMA.items()
        },
        "tileset_library": {
            "assets": [],
            "category_tree": {"name": "", "children": {}, "asset_ids": []},
            "active_asset_id": None,
            "expanded_folders": [],
        },
        "window_state": {
            "geometry": "",
            "state": "",
            "splitter_state": "",
        },
        "toolbar_layout": None,
    }


class ConfigManager:
    """
    Central manager for saving and loading application configuration,
    window layouts, global tileset import settings, and the persistent
    tileset library hierarchy.
    """

    def __init__(self, custom_config_path: Optional[str] = None, config_path: Optional[str] = None):
        target_path = custom_config_path or config_path
        if target_path:
            self.config_path = target_path
        else:
            self.config_path = os.path.join(get_config_dir(), "app_config.json")
        self.config_load_recovered = False
        self.config_load_error = ""
        self.corrupt_backup_path: Optional[str] = None
        self._corrupt_backup_source_signature: Optional[Tuple[int, int]] = None
        self.config_data = self.load()

    def _config_file_signature(self) -> Optional[Tuple[int, int]]:
        try:
            st = os.stat(self.config_path)
        except OSError:
            return None
        return (st.st_mtime_ns, st.st_size)

    def _config_file_is_valid(self) -> bool:
        """Returns True when the file on disk is readable JSON with a dict root."""
        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return isinstance(data, dict)
        except Exception:
            return False

    def _backup_corrupt_config(self, reason: str = "") -> Optional[str]:
        """
        Copies a broken configuration file to ``<name>.corrupt-<timestamp>.bak``
        before anything can overwrite it. Returns the backup path (or None on
        failure); reuses the existing backup when the source file is unchanged.
        """
        if not os.path.exists(self.config_path):
            return None
        signature = self._config_file_signature()
        if (
            self.corrupt_backup_path
            and self._corrupt_backup_source_signature == signature
            and os.path.exists(self.corrupt_backup_path)
        ):
            return self.corrupt_backup_path
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup_path = f"{self.config_path}.corrupt-{stamp}.bak"
        counter = 1
        while os.path.exists(backup_path):
            backup_path = f"{self.config_path}.corrupt-{stamp}-{counter}.bak"
            counter += 1
        try:
            shutil.copy2(self.config_path, backup_path)
        except OSError as exc:
            logger.error(
                "Failed to preserve corrupt configuration %s before overwrite: %s",
                self.config_path,
                exc,
            )
            return None
        self.corrupt_backup_path = backup_path
        self._corrupt_backup_source_signature = signature
        logger.error(
            "Preserved corrupt configuration %s as %s%s",
            self.config_path,
            backup_path,
            f" ({reason})" if reason else "",
        )
        return backup_path

    def load(self) -> Dict[str, Any]:
        """Loads configuration from JSON file safely with fallback to defaults."""
        defaults = get_default_config()
        self.config_load_recovered = False
        self.config_load_error = ""
        self.corrupt_backup_path = None
        self._corrupt_backup_source_signature = None
        if not os.path.exists(self.config_path):
            return defaults

        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            logger.error(f"Error reading configuration file ({e}), using default values.")
            self._backup_corrupt_config(str(e))
            self.config_load_recovered = True
            self.config_load_error = str(e)
            return defaults

        if not isinstance(data, dict):
            msg = f"invalid configuration root type: {type(data).__name__}"
            logger.error(f"Config file invalid ({msg}), restoring defaults.")
            self._backup_corrupt_config(msg)
            self.config_load_recovered = True
            self.config_load_error = msg
            return defaults

        try:
            # Merge with defaults
            merged = defaults.copy()
            for k, v in data.items():
                if isinstance(v, dict) and isinstance(merged.get(k), dict):
                    merged[k] = {**merged[k], **v}
                else:
                    merged[k] = v

            # Validate and sanitize app_settings against schema (handles upgrades & corruption)
            raw_app = merged.get("app_settings", {})
            if not isinstance(raw_app, dict):
                raw_app = {}
            sanitized_app: Dict[str, Any] = {}
            for key, spec in APP_SETTING_SCHEMA.items():
                if key in raw_app:
                    sanitized_app[key] = validate_app_setting(key, raw_app[key])
                else:
                    sanitized_app[key] = list(spec["default"]) if isinstance(spec["default"], list) else spec["default"]
            # Preserve any unknown future/plugin keys untouched
            for key, val in raw_app.items():
                if key not in sanitized_app:
                    sanitized_app[key] = val
            merged["app_settings"] = sanitized_app
            merged["version"] = CONFIG_VERSION
            return merged
        except Exception as e:
            logger.error(f"Error reading configuration file ({e}), using default values.")
            self._backup_corrupt_config(str(e))
            self.config_load_recovered = True
            self.config_load_error = str(e)
            return defaults

    def save(self) -> bool:
        """Atomically saves configuration to disk."""
        try:
            parent_dir = os.path.dirname(self.config_path)
            os.makedirs(parent_dir, exist_ok=True)

            # Never overwrite a broken config file without preserving a copy first.
            if os.path.exists(self.config_path) and not self._config_file_is_valid():
                if self._backup_corrupt_config("detected before save") is None:
                    logger.error(
                        "Refusing to overwrite corrupt configuration %s without a backup.",
                        self.config_path,
                    )
                    return False

            tmp_fd, tmp_path = tempfile.mkstemp(dir=parent_dir, prefix="cfg_", suffix=".tmp")
            with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
                json.dump(self.config_data, f, indent=2, ensure_ascii=False)

            os.replace(tmp_path, self.config_path)
            return True
        except Exception as e:
            logger.error(f"Error saving configuration to {self.config_path}: {e}")
            return False

    # -------------------------------------------------------------
    # Import Settings Accessors
    # -------------------------------------------------------------

    def get_import_settings(self) -> Dict[str, Any]:
        return self.config_data.get("import_settings", get_default_config()["import_settings"])

    def set_import_settings(
        self,
        tile_width: int = 32,
        tile_height: int = 32,
        margin_x: int = 0,
        margin_y: int = 0,
        spacing_x: int = 0,
        spacing_y: int = 0,
        start_x: int = 0,
        start_y: int = 0,
        skip_dialog_on_single: bool = False,
    ) -> None:
        self.config_data["import_settings"] = {
            "default_tile_width": max(4, tile_width),
            "default_tile_height": max(4, tile_height),
            "default_margin_x": max(0, margin_x),
            "default_margin_y": max(0, margin_y),
            "default_spacing_x": max(0, spacing_x),
            "default_spacing_y": max(0, spacing_y),
            "default_start_x": max(0, start_x),
            "default_start_y": max(0, start_y),
            "skip_dialog_on_single": skip_dialog_on_single,
        }
        self.save()

    # -------------------------------------------------------------
    # App Settings Accessors
    # -------------------------------------------------------------

    def get_app_settings(self) -> Dict[str, Any]:
        return self.config_data.get("app_settings", get_default_config()["app_settings"])

    def update_app_settings(self, updates: Dict[str, Any]) -> None:
        if "app_settings" not in self.config_data:
            self.config_data["app_settings"] = get_default_config()["app_settings"]
        validated = {k: validate_app_setting(k, v) for k, v in updates.items()}
        self.config_data["app_settings"].update(validated)
        self.save()

    def get_app_setting(self, key: str, default: Any = None) -> Any:
        app = self.get_app_settings()
        if key in app:
            return validate_app_setting(key, app[key])
        if default is not None:
            return default
        spec = APP_SETTING_SCHEMA.get(key)
        if spec is not None:
            return list(spec["default"]) if isinstance(spec["default"], list) else spec["default"]
        return None

    def set_app_setting(self, key: str, value: Any) -> None:
        self.update_app_settings({key: value})

    def get_recent_projects(self) -> List[str]:
        limit = int(self.get_app_setting("recent_projects_limit", 10))
        items = self.get_app_setting("recent_projects", [])
        if not isinstance(items, list):
            return []
        return [p for p in items if isinstance(p, str) and p.strip()][:limit]

    def add_recent_project(self, path: str) -> None:
        if not path or not isinstance(path, str):
            return
        norm = os.path.abspath(path)
        limit = int(self.get_app_setting("recent_projects_limit", 10))
        existing = [p for p in self.get_recent_projects() if os.path.abspath(p) != norm]
        updated = [norm] + existing
        self.update_app_settings({"recent_projects": updated[:limit], "last_project_path": norm})

    def migrate_from_qsettings(self, qsettings: Any) -> bool:
        """One-time migration of legacy QSettings preferences into ConfigManager."""
        if self.get_app_setting("_qsettings_migrated", False):
            return False
        updates: Dict[str, Any] = {"_qsettings_migrated": True}
        try:
            if qsettings.contains("grid_opacity"):
                updates["grid_opacity"] = qsettings.value("grid_opacity", 35, type=int)
            if qsettings.contains("show_grid"):
                updates["show_grid"] = qsettings.value("show_grid", True, type=bool)
            if qsettings.contains("show_hud"):
                updates["show_hud"] = qsettings.value("show_hud", False, type=bool)
            if qsettings.contains("render_checkerboard"):
                updates["checkerboard"] = qsettings.value("render_checkerboard", True, type=bool)
            if qsettings.contains("snap_default"):
                updates["snap_default"] = qsettings.value("snap_default", False, type=bool)
            if qsettings.contains("rot_step_idx"):
                rot_idx = qsettings.value("rot_step_idx", 0, type=int)
                rot_map = (90, 45, 15)
                if 0 <= rot_idx < len(rot_map):
                    updates["rotation_step"] = rot_map[rot_idx]
            if qsettings.contains("autosave_interval_idx"):
                as_idx = qsettings.value("autosave_interval_idx", 1, type=int)
                as_map = (1, 3, 5, 10, 0)
                if 0 <= as_idx < len(as_map):
                    updates["autosave_interval"] = as_map[as_idx]
            if qsettings.contains("status/show_diagnostics"):
                updates["show_diagnostics_status"] = qsettings.value("status/show_diagnostics", False, type=bool)
        except Exception as exc:
            logger.warning("QSettings migration skipped due to error: %s", exc)
        self.update_app_settings(updates)
        return True

    def reset_category(self, category: str) -> None:
        """Resets all preference keys in a single category to factory defaults.

        Never touches user projects, tileset library, Paths presets, or stamps.
        """
        if category == "tilesets":
            defaults_imp = get_default_config()["import_settings"]
            self.config_data["import_settings"] = dict(defaults_imp)
        updates: Dict[str, Any] = {}
        for key, spec in APP_SETTING_SCHEMA.items():
            if spec.get("category") == category:
                updates[key] = list(spec["default"]) if isinstance(spec["default"], list) else spec["default"]
        if updates or category == "tilesets":
            self.update_app_settings(updates)

    def reset_all_app_settings(self) -> None:
        """Resets all user preferences (app_settings + import_settings) to factory defaults.

        Preserves tileset_library, brush_settings, terrain_generator, window_state,
        and all user projects/assets.
        """
        self.config_data["import_settings"] = dict(get_default_config()["import_settings"])
        updates: Dict[str, Any] = {}
        for key, spec in APP_SETTING_SCHEMA.items():
            if spec.get("category") != "_internal":
                updates[key] = list(spec["default"]) if isinstance(spec["default"], list) else spec["default"]
        self.update_app_settings(updates)

    def export_preferences(self, file_path: str) -> bool:
        """Exports user preferences (app_settings + import_settings) to a portable JSON file."""
        try:
            export_app = {
                k: v
                for k, v in self.get_app_settings().items()
                if APP_SETTING_SCHEMA.get(k, {}).get("category") != "_internal"
            }
            payload = {
                "format": "tileset_map_maker_preferences",
                "version": CONFIG_VERSION,
                "app_settings": export_app,
                "import_settings": dict(self.get_import_settings()),
            }
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2, ensure_ascii=False)
            return True
        except Exception as exc:
            logger.error("Failed to export preferences to %s: %s", file_path, exc)
            return False

    def import_preferences(self, file_path: str) -> bool:
        """Imports and validates user preferences from a JSON file without touching user assets."""
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return False
            app_in = data.get("app_settings")
            if isinstance(app_in, dict):
                safe_updates = {
                    k: validate_app_setting(k, v)
                    for k, v in app_in.items()
                    if k in APP_SETTING_SCHEMA and APP_SETTING_SCHEMA[k].get("category") != "_internal"
                }
                if safe_updates:
                    self.config_data.setdefault("app_settings", {}).update(safe_updates)
            imp_in = data.get("import_settings")
            if isinstance(imp_in, dict):
                base_imp = dict(get_default_config()["import_settings"])
                for k in base_imp:
                    if k in imp_in:
                        if isinstance(base_imp[k], bool):
                            base_imp[k] = bool(imp_in[k])
                        else:
                            try:
                                base_imp[k] = max(0 if "width" not in k and "height" not in k else 4, int(imp_in[k]))
                            except (TypeError, ValueError):
                                pass
                self.config_data["import_settings"] = base_imp
            return self.save()
        except Exception as exc:
            logger.error("Failed to import preferences from %s: %s", file_path, exc)
            return False

    def get_last_project_path(self) -> str:
        path = self.get_app_settings().get("last_project_path", "")
        return path if isinstance(path, str) else ""

    def set_last_project_path(self, path: str) -> None:
        self.update_app_settings({"last_project_path": path or ""})

    # -------------------------------------------------------------
    # Window State Accessors
    # -------------------------------------------------------------

    def get_window_state(self) -> Dict[str, Any]:
        return self.config_data.get("window_state", get_default_config()["window_state"])

    def save_window_state(self, geometry_b64: str, state_b64: str, splitter_state_b64: str = "") -> None:
        self.config_data["window_state"] = {
            "geometry": geometry_b64,
            "state": state_b64,
            "splitter_state": splitter_state_b64,
        }
        self.save()

    # -------------------------------------------------------------
    # Toolbar Layout Persistence
    # -------------------------------------------------------------

    def get_toolbar_layout(self) -> Optional[Dict[str, Any]]:
        """Returns saved toolbar layout configuration or None."""
        return self.config_data.get("toolbar_layout")

    def save_toolbar_layout(self, layout_data: Dict[str, Any]) -> bool:
        """Saves toolbar layout configuration to persistent settings."""
        self.config_data["toolbar_layout"] = layout_data
        return self.save()

    # -------------------------------------------------------------
    # Tileset Library Persistence
    # -------------------------------------------------------------

    def save_tileset_library(
        self,
        asset_manager: Any,
        active_asset_id: Optional[str] = None,
        expanded_folders: Optional[List[str]] = None,
    ) -> bool:
        """Serializes all tileset assets, category tree and UI tree state."""
        from ..models.asset import AssetType

        tileset_assets = [
            a.to_dict()
            for a in asset_manager.assets.values()
            if a.asset_type == AssetType.TILESET
        ]

        previous = self.config_data.get("tileset_library")
        self.config_data["tileset_library"] = {
            "assets": tileset_assets,
            "category_tree": asset_manager.category_tree.to_dict(),
            "active_asset_id": active_asset_id,
            "expanded_folders": expanded_folders or [],
        }
        saved = False
        try:
            saved = self.save()
            return saved
        finally:
            if not saved:
                if previous is None:
                    self.config_data.pop("tileset_library", None)
                else:
                    self.config_data["tileset_library"] = previous

    def restore_tileset_library(
        self,
        asset_manager: Any,
    ) -> Tuple[Optional[str], List[str]]:
        """
        Restores saved tileset assets and category hierarchy into AssetManager.
        Returns (active_asset_id, expanded_folders).
        """
        from ..models.asset import Asset, AssetType
        from ..models.category import CategoryTree

        lib_data = self.config_data.get("tileset_library", {})
        assets_data = lib_data.get("assets", [])
        cat_data = lib_data.get("category_tree", {})
        active_id = lib_data.get("active_asset_id")
        expanded = lib_data.get("expanded_folders", [])

        # Restore categories
        if cat_data:
            asset_manager.category_tree = CategoryTree.from_dict(cat_data)
        else:
            asset_manager.category_tree = CategoryTree(seed_defaults=False)

        # Restore tileset assets — entries whose files are currently missing stay
        # registered (flagged as missing) so metadata, folders and relinking survive.
        for a_data in assets_data:
            if not isinstance(a_data, dict):
                continue
            fpath = a_data.get("file_path", "")
            file_exists = bool(fpath) and os.path.exists(fpath)
            asset = Asset.from_dict(a_data)
            asset.asset_type = AssetType.TILESET
            if file_exists:
                asset.file_info.pop("missing", None)
            else:
                asset.file_info["missing"] = True
            asset_manager.assets[asset.id] = asset
            if file_exists and asset.content_hash:
                asset_manager.hash_to_id[asset.content_hash] = asset.id

            # Ensure category node registers this asset ID (metadata/folders preserved)
            node = asset_manager.category_tree.add_category_path(asset.category_path)
            if asset.id not in node.asset_ids:
                node.asset_ids.append(asset.id)

        if hasattr(asset_manager, "invalidate_search_index"):
            asset_manager.invalidate_search_index()
        asset_manager.assets_changed.emit()
        asset_manager.categories_changed.emit()

        # Check if saved active asset actually exists
        if active_id and active_id not in asset_manager.assets:
            active_id = next(iter(asset_manager.assets.keys()), None)

        return active_id, expanded

    # -------------------------------------------------------------
    # AutoTile Ruleset Persistence
    # -------------------------------------------------------------

    def save_autotile_rules(self, autotile_engine: Any) -> bool:
        """Saves configured AutoTile rulesets to persistent configuration."""
        self.config_data["autotile_library"] = autotile_engine.to_dict()
        return self.save()

    def restore_autotile_rules(
        self, autotile_engine: Any, asset_manager: Optional[Any] = None
    ) -> None:
        """Restores configured AutoTile rulesets from configuration."""
        data = self.config_data.get("autotile_library")
        if data:
            autotile_engine.load_from_dict(data, asset_manager=asset_manager)

    # -------------------------------------------------------------
    # Brush Variants & Randomizer Persistence
    # -------------------------------------------------------------

    def save_brush_settings(self, brush_settings: Any) -> bool:
        """Saves brush randomizer configuration and variants to persistent settings."""
        if hasattr(brush_settings, "to_dict"):
            self.config_data["brush_settings"] = brush_settings.to_dict()
            return self.save()
        return False

    def restore_brush_settings(self, brush_settings: Any) -> None:
        """Restores brush randomizer configuration and variants from persistent settings."""
        data = self.config_data.get("brush_settings")
        if data and hasattr(brush_settings, "load_from_dict"):
            brush_settings.load_from_dict(data)
            brush_settings.auto_tile_enabled = False

    def save_terrain_generator(self, generator: Any) -> bool:
        self.config_data["terrain_generator"] = generator.to_dict()
        return self.save()

    def restore_terrain_generator(self, generator: Any) -> None:
        data = self.config_data.get("terrain_generator")
        if isinstance(data, dict):
            generator.load_from_dict(data)

    # -------------------------------------------------------------
    # Default Map Tile Size (separate from Tileset Import defaults)
    # -------------------------------------------------------------

    def get_default_map_tile_size(self) -> Tuple[int, int]:
        """Returns persisted (width, height) in px for newly created maps."""
        app_cfg = self.config_data.get("app_settings", {})
        raw_w = app_cfg.get("default_map_tile_width")
        raw_h = app_cfg.get("default_map_tile_height")
        if raw_w is not None and raw_h is not None:
            return (
                clamp_map_tile_dimension(raw_w, DEFAULT_MAP_TILE_WIDTH),
                clamp_map_tile_dimension(raw_h, DEFAULT_MAP_TILE_HEIGHT),
            )
        # Legacy fallback: parse app_settings["tile_size"] if present
        parsed = parse_tile_size_string(app_cfg.get("tile_size"))
        if parsed is not None:
            return parsed
        return (DEFAULT_MAP_TILE_WIDTH, DEFAULT_MAP_TILE_HEIGHT)

    def set_default_map_tile_size(self, width: int, height: int) -> bool:
        """Persists default (width, height) in px for new maps without mutating open maps."""
        w = clamp_map_tile_dimension(width, DEFAULT_MAP_TILE_WIDTH)
        h = clamp_map_tile_dimension(height, DEFAULT_MAP_TILE_HEIGHT)
        app_cfg = self.config_data.setdefault("app_settings", {})
        app_cfg["default_map_tile_width"] = w
        app_cfg["default_map_tile_height"] = h
        app_cfg["tile_size"] = f"{w}x{h}"
        return self.save()
