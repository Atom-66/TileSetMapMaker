# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""
Full-featured StampManager:
- Global (~/.tileset_map_maker_stamps.json) & Project-scoped (.tmmap) stamp libraries
- Safe atomic persistence & automatic v1 -> v2 migration
- Folders/subfolders, favorites, recents, search/filter/sort
- Approved multi-layer mapping cache per (project_id, stamp_id)
- Lazy cached pixel-art multi-layer thumbnail renderer
- Versioned JSON/ZIP import & export with zip-slip protection and conflict resolution
"""

import json
import logging
import os
import shutil
import tempfile
import uuid
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from PyQt6.QtCore import QObject, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap, QTransform

from ..models.stamp import STAMP_FORMAT_VERSION, StampPreset
from .manual_order import manual_order_key

logger = logging.getLogger("tileset_map_maker.stamp_manager")

STAMP_PACK_FORMAT = "tileset_map_maker_stamp_pack"
STAMP_PACK_VERSION = 1


class StampManager(QObject):
    """Manages global and project-scoped stamp libraries, folders, thumbnails, and import/export."""

    stamps_changed = pyqtSignal()
    active_stamp_changed = pyqtSignal(object)  # Optional[str] stamp_id

    def __init__(self, storage_path: Optional[str] = None, project: Optional[Any] = None):
        super().__init__()
        self.stamps: Dict[str, StampPreset] = {}
        self.folders: Set[str] = set()
        self.folder_order: Dict[str, List[str]] = {}
        self.recent_ids: List[str] = []
        self.active_stamp_id: Optional[str] = None
        self.storage_path: str = storage_path or os.path.expanduser("~/.tileset_map_maker_stamps.json")
        self._project: Optional[Any] = None

        # (project_id, stamp_id) -> {src_layer_idx: {"action": "map"|"create"|"skip", "target_layer_id": ...}}
        self._layer_mappings: Dict[Tuple[str, str], Dict[int, Dict[str, Any]]] = {}

        # (stamp_id, content_hash, size) -> QPixmap
        self._thumbnail_cache: Dict[Tuple[str, str, int], QPixmap] = {}

        self.load_from_disk()
        if project is not None:
            self.bind_project(project)

    # ------------------------------------------------------------------
    # Project binding (Project-scoped stamps)
    # ------------------------------------------------------------------
    def bind_project(self, project: Optional[Any]) -> None:
        """Loads project-scoped stamps from the bound Project while preserving global stamps."""
        # Remove previous project-scoped stamps from in-memory map
        for sid in [k for k, v in self.stamps.items() if v.scope == "project"]:
            del self.stamps[sid]
            self.invalidate_thumbnail(sid)

        self._project = project
        if project is not None and hasattr(project, "project_stamps"):
            for raw in getattr(project, "project_stamps", []):
                try:
                    preset = StampPreset.from_dict(raw)
                    preset.scope = "project"
                    self.stamps[preset.id] = preset
                    if preset.folder:
                        self.folders.add(preset.folder)
                except Exception as exc:
                    logger.warning("Skipping corrupt project stamp: %s", exc)

        if self.active_stamp_id not in self.stamps:
            self.active_stamp_id = next(iter(self.stamps.keys())) if self.stamps else None
        self.stamps_changed.emit()

    def _sync_project_stamps(self) -> None:
        if self._project is None or not hasattr(self._project, "project_stamps"):
            return
        self._project.project_stamps = [
            s.to_dict() for s in self.stamps.values() if s.scope == "project"
        ]
        self._project.is_modified = True

    def _persist_for_scope(self, scope: str) -> None:
        if scope == "project":
            self._sync_project_stamps()
        else:
            self.save_to_disk()

    # ------------------------------------------------------------------
    # Core CRUD & Selection
    # ------------------------------------------------------------------
    def add_stamp(self, preset: StampPreset, asset_manager: Optional[Any] = None) -> None:
        if asset_manager is not None:
            preset.update_asset_refs(asset_manager)
        if preset.folder:
            self.folders.add(preset.folder)
        is_new = preset.id not in self.stamps
        updated_scopes: Set[str] = set()
        if is_new and int(getattr(preset, "sort_order", 0) or 0) <= 0:
            updated_scopes = self._append_stamp_order(preset)
        self.stamps[preset.id] = preset
        self.active_stamp_id = preset.id
        self.invalidate_thumbnail(preset.id)
        all_scopes = updated_scopes | {preset.scope}
        if "global" in all_scopes or preset.scope == "global":
            self.save_to_disk()
        if "project" in all_scopes or preset.scope == "project":
            self._sync_project_stamps()
        self.stamps_changed.emit()
        self.active_stamp_changed.emit(self.active_stamp_id)

    def _append_stamp_order(self, preset: StampPreset) -> Set[str]:
        """Place ``preset`` at the end of its folder's manual order, normalizing old orders."""
        clean = self._normalize_folder(preset.folder)
        folder_stamps = [
            s for s in self.stamps.values()
            if s.id != preset.id and self._normalize_folder(s.folder) == clean
        ]
        folder_stamps.sort(key=lambda s: (manual_order_key(s.sort_order, s.name), s.id))
        updated_scopes: Set[str] = set()
        for index, existing in enumerate(folder_stamps, start=1):
            if existing.sort_order != index:
                existing.sort_order = index
                updated_scopes.add(existing.scope)
        preset.sort_order = len(folder_stamps) + 1
        return updated_scopes

    def update_stamp(self, preset: StampPreset, asset_manager: Optional[Any] = None) -> None:
        if asset_manager is not None:
            preset.update_asset_refs(asset_manager)
        if preset.folder:
            self.folders.add(preset.folder)
        self.stamps[preset.id] = preset
        self.invalidate_thumbnail(preset.id)
        self._persist_for_scope(preset.scope)
        self.stamps_changed.emit()

    def remove_stamp(self, stamp_id: str) -> bool:
        preset = self.stamps.get(stamp_id)
        if not preset:
            return False
        scope = preset.scope
        del self.stamps[stamp_id]
        self.invalidate_thumbnail(stamp_id)
        if stamp_id in self.recent_ids:
            self.recent_ids.remove(stamp_id)
        if self.active_stamp_id == stamp_id:
            self.active_stamp_id = next(iter(self.stamps.keys())) if self.stamps else None
            self.active_stamp_changed.emit(self.active_stamp_id)
        self._persist_for_scope(scope)
        self.stamps_changed.emit()
        return True

    def remove_stamps(self, stamp_ids: Sequence[str]) -> int:
        removed_scopes: Set[str] = set()
        count = 0
        for sid in list(stamp_ids):
            preset = self.stamps.pop(sid, None)
            if preset is None:
                continue
            removed_scopes.add(preset.scope)
            self.invalidate_thumbnail(sid)
            if sid in self.recent_ids:
                self.recent_ids.remove(sid)
            count += 1
        if count:
            if self.active_stamp_id not in self.stamps:
                self.active_stamp_id = next(iter(self.stamps.keys())) if self.stamps else None
                self.active_stamp_changed.emit(self.active_stamp_id)
            for scope in removed_scopes:
                self._persist_for_scope(scope)
            self.stamps_changed.emit()
        return count

    def rename_stamp(self, stamp_id: str, new_name: str) -> bool:
        preset = self.stamps.get(stamp_id)
        cleaned = new_name.strip()
        if not preset or not cleaned:
            return False
        preset.name = cleaned
        self._persist_for_scope(preset.scope)
        self.stamps_changed.emit()
        return True

    def duplicate_stamp(self, stamp_id: str, new_name: Optional[str] = None) -> Optional[StampPreset]:
        source = self.stamps.get(stamp_id)
        if not source:
            return None
        copy = source.clone(preserve_id=False, new_name=new_name or f"{source.name} (Copy)")
        self.add_stamp(copy)
        return copy

    def toggle_favorite(self, stamp_id: str) -> bool:
        preset = self.stamps.get(stamp_id)
        if not preset:
            return False
        preset.favorite = not preset.favorite
        self._persist_for_scope(preset.scope)
        self.stamps_changed.emit()
        return preset.favorite

    def mark_used(self, stamp_id: str) -> None:
        if stamp_id not in self.stamps:
            return
        if stamp_id in self.recent_ids:
            self.recent_ids.remove(stamp_id)
        self.recent_ids.insert(0, stamp_id)
        self.recent_ids = self.recent_ids[:30]

    def get_stamp(self, stamp_id: Optional[str]) -> Optional[StampPreset]:
        if not stamp_id:
            return None
        return self.stamps.get(stamp_id)

    def get_active_stamp(self) -> Optional[StampPreset]:
        return self.get_stamp(self.active_stamp_id)

    def set_active_stamp(self, stamp_id: Optional[str]) -> None:
        if stamp_id is not None and stamp_id not in self.stamps:
            return
        self.active_stamp_id = stamp_id
        self.active_stamp_changed.emit(stamp_id)
        self.stamps_changed.emit()

    # ------------------------------------------------------------------
    # Scope transfer (Global <-> Project)
    # ------------------------------------------------------------------
    def copy_to_scope(self, stamp_id: str, target_scope: str) -> Optional[StampPreset]:
        if target_scope not in ("global", "project"):
            return None
        if target_scope == "project" and self._project is None:
            return None
        src = self.stamps.get(stamp_id)
        if not src:
            return None
        cloned = src.clone(preserve_id=False)
        cloned.scope = target_scope
        self.add_stamp(cloned)
        return cloned

    def move_to_scope(self, stamp_id: str, target_scope: str) -> bool:
        if target_scope not in ("global", "project"):
            return False
        if target_scope == "project" and self._project is None:
            return False
        preset = self.stamps.get(stamp_id)
        if not preset or preset.scope == target_scope:
            return False
        old_scope = preset.scope
        preset.scope = target_scope
        self._persist_for_scope(old_scope)
        self._persist_for_scope(target_scope)
        self.stamps_changed.emit()
        return True

    # ------------------------------------------------------------------
    # Folders & Subfolders
    # ------------------------------------------------------------------
    @staticmethod
    def _normalize_folder(folder_path: str) -> str:
        cleaned = str(folder_path or "").replace("\\", "/")
        return "/".join(part.strip() for part in cleaned.split("/") if part.strip())

    @staticmethod
    def _folder_ancestors(folder_path: str) -> List[str]:
        clean = StampManager._normalize_folder(folder_path)
        if not clean:
            return []
        parts = clean.split("/")
        return ["/".join(parts[:idx]) for idx in range(1, len(parts) + 1)]

    def list_folders(self) -> List[str]:
        all_folders: Set[str] = set()
        sources = set(self.folders) | {s.folder for s in self.stamps.values() if s.folder}
        for raw in sources:
            for ancestor in self._folder_ancestors(raw):
                all_folders.add(ancestor)
        return sorted(all_folders)

    def _direct_folder_children(self, parent_path: str, all_folders: Optional[Set[str]] = None) -> List[str]:
        clean_parent = self._normalize_folder(parent_path)
        folders = all_folders if all_folders is not None else set(self.list_folders())
        children = []
        for raw in folders:
            clean = self._normalize_folder(raw)
            if not clean:
                continue
            parent = clean.rsplit("/", 1)[0] if "/" in clean else ""
            if parent == clean_parent:
                children.append(clean)
        return sorted(set(children), key=lambda p: p.rsplit("/", 1)[-1].casefold())

    def _sanitize_folder_order(self) -> None:
        folders = set(self.list_folders())
        parents: Dict[str, Set[str]] = {}
        for path in folders:
            parent = path.rsplit("/", 1)[0] if "/" in path else ""
            parents.setdefault(parent, set()).add(path)
        sanitized: Dict[str, List[str]] = {}
        for parent, children in parents.items():
            saved = self.folder_order.get(parent, []) if isinstance(self.folder_order, dict) else []
            ordered = [str(child) for child in saved if str(child) in children]
            for child in sorted(children, key=lambda p: p.rsplit("/", 1)[-1].casefold()):
                if child not in ordered:
                    ordered.append(child)
            if ordered:
                sanitized[parent] = ordered
        self.folder_order = sanitized

    def ordered_child_folders(self, parent_path: str) -> List[str]:
        """Return direct child folder paths in manual order (new folders at the end)."""
        self._sanitize_folder_order()
        clean_parent = self._normalize_folder(parent_path)
        return list(self.folder_order.get(clean_parent, []))

    @staticmethod
    def _remap_folder_path(path: str, mapping: Dict[str, str]) -> str:
        clean = StampManager._normalize_folder(path)
        for old, new in mapping.items():
            old_clean = StampManager._normalize_folder(old)
            new_clean = StampManager._normalize_folder(new)
            if not old_clean:
                continue
            if clean == old_clean or clean.startswith(old_clean + "/"):
                return new_clean + clean[len(old_clean):]
        return clean

    def _remap_folder_order(self, mapping: Dict[str, str]) -> None:
        remapped: Dict[str, List[str]] = {}
        for parent, children in self.folder_order.items():
            new_parent = self._remap_folder_path(parent, mapping) if parent else ""
            bucket = remapped.setdefault(new_parent, [])
            for child in children:
                new_child = self._remap_folder_path(child, mapping)
                if new_child and new_child not in bucket:
                    bucket.append(new_child)
        self.folder_order = remapped

    def _next_sort_order(self, folder: str, exclude_id: Optional[str] = None) -> int:
        clean = self._normalize_folder(folder)
        orders = [
            int(getattr(s, "sort_order", 0) or 0)
            for s in self.stamps.values()
            if s.id != exclude_id and self._normalize_folder(s.folder) == clean
        ]
        return (max(orders) + 1) if orders else 0

    def reorder_stamps(self, folder: str, ordered_ids: Sequence[str]) -> bool:
        """Persist manual order of stamps inside one folder."""
        clean = self._normalize_folder(folder)
        folder_stamps = [
            s for s in self.stamps.values()
            if self._normalize_folder(s.folder) == clean
        ]
        if not folder_stamps:
            return False
        existing_ids = {s.id for s in folder_stamps}
        requested = [str(sid) for sid in ordered_ids if str(sid) in existing_ids]
        requested = list(dict.fromkeys(requested))
        if not requested:
            return False
        base = sorted(
            folder_stamps,
            key=lambda s: (manual_order_key(s.sort_order, s.name), s.id),
        )
        base_ids = [s.id for s in base]
        remaining = [sid for sid in base_ids if sid not in requested]
        final_ids = requested + remaining
        scopes: Set[str] = set()
        for index, sid in enumerate(final_ids, start=1):
            preset = self.stamps[sid]
            preset.sort_order = index
            scopes.add(preset.scope)
        self.save_to_disk()
        if "project" in scopes:
            self._sync_project_stamps()
        self.stamps_changed.emit()
        return True

    def reorder_folders(self, parent_path: str, ordered_paths: Sequence[str]) -> bool:
        """Persist manual order of direct child folders under parent_path."""
        clean_parent = self._normalize_folder(parent_path)
        self._sanitize_folder_order()
        children = self._direct_folder_children(clean_parent)
        child_set = set(children)
        requested = [
            self._normalize_folder(path)
            for path in ordered_paths
            if self._normalize_folder(path) in child_set
        ]
        requested = list(dict.fromkeys(requested))
        if not requested:
            return False
        saved = list(self.folder_order.get(clean_parent, children))
        final = requested + [c for c in saved if c not in requested]
        for child in children:
            if child not in final:
                final.append(child)
        self.folder_order[clean_parent] = final
        self._sanitize_folder_order()
        self.save_to_disk()
        self.stamps_changed.emit()
        return True

    def create_folder(self, folder_path: str) -> str:
        cleaned = self._normalize_folder(folder_path)
        if not cleaned:
            return ""
        for ancestor in self._folder_ancestors(cleaned):
            self.folders.add(ancestor)
        self._sanitize_folder_order()
        self.save_to_disk()
        self.stamps_changed.emit()
        return cleaned

    def rename_folder(self, old_folder: str, new_folder: str) -> bool:
        old_clean = self._normalize_folder(old_folder)
        new_clean = self._normalize_folder(new_folder)
        if not old_clean or not new_clean or old_clean == new_clean:
            return False
        updated_scopes: Set[str] = set()
        new_folders: Set[str] = set()
        for f in self.folders:
            if f == old_clean:
                new_folders.add(new_clean)
            elif f.startswith(old_clean + "/"):
                new_folders.add(new_clean + f[len(old_clean):])
            else:
                new_folders.add(f)
        for ancestor in self._folder_ancestors(new_clean):
            new_folders.add(ancestor)
        self.folders = new_folders
        for s in self.stamps.values():
            if s.folder == old_clean:
                s.folder = new_clean
                updated_scopes.add(s.scope)
            elif s.folder.startswith(old_clean + "/"):
                s.folder = new_clean + s.folder[len(old_clean):]
                updated_scopes.add(s.scope)
        self._remap_folder_order({old_clean: new_clean})
        self._sanitize_folder_order()
        self.save_to_disk()
        if "project" in updated_scopes:
            self._sync_project_stamps()
        self.stamps_changed.emit()
        return True

    def delete_folder(self, folder_path: str) -> None:
        clean = self._normalize_folder(folder_path)
        if not clean:
            return
        self.folders = {f for f in self.folders if f != clean and not f.startswith(clean + "/")}
        updated_scopes: Set[str] = set()
        for s in self.stamps.values():
            if s.folder == clean or s.folder.startswith(clean + "/"):
                s.folder = ""
                updated_scopes.add(s.scope)
                s.sort_order = 0
        self._sanitize_folder_order()
        self.save_to_disk()
        if "project" in updated_scopes:
            self._sync_project_stamps()
        self.stamps_changed.emit()

    def move_stamp_to_folder(self, stamp_id: str, folder_path: str) -> bool:
        return self.move_stamps_to_folder([stamp_id], folder_path)

    def move_stamps_to_folder(self, stamp_ids: Sequence[str], folder_path: str) -> bool:
        unique_ids = list(dict.fromkeys(str(sid) for sid in stamp_ids if sid))
        if not unique_ids:
            return False
        found = [self.stamps[sid] for sid in unique_ids if sid in self.stamps]
        if not found:
            return False
        clean = self._normalize_folder(folder_path)
        changed_presets = [p for p in found if p.folder != clean]
        needs_persist = bool(changed_presets)
        if clean:
            for ancestor in self._folder_ancestors(clean):
                if ancestor not in self.folders:
                    self.folders.add(ancestor)
                    needs_persist = True
        if not needs_persist:
            return True
        scopes: Set[str] = set()
        folder_stamps = [
            s for s in self.stamps.values()
            if s.id not in set(unique_ids)
            and self._normalize_folder(s.folder) == clean
        ]
        folder_stamps.sort(key=lambda s: (manual_order_key(s.sort_order, s.name), s.id))
        for index, existing in enumerate(folder_stamps, start=1):
            if existing.sort_order != index:
                existing.sort_order = index
                scopes.add(existing.scope)
        next_order = len(folder_stamps) + 1
        for preset in found:
            if preset.folder != clean:
                preset.folder = clean
                preset.sort_order = next_order
                next_order += 1
                scopes.add(preset.scope)
        self._sanitize_folder_order()
        self.save_to_disk()
        if "project" in scopes:
            self._sync_project_stamps()
        self.stamps_changed.emit()
        return True

    def move_folder(self, old_path: str, destination: str) -> Optional[str]:
        """Moves a folder (with its subtree) into destination, rejecting self/descendant drops."""
        old_clean = self._normalize_folder(old_path)
        dest_clean = self._normalize_folder(destination)
        if not old_clean:
            return None
        if dest_clean == old_clean or dest_clean.startswith(old_clean + "/"):
            return None
        leaf = old_clean.rsplit("/", 1)[-1]
        new_path = f"{dest_clean}/{leaf}" if dest_clean else leaf
        if new_path == old_clean:
            return old_clean
        existing = set(self.list_folders())
        if old_clean not in existing:
            return None
        if dest_clean and dest_clean not in existing:
            return None
        if new_path in existing:
            return None
        remapped: Set[str] = set()
        for raw in self.folders:
            f = self._normalize_folder(raw)
            if f == old_clean:
                remapped.add(new_path)
            elif f.startswith(old_clean + "/"):
                remapped.add(new_path + f[len(old_clean):])
            elif f:
                remapped.add(f)
        for ancestor in self._folder_ancestors(new_path):
            remapped.add(ancestor)
        self.folders = remapped
        updated_scopes: Set[str] = set()
        for preset in self.stamps.values():
            if preset.folder == old_clean:
                preset.folder = new_path
                updated_scopes.add(preset.scope)
            elif preset.folder.startswith(old_clean + "/"):
                preset.folder = new_path + preset.folder[len(old_clean):]
                updated_scopes.add(preset.scope)
        self._remap_folder_order({old_clean: new_path})
        self._sanitize_folder_order()
        self.save_to_disk()
        if "project" in updated_scopes:
            self._sync_project_stamps()
        self.stamps_changed.emit()
        return new_path

    # ------------------------------------------------------------------
    # Search / Filter / Sort
    # ------------------------------------------------------------------
    def query_stamps(
        self,
        *,
        search: str = "",
        scope: str = "all",  # "all", "global", "project"
        folder: Optional[str] = None,  # None = any, "" = root only, "Nature" = prefix match
        favorites_only: bool = False,
        recent_only: bool = False,
        sort_by: str = "name",  # "name", "size", "layers", "recent"
    ) -> List[StampPreset]:
        q = search.strip().lower()
        results: List[StampPreset] = []
        recent_rank = {sid: idx for idx, sid in enumerate(self.recent_ids)}

        for s in self.stamps.values():
            if scope in ("global", "project") and s.scope != scope:
                continue
            if favorites_only and not s.favorite:
                continue
            if recent_only and s.id not in recent_rank:
                continue
            if folder is not None:
                if folder == "":
                    if s.folder != "":
                        continue
                else:
                    if s.folder != folder and not s.folder.startswith(folder + "/"):
                        continue
            if q:
                haystack = " ".join([s.name, s.folder, s.description, " ".join(s.tags)]).lower()
                if q not in haystack:
                    continue
            results.append(s)

        if sort_by == "custom":
            folder_ranks: Dict[str, int] = {}
            counter = 0

            def walk(parent: str) -> None:
                nonlocal counter
                for child in self.ordered_child_folders(parent):
                    folder_ranks[child] = counter
                    counter += 1
                    walk(child)

            walk("")
            results.sort(
                key=lambda s: (
                    folder_ranks.get(self._normalize_folder(s.folder), 10**6),
                    manual_order_key(s.sort_order, s.name),
                    s.id,
                )
            )
        elif sort_by == "size":
            results.sort(key=lambda s: (-(s.width * s.height), s.name.lower()))
        elif sort_by == "layers":
            results.sort(key=lambda s: (-s.layer_count, s.name.lower()))
        elif sort_by == "recent":
            results.sort(key=lambda s: (recent_rank.get(s.id, 99999), s.name.lower()))
        else:
            results.sort(key=lambda s: (not s.favorite, s.name.lower()))
        return results

    # ------------------------------------------------------------------
    # Approved Multi-Layer Mapping Cache
    # ------------------------------------------------------------------
    def get_layer_mapping(self, project_id: str, stamp_id: str) -> Optional[Dict[int, Dict[str, Any]]]:
        mapping = self._layer_mappings.get((project_id, stamp_id))
        return {k: dict(v) for k, v in mapping.items()} if mapping is not None else None

    def set_layer_mapping(
        self, project_id: str, stamp_id: str, mapping: Dict[int, Dict[str, Any]]
    ) -> None:
        self._layer_mappings[(project_id, stamp_id)] = {k: dict(v) for k, v in mapping.items()}

    # ------------------------------------------------------------------
    # Project container serialization (folder ordering)
    # ------------------------------------------------------------------
    def to_dict(self) -> Dict[str, Any]:
        self._sanitize_folder_order()
        return {
            "folders": sorted(self.folders),
            "folder_order": {
                parent: list(children)
                for parent, children in self.folder_order.items()
            },
        }

    def merge_from_dict(self, data: Dict[str, Any]) -> None:
        if not isinstance(data, dict):
            return
        for raw in data.get("folders", []) or []:
            if isinstance(raw, str) and raw.strip():
                self.folders.add(raw.strip("/"))
        saved = data.get("folder_order", {})
        if isinstance(saved, dict):
            merged: Dict[str, List[str]] = dict(self.folder_order)
            for parent, children in saved.items():
                if not isinstance(children, list):
                    continue
                clean_parent = self._normalize_folder(str(parent))
                parsed = [
                    self._normalize_folder(str(child))
                    for child in children
                    if self._normalize_folder(str(child))
                ]
                if parsed:
                    current = [
                        child for child in merged.get(clean_parent, [])
                        if child not in parsed
                    ]
                    merged[clean_parent] = parsed + current
            self.folder_order = merged
        self._sanitize_folder_order()
        self.stamps_changed.emit()

    # ------------------------------------------------------------------
    # Atomic Disk Persistence & v1 -> v2 Migration
    # ------------------------------------------------------------------
    def save_to_disk(self) -> None:
        """Atomically writes global stamps, folders, folder order, and recents to disk."""
        try:
            self._sanitize_folder_order()
            global_stamps = [s.to_dict() for s in self.stamps.values() if s.scope == "global"]
            payload = {
                "format_version": STAMP_FORMAT_VERSION,
                "folders": sorted(self.folders),
                "folder_order": {
                    parent: list(children)
                    for parent, children in self.folder_order.items()
                },
                "recent_ids": [sid for sid in self.recent_ids if sid in self.stamps],
                "stamps": global_stamps,
            }
            target = Path(self.storage_path).resolve()
            target.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_path = tempfile.mkstemp(dir=str(target.parent), prefix=".stamps_", suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(payload, f, indent=2, ensure_ascii=False)
                os.replace(tmp_path, target)
            except Exception:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
                raise
        except Exception as e:
            logger.error("Failed to save stamps: %s", e)

    def load_from_disk(self) -> None:
        """Loads v2 dict or legacy v1 list safely without crashing on individual corrupt items."""
        if not os.path.exists(self.storage_path):
            return
        try:
            with open(self.storage_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            logger.error("Failed to read stamps file %s: %s", self.storage_path, e)
            return

        # Keep existing project-scoped stamps if any
        for sid in [k for k, v in self.stamps.items() if v.scope == "global"]:
            del self.stamps[sid]

        raw_stamps: List[Any] = []
        migrated_from_v1 = False

        if isinstance(data, list):
            # Legacy v1 format: plain JSON list of stamp dicts
            raw_stamps = data
            migrated_from_v1 = True
        elif isinstance(data, dict):
            raw_stamps = data.get("stamps", []) if isinstance(data.get("stamps"), list) else []
            for f_name in data.get("folders", []):
                if isinstance(f_name, str) and f_name.strip():
                    self.folders.add(f_name.strip("/"))
            raw_folder_order = data.get("folder_order", {})
            if isinstance(raw_folder_order, dict):
                parsed_order: Dict[str, List[str]] = {}
                for parent, children in raw_folder_order.items():
                    if not isinstance(children, list):
                        continue
                    clean_parent = self._normalize_folder(str(parent))
                    parsed_children = [
                        self._normalize_folder(str(child))
                        for child in children
                        if self._normalize_folder(str(child))
                    ]
                    if parsed_children:
                        parsed_order[clean_parent] = parsed_children
                self.folder_order = parsed_order
            self.recent_ids = [str(sid) for sid in data.get("recent_ids", []) if isinstance(sid, str)]
        else:
            logger.warning("Unexpected stamp library format in %s", self.storage_path)
            return

        for s_data in raw_stamps:
            try:
                preset = StampPreset.from_dict(s_data)
                preset.scope = "global"
                self.stamps[preset.id] = preset
                if preset.folder:
                    self.folders.add(preset.folder)
            except Exception as exc:
                logger.warning("Skipping corrupted stamp entry: %s", exc)

        if self.stamps and not self.active_stamp_id:
            self.active_stamp_id = next(iter(self.stamps.keys()))

        # Safe backup + upgrade only if v1 loaded cleanly
        if migrated_from_v1 and self.stamps:
            backup_path = f"{self.storage_path}.v1.bak"
            if not os.path.exists(backup_path):
                try:
                    shutil.copy2(self.storage_path, backup_path)
                except Exception:
                    pass
            self.save_to_disk()

        self.stamps_changed.emit()

    # ------------------------------------------------------------------
    # Versioned Export / Import (JSON & ZIP with zip-slip protection)
    # ------------------------------------------------------------------
    def export_stamps(
        self,
        stamp_ids: Sequence[str],
        output_path: str,
        *,
        asset_manager: Optional[Any] = None,
        include_tilesets: bool = False,
        license_notice: str = "User-exported TileSet Map Maker stamp pack.",
    ) -> int:
        selected = [self.stamps[sid] for sid in stamp_ids if sid in self.stamps]
        if not selected:
            raise ValueError("No stamps selected for export.")

        for s in selected:
            if asset_manager is not None:
                s.update_asset_refs(asset_manager)

        pack_meta: Dict[str, Any] = {
            "pack_format": STAMP_PACK_FORMAT,
            "pack_version": STAMP_PACK_VERSION,
            "stamp_format_version": STAMP_FORMAT_VERSION,
            "license_notice": license_notice,
            "stamps": [s.to_dict() for s in selected],
            "bundled_assets": {},
        }

        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)

        if out.suffix.lower() == ".zip":
            with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                if include_tilesets and asset_manager is not None:
                    seen_assets: Set[str] = set()
                    for s in selected:
                        for aid in s.referenced_asset_ids():
                            if aid in seen_assets:
                                continue
                            seen_assets.add(aid)
                            asset = asset_manager.get_asset(aid)
                            if asset and getattr(asset, "file_path", "") and os.path.isfile(asset.file_path):
                                safe_name = f"{aid}_{os.path.basename(asset.file_path)}"
                                zf.write(asset.file_path, arcname=f"tilesets/{safe_name}")
                                pack_meta["bundled_assets"][aid] = {
                                    "arcname": f"tilesets/{safe_name}",
                                    "name": asset.name,
                                    "tile_size": getattr(getattr(asset, "tileset_config", None), "tile_width", s.tile_size),
                                }
                zf.writestr("stamps.json", json.dumps(pack_meta, indent=2, ensure_ascii=False))
                zf.writestr("LICENSE_NOTICE.txt", license_notice + "\n")
        else:
            fd, tmp = tempfile.mkstemp(dir=str(out.parent), prefix=".export_", suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(pack_meta, f, indent=2, ensure_ascii=False)
                os.replace(tmp, out)
            except Exception:
                if os.path.exists(tmp):
                    os.unlink(tmp)
                raise

        return len(selected)

    def import_stamps(
        self,
        input_path: str,
        *,
        conflict_policy: str = "rename",  # "skip", "rename", "overwrite"
        target_scope: str = "global",
        asset_manager: Optional[Any] = None,
        project_tile_size: Optional[int] = None,
        extract_assets_dir: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Imports stamps from a .json or .zip stamp pack with full validation and zip-slip protection.
        Returns summary dict: imported, skipped, renamed, overwritten, missing_assets, tile_size_warnings, errors.
        """
        summary: Dict[str, Any] = {
            "imported": 0,
            "skipped": 0,
            "renamed": 0,
            "overwritten": 0,
            "missing_assets": [],
            "tile_size_warnings": [],
            "errors": [],
        }
        src = Path(input_path)
        if not src.is_file():
            raise FileNotFoundError(f"Stamp file not found: {input_path}")

        data: Any = None
        if src.suffix.lower() == ".zip":
            with zipfile.ZipFile(src, "r") as zf:
                # Zip-slip path traversal validation on every member
                for member in zf.infolist():
                    member_path = Path(member.filename)
                    if member_path.is_absolute() or ".." in member_path.parts:
                        raise ValueError(f"Unsafe path in stamp archive: {member.filename!r}")
                if "stamps.json" not in zf.namelist():
                    raise ValueError("Invalid stamp archive: missing stamps.json")
                data = json.loads(zf.read("stamps.json").decode("utf-8"))

                # Optionally extract bundled tilesets safely into extract_assets_dir
                bundled = data.get("bundled_assets", {}) if isinstance(data, dict) else {}
                if bundled and extract_assets_dir and asset_manager is not None:
                    dest_root = Path(extract_assets_dir).resolve()
                    dest_root.mkdir(parents=True, exist_ok=True)
                    for aid, info in bundled.items():
                        if asset_manager.get_asset(aid) is not None:
                            continue
                        arcname = info.get("arcname", "")
                        if arcname in zf.namelist():
                            dest_file = (dest_root / os.path.basename(arcname)).resolve()
                            if not str(dest_file).startswith(str(dest_root)):
                                raise ValueError(f"Unsafe extraction path: {arcname!r}")
                            dest_file.write_bytes(zf.read(arcname))
                            asset_manager.import_single_file(str(dest_file))
        else:
            with open(src, "r", encoding="utf-8") as f:
                data = json.load(f)

        if isinstance(data, dict):
            pack_ver = data.get("pack_version")
            if pack_ver is not None and int(pack_ver) > STAMP_PACK_VERSION:
                raise ValueError(f"Unsupported stamp pack version: {pack_ver}")
            raw_list = data.get("stamps", [])
        elif isinstance(data, list):
            raw_list = data
        else:
            raise ValueError("Invalid stamp file format.")

        existing_names = {s.name.lower(): s.id for s in self.stamps.values()}
        touched_scopes: Set[str] = set()

        for raw in raw_list:
            try:
                preset = StampPreset.from_dict(raw)
            except Exception as exc:
                summary["errors"].append(str(exc))
                continue

            if preset.format_version > STAMP_FORMAT_VERSION:
                summary["errors"].append(
                    f"Unsupported stamp format version {preset.format_version} for '{preset.name}'"
                )
                continue

            preset.scope = target_scope if target_scope in ("global", "project") else "global"
            if preset.scope == "project" and self._project is None:
                preset.scope = "global"

            id_conflict = preset.id in self.stamps
            name_conflict = preset.name.lower() in existing_names and existing_names[preset.name.lower()] != preset.id

            if id_conflict or name_conflict:
                if conflict_policy == "skip":
                    summary["skipped"] += 1
                    continue
                elif conflict_policy == "rename":
                    preset.id = str(uuid.uuid4())
                    base = preset.name
                    idx = 2
                    while f"{base} ({idx})".lower() in existing_names:
                        idx += 1
                    preset.name = f"{base} ({idx})"
                    summary["renamed"] += 1
                elif conflict_policy == "overwrite":
                    summary["overwritten"] += 1

            # Check missing tilesets & tile size mismatches
            if asset_manager is not None:
                for aid in sorted(preset.referenced_asset_ids()):
                    if asset_manager.get_asset(aid) is None:
                        ref_name = preset.asset_refs.get(aid, {}).get("name", aid)
                        if ref_name not in summary["missing_assets"]:
                            summary["missing_assets"].append(ref_name)

            if project_tile_size is not None and preset.tile_size != project_tile_size:
                summary["tile_size_warnings"].append(
                    f"{preset.name} ({preset.tile_size}px != {project_tile_size}px)"
                )

            if preset.sort_order <= 0:
                self.stamps[preset.id] = preset
                updated_scopes = self._append_stamp_order(preset)
                for scope_name in updated_scopes:
                    touched_scopes.add(scope_name)
            else:
                self.stamps[preset.id] = preset
            existing_names[preset.name.lower()] = preset.id
            if preset.folder:
                self.folders.add(preset.folder)
            self.invalidate_thumbnail(preset.id)
            touched_scopes.add(preset.scope)
            summary["imported"] += 1

        for sc in touched_scopes:
            self._persist_for_scope(sc)
        if summary["imported"]:
            self.stamps_changed.emit()

        return summary

    # ------------------------------------------------------------------
    # Lazy Cached Multi-Layer Pixel-Art Thumbnail Rendering
    # ------------------------------------------------------------------
    def invalidate_thumbnail(self, stamp_id: str) -> None:
        stale = [key for key in self._thumbnail_cache if key[0] == stamp_id]
        for key in stale:
            del self._thumbnail_cache[key]

    def invalidate_all_thumbnails(self) -> None:
        self._thumbnail_cache.clear()

    def get_thumbnail(
        self,
        stamp_id: str,
        asset_manager: Optional[Any],
        size: int = 64,
    ) -> QPixmap:
        preset = self.stamps.get(stamp_id)
        if preset is None:
            pm = QPixmap(size, size)
            pm.fill(Qt.GlobalColor.transparent)
            return pm

        cache_key = (stamp_id, preset.content_hash(), size)
        cached = self._thumbnail_cache.get(cache_key)
        if cached is not None and not cached.isNull():
            return cached

        pm = self.render_preset_thumbnail(preset, asset_manager, size=size)
        # Bound cache memory for huge libraries
        if len(self._thumbnail_cache) > 512:
            self._thumbnail_cache.clear()
        self._thumbnail_cache[cache_key] = pm
        return pm

    @staticmethod
    def render_preset_thumbnail(
        preset: StampPreset,
        asset_manager: Optional[Any],
        size: int = 64,
        show_anchor: bool = False,
    ) -> QPixmap:
        """Renders crisp, aspect-preserving, multi-layer pixel-art thumbnail with transparency."""
        ts = max(1, preset.tile_size)
        raw_w = max(1, preset.width * ts)
        raw_h = max(1, preset.height * ts)

        canvas_img = QImage(raw_w, raw_h, QImage.Format.Format_ARGB32_Premultiplied)
        canvas_img.fill(Qt.GlobalColor.transparent)

        painter = QPainter(canvas_img)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)

        # Render layers bottom-to-top preserving order and opacity
        for layer in preset.layers:
            if not getattr(layer, "visible", True):
                continue
            painter.save()
            painter.setOpacity(max(0.0, min(1.0, layer.opacity)))
            for (c, r), item in layer.items.items():
                if not (0 <= c < preset.width and 0 <= r < preset.height):
                    continue
                pix = None
                if (
                    asset_manager is not None
                    and item.asset_id
                    and (
                        asset_manager.get_asset(item.asset_id) is not None
                        or item.asset_id in asset_manager.rpg_autotiles
                    )
                ):
                    sheet = asset_manager.get_pixmap(item.asset_id)
                    if sheet is not None and not sheet.isNull():
                        if item.source_w > 0 and item.source_h > 0 and (
                            item.source_x + item.source_w <= sheet.width()
                            and item.source_y + item.source_h <= sheet.height()
                        ):
                            pix = sheet.copy(item.source_x, item.source_y, item.source_w, item.source_h)
                        else:
                            pix = sheet

                target_rect = QRectF(c * ts, r * ts, ts, ts)
                if pix is not None and not pix.isNull():
                    if item.rotation or item.flip_x or item.flip_y:
                        t = QTransform()
                        t.scale(-1.0 if item.flip_x else 1.0, -1.0 if item.flip_y else 1.0)
                        if item.rotation:
                            t.rotate(item.rotation)
                        pix = pix.transformed(t, Qt.TransformationMode.FastTransformation)
                    painter.drawPixmap(target_rect, pix, QRectF(pix.rect()))
                else:
                    # Missing tileset placeholder (distinct magenta/dark checker, never random art)
                    painter.fillRect(target_rect, QColor(180, 40, 120, 180))
            painter.restore()

        if show_anchor:
            ac, ar = preset.anchor
            painter.setPen(QColor("#b7f38a"))
            painter.drawRect(int(ac * ts + 1), int(ar * ts + 1), max(1, ts - 2), max(1, ts - 2))

        painter.end()

        # Scale crisp pixel-art preserving aspect ratio onto transparent square
        out_pm = QPixmap(size, size)
        out_pm.fill(Qt.GlobalColor.transparent)
        scale = min((size - 4) / raw_w, (size - 4) / raw_h)
        scaled_w = max(1, int(round(raw_w * scale)))
        scaled_h = max(1, int(round(raw_h * scale)))
        scaled = QPixmap.fromImage(canvas_img).scaled(
            scaled_w,
            scaled_h,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )
        p_out = QPainter(out_pm)
        p_out.drawPixmap((size - scaled_w) // 2, (size - scaled_h) // 2, scaled)
        p_out.end()
        return out_pm
