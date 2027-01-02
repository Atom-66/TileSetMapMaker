# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import hashlib
import json
import logging
import os
import copy
import shutil
import stat
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from typing import Optional, List, Dict, Any
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtCore import Qt
from PIL import Image

from ..models.project import Project
from .asset_manager import (
    AssetManager,
    EmbeddedResourceProvider,
    MAX_EMBEDDED_RESOURCE_BYTES,
    is_safe_archive_member,
)
from .autotile_engine import AutoTileEngine
from .render_engine import RenderEngine, RenderOptions
from .external_formats import (
    ExternalFormatError,
    TiledTMX,
    is_cross_platform_abs_path,
    resolve_safe_asset_path,
    safe_relative_asset_path,
)
from .schema import PROJECT_JSON_SCHEMA, schema_errors
from .localization import tr
from ..version import PROJECT_SCHEMA_VERSION

MANIFEST_MEMBER = "manifest.json"
MAX_MANIFEST_BYTES = 64 * 1024 * 1024  # 64 MB safety cap for manifest.json
PORTABLE_CONTAINER_VERSION = "2.0"


class ProjectIO:
    """Handles project file serialization/deserialization and PNG exports."""

    FILE_VERSION = PROJECT_SCHEMA_VERSION
    BACKUP_SUFFIX = ".bak"
    _last_error: Optional[str] = None

    @classmethod
    def get_last_error(cls) -> Optional[str]:
        """Return the most recent actionable project I/O error."""
        return cls._last_error

    @classmethod
    def _set_error(cls, message: str) -> None:
        cls._last_error = message
        logging.getLogger(__name__).error(message)

    @staticmethod
    def _validate_and_migrate(data: Any) -> Dict[str, Any]:
        if not isinstance(data, dict):
            raise ValueError("Plik projektu musi zawierać obiekt JSON.")

        version = data.get("version")
        if version not in (None, ProjectIO.FILE_VERSION, "2.0"):
            raise ValueError(f"Nieobsługiwana wersja pliku projektu: {version!r}.")

        # Older files may contain the project payload at the top level.
        if "project" not in data and ("maps" in data or "layers" in data):
            data = {"version": ProjectIO.FILE_VERSION, "project": data}

        project_data = data.get("project")
        if not isinstance(project_data, dict):
            raise ValueError("Brak sekcji 'project' w pliku projektu.")
        if not (isinstance(project_data.get("maps"), list) or
                isinstance(project_data.get("layers"), list)):
            raise ValueError("Sekcja 'project' nie zawiera map ani warstw.")
        return data

    @staticmethod
    def _atomic_write(file_path: str, data: Dict[str, Any]) -> None:
        base_dir = os.path.dirname(os.path.abspath(file_path))
        os.makedirs(base_dir, exist_ok=True)
        fd, temp_path = tempfile.mkstemp(
            dir=base_dir, prefix=f".{os.path.basename(file_path)}.", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())

            if os.path.exists(file_path):
                shutil.copy2(file_path, f"{file_path}{ProjectIO.BACKUP_SUFFIX}")
            os.replace(temp_path, file_path)
            try:
                dir_fd = os.open(base_dir, os.O_RDONLY)
                try:
                    os.fsync(dir_fd)
                finally:
                    os.close(dir_fd)
            except OSError:
                pass
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    @staticmethod
    def _atomic_write_zip(
        file_path: str,
        manifest_data: Dict[str, Any],
        embedded_blobs: Dict[str, bytes],
    ) -> None:
        """Atomically writes a portable .tmmap v2 ZIP container with fsync and .bak backup."""
        base_dir = os.path.dirname(os.path.abspath(file_path))
        os.makedirs(base_dir, exist_ok=True)
        fd, temp_path = tempfile.mkstemp(
            dir=base_dir, prefix=f".{os.path.basename(file_path)}.", suffix=".tmp"
        )
        os.close(fd)
        try:
            manifest_bytes = json.dumps(
                manifest_data, indent=2, ensure_ascii=False
            ).encode("utf-8")
            with zipfile.ZipFile(temp_path, "w") as zf:
                zf.writestr(
                    MANIFEST_MEMBER,
                    manifest_bytes,
                    compress_type=zipfile.ZIP_DEFLATED,
                )
                for member_name, blob in sorted(embedded_blobs.items()):
                    zf.writestr(
                        member_name,
                        blob,
                        compress_type=zipfile.ZIP_STORED,
                    )
            with open(temp_path, "rb+") as handle:
                handle.flush()
                os.fsync(handle.fileno())

            if os.path.exists(file_path):
                shutil.copy2(file_path, f"{file_path}{ProjectIO.BACKUP_SUFFIX}")
            os.replace(temp_path, file_path)
            try:
                dir_fd = os.open(base_dir, os.O_RDONLY)
                try:
                    os.fsync(dir_fd)
                finally:
                    os.close(dir_fd)
            except OSError:
                pass
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    @staticmethod
    def _validate_zip_container(file_path: str) -> Dict[str, Any]:
        """Validates a .tmmap v2 ZIP container against path traversal, symlinks, and zip bombs."""
        with zipfile.ZipFile(file_path, "r") as zf:
            has_manifest = False
            for info in zf.infolist():
                if info.is_dir():
                    continue
                unix_mode = (info.external_attr >> 16) & 0xFFFF
                if stat.S_ISLNK(unix_mode):
                    raise ValueError(f"Symlink entry not allowed in .tmmap archive: {info.filename!r}")
                if not is_safe_archive_member(info.filename):
                    raise ValueError(f"Unsafe member path in .tmmap archive: {info.filename!r}")
                if info.filename == MANIFEST_MEMBER:
                    if info.file_size > MAX_MANIFEST_BYTES:
                        raise ValueError("Project manifest exceeds safety size limit.")
                    has_manifest = True
                elif info.file_size > MAX_EMBEDDED_RESOURCE_BYTES:
                    raise ValueError(
                        f"Embedded resource exceeds safety size limit: {info.filename!r}"
                    )
            if not has_manifest:
                raise ValueError("Missing manifest.json inside .tmmap container.")
            raw_manifest = zf.read(MANIFEST_MEMBER)
            return json.loads(raw_manifest.decode("utf-8"))

    @staticmethod
    def save_project(
        project: Project,
        asset_manager: AssetManager,
        file_path: str,
        autotile_engine: Optional[Any] = None,
        stamp_manager: Optional[Any] = None,
        bind_live_state: bool = True,
    ) -> bool:
        """
        Saves project, asset library metadata, autotile rules, optional project stamps,
        and deduplicated binary image resources into a portable self-contained .tmmap v2 ZIP container.

        When ``bind_live_state`` is False the container is written as a detached snapshot:
        the live AssetManager embedded provider, project.file_path/is_modified and
        embedded_resource metadata are left untouched (used by autosave/backup copies).
        """
        try:
            asset_data = copy.deepcopy(asset_manager.to_dict())
            base_dir = os.path.dirname(os.path.abspath(file_path))

            embedded_blobs: Dict[str, bytes] = {}
            resource_index: Dict[str, Dict[str, Any]] = {}
            hash_to_member: Dict[str, str] = {}
            live_embedded_map: Dict[str, str] = {}

            for asset_dict in asset_data.get("assets", []):
                aid = asset_dict.get("id", "")
                stored_path = asset_dict.get("file_path", "")
                orig_fname = (
                    asset_dict.get("original_filename")
                    or os.path.basename(stored_path.replace("\\", "/"))
                    or f"{aid}.png"
                )
                asset_dict["original_filename"] = orig_fname

                raw_bytes = asset_manager.read_asset_bytes(aid) if aid else None
                if raw_bytes is not None:
                    digest = hashlib.sha256(raw_bytes).hexdigest()
                    asset_dict["content_hash"] = digest
                    ext = os.path.splitext(orig_fname)[1].lower()
                    if not ext or len(ext) > 10 or not ext[1:].isalnum():
                        ext = ".png"
                    member_name = hash_to_member.get(digest)
                    if member_name is None:
                        member_name = f"resources/sha256_{digest}{ext}"
                        hash_to_member[digest] = member_name
                        embedded_blobs[member_name] = raw_bytes
                        resource_index[member_name] = {
                            "sha256": digest,
                            "size": len(raw_bytes),
                            "original_filename": orig_fname,
                        }
                    asset_dict["embedded_resource"] = member_name
                    live_embedded_map[aid] = member_name
                else:
                    # Asset is currently missing; preserve metadata without fabricating image bytes
                    asset_dict.pop("embedded_resource", None)

                if stored_path:
                    asset_dict["file_path"] = safe_relative_asset_path(base_dir, stored_path)

            data: Dict[str, Any] = {
                "format": "tileset-map-maker",
                "version": PORTABLE_CONTAINER_VERSION,
                "container": "zip",
                "project": project.to_dict(),
                "assets": asset_data,
                "resource_index": resource_index,
            }
            if autotile_engine:
                data["autotile"] = autotile_engine.to_dict()
            if stamp_manager is not None and hasattr(stamp_manager, "to_dict"):
                try:
                    data["stamps"] = stamp_manager.to_dict()
                except Exception:
                    pass

            ProjectIO._atomic_write_zip(file_path, data, embedded_blobs)

            if bind_live_state:
                # Bind live asset_manager to the newly written container so subsequent saves
                # keep all embedded resources even if original external files are later removed.
                asset_manager.set_embedded_provider(EmbeddedResourceProvider(file_path))
                for aid, member_name in live_embedded_map.items():
                    live_asset = asset_manager.get_asset(aid)
                    if live_asset is not None:
                        live_asset.embedded_resource = member_name

                project.file_path = file_path
                project.is_modified = False
            ProjectIO._last_error = None
            return True
        except Exception as e:
            ProjectIO._set_error(f"Error saving project '{file_path}': {e}")
            return False

    @staticmethod
    def load_project(
        file_path: str,
        asset_manager: AssetManager,
        autotile_engine: Optional[Any] = None,
        stamp_manager: Optional[Any] = None,
    ) -> Optional[Project]:
        """
        Loads a project from either a portable .tmmap v2 ZIP container or a legacy .tmmap v1 JSON file.
        Restores asset library, lazy embedded resource provider, layers, maps, autotile rules, and stamps.

        Loading is transactional: parsing, project construction and asset/autotile staging happen
        in temporary objects, and the live asset_manager/autotile_engine/stamp_manager are only
        updated after every stage succeeded. A corrupt project therefore never modifies the
        resources of the currently open project.
        """
        try:
            if not os.path.exists(file_path):
                return None

            is_zip = zipfile.is_zipfile(file_path)
            if is_zip:
                raw_data = ProjectIO._validate_zip_container(file_path)
                data = ProjectIO._validate_and_migrate(raw_data)
                embedded_provider: Optional[EmbeddedResourceProvider] = (
                    EmbeddedResourceProvider(file_path)
                )
            else:
                embedded_provider = None
                with open(file_path, "r", encoding="utf-8") as f:
                    data = ProjectIO._validate_and_migrate(json.load(f))

            # Phase 1: stage assets and autotiles in temporary objects without mutating live state.
            staged_assets = AssetManager()
            staged_assets.set_embedded_provider(embedded_provider)

            if "assets" in data:
                assets_data = copy.deepcopy(data["assets"])
                if isinstance(assets_data, dict):
                    assets = assets_data.get("assets", [])
                else:
                    assets = assets_data
                base_dir = os.path.dirname(os.path.abspath(file_path))
                for asset in assets:
                    stored_path = asset.get("file_path")
                    if stored_path:
                        try:
                            asset["file_path"] = resolve_safe_asset_path(
                                base_dir, stored_path
                            )
                        except ExternalFormatError:
                            # Keep original path for diagnostics/recovery if it was malformed
                            asset["file_path"] = stored_path
                if isinstance(data["assets"], dict):
                    staged_assets.load_from_dict(assets_data)
                else:
                    staged_assets.load_from_dict({"assets": assets})
            else:
                staged_assets.load_from_dict({"assets": []})

            staged_engine: Optional[AutoTileEngine] = None
            if autotile_engine is not None:
                staged_engine = AutoTileEngine(asset_manager=staged_assets)
                if "autotile" in data and isinstance(data["autotile"], dict):
                    staged_engine.load_from_dict(
                        data["autotile"], asset_manager=staged_assets
                    )
                else:
                    staged_engine.rpg_autotiles.clear()
                    staged_engine.active_rpg_autotile_id = None

            project_data = data.get("project", {})
            project = Project.from_dict(project_data)
            project.file_path = file_path
            project.is_modified = False

            # Phase 2: commit staged state only after the project was built successfully.
            asset_manager.replace_state_from(staged_assets)
            if autotile_engine is not None and staged_engine is not None:
                autotile_engine.replace_state_from(staged_engine)

            if (
                stamp_manager is not None
                and "stamps" in data
                and isinstance(data["stamps"], dict)
                and hasattr(stamp_manager, "merge_from_dict")
            ):
                try:
                    stamp_manager.merge_from_dict(data["stamps"])
                except Exception:
                    pass

            ProjectIO._last_error = None
            return project
        except Exception as e:
            ProjectIO._set_error(f"Error loading project '{file_path}': {e}")
            return None

    @staticmethod
    def export_png(
        project: Project,
        render_engine: RenderEngine,
        file_path: str,
        transparent_bg: bool = False,
        custom_bg_color: Optional[str] = None,
        only_layer_ids: Optional[List[str]] = None,
        crop_to_content: bool = False,
        scale: float = 1.0,
    ) -> bool:
        """
        Exports the map to a clean, high-resolution PNG file.
        Respects layer visibility and custom background settings.
        """
        try:
            bg_col = QColor(custom_bg_color) if custom_bg_color else None

            options = RenderOptions(
                show_grid=False,
                show_selection=False,
                preview_items=[],
                render_checkerboard=False,
                ignore_hidden_layers=True,
                transparent_bg=transparent_bg,
                custom_bg_color=bg_col,
                only_layer_ids=only_layer_ids,
                scale=scale,
            )

            qimg = render_engine.export_to_image(
                project=project,
                options=options,
                crop_to_content=crop_to_content,
            )

            if scale != 1.0 and scale > 0.1:
                target_w = int(qimg.width() * scale)
                target_h = int(qimg.height() * scale)
                qimg = qimg.scaled(
                    target_w,
                    target_h,
                    Qt.AspectRatioMode.IgnoreAspectRatio,
                    Qt.TransformationMode.FastTransformation,
                )

            dir_path = os.path.dirname(os.path.abspath(file_path))
            os.makedirs(dir_path, exist_ok=True)

            return qimg.save(file_path, "PNG")
        except Exception as e:
            logging.getLogger("tileset_map_maker.project_io").error("PNG export error: %s", e)
            return False

    @staticmethod
    def _animation_frame_dicts(animation: Any) -> List[Dict[str, Any]]:
        """Returns enabled animation frames as plain dictionaries (dict or dataclass input)."""
        if isinstance(animation, dict):
            raw_frames = animation.get("frames") or []
            enabled = animation.get("enabled", bool(raw_frames))
            if not enabled:
                return []
            return [frame for frame in raw_frames if isinstance(frame, dict)]
        raw_frames = getattr(animation, "frames", None) or []
        if not getattr(animation, "enabled", False):
            return []
        frames: List[Dict[str, Any]] = []
        for frame in raw_frames:
            if hasattr(frame, "to_dict"):
                frames.append(frame.to_dict())
            elif isinstance(frame, dict):
                frames.append(frame)
        return frames

    @classmethod
    def _iter_animated_items(cls, project: Project):
        """Yields (item, frames) for visible animated items on the active map."""
        map_model = project.get_active_map()
        for layer in map_model.layers:
            if getattr(layer, "is_group", False):
                continue
            if not project.get_effective_visible(layer):
                continue
            for item in list(layer.tiles.values()) + list(layer.objects):
                frames = cls._animation_frame_dicts(getattr(item, "animation", None))
                if frames:
                    yield item, frames

    @classmethod
    def animated_map_info(cls, project: Project) -> tuple:
        """Returns (animated_item_count, max_frame_count) for the active map."""
        count = 0
        max_frames = 0
        for _item, frames in cls._iter_animated_items(project):
            count += 1
            max_frames = max(max_frames, len(frames))
        return count, max_frames

    @staticmethod
    def _set_manual_animation_frame(animation: Any, frame_index: int) -> None:
        if isinstance(animation, dict):
            animation["manual_frame"] = frame_index
        else:
            try:
                animation.manual_frame = frame_index
            except Exception:
                pass

    @staticmethod
    def _qimage_to_pil(qimg: QImage) -> Image.Image:
        """Converts a QImage to an RGBA Pillow image with straight alpha."""
        converted = qimg.convertToFormat(QImage.Format.Format_RGBA8888)
        width, height = converted.width(), converted.height()
        ptr = converted.constBits()
        ptr.setsize(converted.sizeInBytes())
        data = bytes(ptr)
        stride = converted.bytesPerLine()
        if stride != width * 4:
            data = b"".join(
                data[row * stride:row * stride + width * 4] for row in range(height)
            )
        return Image.frombuffer(
            "RGBA", (width, height), data, "raw", "RGBA", 0, 1
        ).copy()

    @staticmethod
    def _write_gif_frames(
        images: List[Image.Image],
        durations: List[int],
        file_path: str,
        transparent_bg: bool,
    ) -> None:
        frames: List[Image.Image] = []
        for image in images:
            rgba = image.convert("RGBA")
            if transparent_bg:
                # Reserve palette index 255 for transparent pixels.
                palette_image = rgba.convert("RGB").quantize(
                    colors=255, method=Image.Quantize.MEDIANCUT
                )
                alpha = rgba.getchannel("A")
                mask = alpha.point(lambda value: 255 if value < 128 else 0)
                palette_image.paste(255, mask)
                palette_image.info["transparency"] = 255
                frames.append(palette_image)
            else:
                frames.append(
                    rgba.convert("RGB").quantize(
                        colors=256, method=Image.Quantize.MEDIANCUT
                    )
                )
        save_kwargs: Dict[str, Any] = {
            "format": "GIF",
            "save_all": True,
            "append_images": frames[1:],
            "duration": durations,
            "loop": 0,
            "disposal": 1,
            "optimize": False,
        }
        if transparent_bg:
            save_kwargs["transparency"] = 255
        frames[0].save(file_path, **save_kwargs)

    @staticmethod
    def _write_apng_frames(
        images: List[Image.Image], durations: List[int], file_path: str
    ) -> None:
        frames = [image.convert("RGBA") for image in images]
        frames[0].save(
            file_path,
            format="PNG",
            save_all=True,
            append_images=frames[1:],
            duration=durations,
            loop=0,
            disposal=0,
            blend=0,
        )

    @classmethod
    def export_animated_map(
        cls,
        project: Project,
        render_engine: RenderEngine,
        file_path: str,
        frame_count: int = 0,
        transparent_bg: bool = True,
        crop_to_content: bool = False,
        scale: float = 1.0,
        speed: float = 1.0,
    ) -> bool:
        """Exports the active map as a multi-frame GIF or APNG using MapItem animations."""
        try:
            extension = os.path.splitext(file_path)[1].lower()
            if extension not in (".gif", ".apng"):
                cls._set_error(tr("error.animated.unsupported_format"))
                return False

            animated_project = copy.deepcopy(project)
            animated_count, max_frames = cls.animated_map_info(animated_project)
            if animated_count == 0 or max_frames <= 0:
                cls._set_error(tr("error.animated.no_animation"))
                return False

            try:
                requested_frames = int(frame_count)
            except (TypeError, ValueError):
                requested_frames = 0
            frame_total = requested_frames if requested_frames > 0 else max_frames

            try:
                speed_factor = float(speed)
            except (TypeError, ValueError):
                speed_factor = 1.0
            if speed_factor <= 0:
                speed_factor = 1.0

            render_engine.animation_scheduler.pause()
            images: List[Image.Image] = []
            durations: List[int] = []

            for frame_index in range(frame_total):
                frame_delay = 0
                for item, frames in cls._iter_animated_items(animated_project):
                    local_index = frame_index % len(frames)
                    cls._set_manual_animation_frame(
                        getattr(item, "animation", None), local_index
                    )
                    raw_delay = frames[local_index].get("duration_ms", 250)
                    try:
                        raw_delay = int(raw_delay)
                    except (TypeError, ValueError):
                        raw_delay = 250
                    frame_delay = max(frame_delay, max(1, raw_delay))

                options = RenderOptions(
                    show_grid=False,
                    show_selection=False,
                    preview_items=[],
                    render_checkerboard=False,
                    ignore_hidden_layers=True,
                    transparent_bg=transparent_bg,
                )
                qimg = render_engine.export_to_image(
                    project=animated_project,
                    options=options,
                    crop_to_content=crop_to_content,
                )
                pil_image = cls._qimage_to_pil(qimg)
                if scale != 1.0 and scale > 0.1:
                    target_w = max(1, int(qimg.width() * scale))
                    target_h = max(1, int(qimg.height() * scale))
                    if (target_w, target_h) != pil_image.size:
                        pil_image = pil_image.resize(
                            (target_w, target_h), Image.Resampling.NEAREST
                        )
                images.append(pil_image)
                if frame_delay <= 0:
                    frame_delay = 250
                durations.append(max(1, int(round(frame_delay / speed_factor))))

            if not images:
                cls._set_error(tr("error.animated.no_animation"))
                return False

            dir_path = os.path.dirname(os.path.abspath(file_path))
            os.makedirs(dir_path, exist_ok=True)
            fd, temp_path = tempfile.mkstemp(
                prefix=".animated_export_", suffix=extension, dir=dir_path
            )
            os.close(fd)
            try:
                if extension == ".gif":
                    cls._write_gif_frames(
                        images, durations, temp_path, transparent_bg=transparent_bg
                    )
                else:
                    cls._write_apng_frames(images, durations, temp_path)
                os.replace(temp_path, file_path)
            except Exception as exc:
                try:
                    os.unlink(temp_path)
                except OSError:
                    pass
                cls._set_error(
                    tr("error.animated.write_failed", path=file_path, error=exc)
                )
                return False

            cls._last_error = None
            return True
        except Exception as exc:
            cls._set_error(
                tr("error.animated.write_failed", path=file_path, error=exc)
            )
            return False

    @classmethod
    def export_gif(
        cls,
        project: Project,
        render_engine: RenderEngine,
        file_path: str,
        frame_count: int = 0,
        **options: Any,
    ) -> bool:
        if not file_path.lower().endswith(".gif"):
            file_path += ".gif"
        return cls.export_animated_map(
            project, render_engine, file_path, frame_count=frame_count, **options
        )

    @classmethod
    def export_apng(
        cls,
        project: Project,
        render_engine: RenderEngine,
        file_path: str,
        frame_count: int = 0,
        **options: Any,
    ) -> bool:
        if not file_path.lower().endswith(".apng"):
            file_path += ".apng"
        return cls.export_animated_map(
            project, render_engine, file_path, frame_count=frame_count, **options
        )

    @staticmethod
    def validate_project_assets(project: Project, asset_manager: AssetManager) -> List[str]:
        referenced = {
            item.asset_id
            for map_model in project.maps.values()
            for layer in map_model.layers
            for item in list(layer.tiles.values()) + layer.objects
            if item.asset_id
        }
        return sorted(
            asset_id
            for asset_id in referenced
            if asset_manager.get_asset(asset_id) is None
            and asset_id not in getattr(asset_manager, "rpg_autotiles", {})
        )

    @classmethod
    def validate_project(
        cls, project: Project, asset_manager: AssetManager
    ) -> List[str]:
        errors = cls.validate_project_assets(project, asset_manager)
        for map_model in project.maps.values():
            if map_model.map_width <= 0 or map_model.map_height <= 0:
                errors.append(f"Mapa {map_model.name!r} ma niepoprawne wymiary.")
            for layer in map_model.layers:
                for (col, row), item in layer.tiles.items():
                    if not (
                        0 <= col < map_model.map_width
                        and 0 <= row < map_model.map_height
                    ):
                        errors.append(
                            f"Warstwa {layer.name!r}: kafelek poza zakresem ({col}, {row})."
                        )
                    if not item.asset_id:
                        errors.append(
                            f"Warstwa {layer.name!r}: kafelek bez asset_id."
                        )
                for obj in layer.objects:
                    map_tw = getattr(map_model, "tile_width", map_model.tile_size)
                    map_th = getattr(map_model, "tile_height", map_model.tile_size)
                    x, y = obj.get_pixel_pos(map_tw, map_th)
                    if (
                        x < 0
                        or y < 0
                        or x >= map_model.map_width * map_tw
                        or y >= map_model.map_height * map_th
                    ):
                        errors.append(
                            f"Obiekt {obj.id!r} znajduje się poza mapą."
                        )
        return errors

    @staticmethod
    def _safe_map_export_name(name: str, fallback: str) -> str:
        safe_name = "".join(
            ch if ch.isalnum() or ch in ("-", "_") else "_"
            for ch in (name or "")
        ).strip("_")
        return safe_name or fallback

    @classmethod
    def export_maps_png(
        cls,
        project: Project,
        render_engine: RenderEngine,
        output_dir: str,
        **options: Any,
    ) -> bool:
        """Export every project map to a separate PNG without changing the active map."""
        os.makedirs(output_dir, exist_ok=True)
        previous_map_id = project.active_map_id
        try:
            for map_model in project.maps.values():
                project.active_map_id = map_model.id
                safe_name = cls._safe_map_export_name(map_model.name, map_model.id)
                if not cls.export_png(
                    project,
                    render_engine,
                    os.path.join(output_dir, f"{safe_name}.png"),
                    **options,
                ):
                    return False
            return True
        finally:
            project.active_map_id = previous_map_id

    @staticmethod
    def export_collision_json(project: Project, file_path: str) -> bool:
        """Export collision, trigger and interaction data for every map."""
        try:
            payload = {
                "version": "1.0",
                "tile_size": project.tile_size,
                "maps": [
                    {
                        "id": map_model.id,
                        "name": map_model.name,
                        "width": map_model.map_width,
                        "height": map_model.map_height,
                        "tile_size": map_model.tile_size,
                        "layers": [
                            {
                                "id": layer.id,
                                "name": layer.name,
                                "type": layer.layer_type,
                                "collisions": [
                                    collision.to_dict()
                                    for collision in layer.collisions
                                ],
                                "objects": [
                                    {
                                        "id": obj.id,
                                        "x": obj.get_pixel_pos(
                                            getattr(map_model, "tile_width", map_model.tile_size),
                                            getattr(map_model, "tile_height", map_model.tile_size),
                                        )[0],
                                        "y": obj.get_pixel_pos(
                                            getattr(map_model, "tile_width", map_model.tile_size),
                                            getattr(map_model, "tile_height", map_model.tile_size),
                                        )[1],
                                        "type": obj.object_type,
                                        "z_index": obj.z_index,
                                        "interaction_label": obj.interaction_label,
                                        "interaction_radius": obj.interaction_radius,
                                        "properties": obj.properties,
                                        "property_types": obj.property_types,
                                    }
                                    for obj in layer.objects
                                    if (
                                        obj.interaction_label
                                        or obj.interaction_radius > 0
                                        or layer.layer_type == "object"
                                    )
                                ],
                            }
                            for layer in map_model.layers
                            if layer.layer_type in ("object", "collision")
                        ],
                    }
                    for map_model in project.maps.values()
                ],
            }
            os.makedirs(os.path.dirname(os.path.abspath(file_path)), exist_ok=True)
            ProjectIO._atomic_write(file_path, payload)
            ProjectIO._last_error = None
            return True
        except Exception as exc:
            ProjectIO._set_error(
                f"Błąd eksportu kolizji '{file_path}': {exc}"
            )
            return False

    @classmethod
    def export_public_json(
        cls,
        project: Project,
        asset_manager: AssetManager,
        file_path: str,
        autotile_engine: Optional[Any] = None,
    ) -> bool:
        try:
            errors = cls.validate_project(project, asset_manager)
            if errors:
                cls._set_error("Eksport zablokowany: " + "; ".join(errors))
                return False
            base_dir = os.path.dirname(os.path.abspath(file_path))
            assets = []
            for asset in copy.deepcopy(asset_manager.to_dict().get("assets", [])):
                asset["file_path"] = safe_relative_asset_path(
                    base_dir, asset.get("file_path", "")
                )
                assets.append(asset)
            payload = {
                "format": "tileset-map-maker",
                "version": cls.FILE_VERSION,
                "project": project.to_dict(),
                "assets": assets,
            }
            if autotile_engine:
                payload["autotile"] = autotile_engine.to_dict()
            errors = schema_errors(payload)
            if errors:
                cls._set_error("Eksport narusza schemat: " + "; ".join(errors))
                return False
            cls._atomic_write(file_path, payload)
            cls._last_error = None
            return True
        except Exception as exc:
            cls._set_error(f"Błąd eksportu JSON '{file_path}': {exc}")
            return False

    @classmethod
    def export_bundle(
        cls,
        project: Project,
        asset_manager: AssetManager,
        render_engine: RenderEngine,
        output_dir: str,
        autotile_engine: Optional[Any] = None,
    ) -> bool:
        try:
            if cls.validate_project(project, asset_manager):
                cls._set_error("Eksport pakietu zablokowany przez walidację.")
                return False
            os.makedirs(os.path.join(output_dir, "assets"), exist_ok=True)
            map_dir = os.path.join(output_dir, "maps")
            os.makedirs(map_dir, exist_ok=True)
            for asset in asset_manager.assets.values():
                extension = os.path.splitext(asset.original_filename or asset.file_path)[1] or ".png"
                destination = os.path.join(
                    output_dir,
                    "assets",
                    f"{asset.id}{extension}",
                )
                if asset.file_path and os.path.isfile(asset.file_path):
                    shutil.copy2(asset.file_path, destination)
                else:
                    raw_bytes = asset_manager.read_asset_bytes(asset.id)
                    if raw_bytes is None:
                        continue
                    with open(destination, "wb") as out_f:
                        out_f.write(raw_bytes)
            if not cls.export_maps_png(
                project, render_engine, map_dir, transparent_bg=True
            ):
                return False
            public_path = os.path.join(output_dir, "project.json")
            if not cls.export_public_json(
                project, asset_manager, public_path, autotile_engine
            ):
                return False
            with open(public_path, "r", encoding="utf-8") as handle:
                bundle_manifest = json.load(handle)
            for manifest_asset in bundle_manifest["assets"]:
                source = asset_manager.get_asset(manifest_asset["id"])
                if source and asset_manager.has_asset_source(source.id):
                    extension = os.path.splitext(source.original_filename or source.file_path)[1] or ".png"
                    manifest_asset["file_path"] = (
                        f"assets/{source.id}{extension}"
                    )
            cls._atomic_write(public_path, bundle_manifest)
            if not cls.export_collision_json(
                project, os.path.join(output_dir, "gameplay.json")
            ):
                return False
            return True
        except Exception as exc:
            cls._set_error(f"Błąd eksportu pakietu '{output_dir}': {exc}")
            return False

    @classmethod
    def export_tmx(
        cls,
        project: Project,
        asset_manager: AssetManager,
        file_path: str,
    ) -> bool:
        try:
            TiledTMX.export_project(project, asset_manager, file_path)
            cls._last_error = None
            return True
        except (ExternalFormatError, OSError, ValueError) as exc:
            cls._set_error(f"Błąd eksportu TMX '{file_path}': {exc}")
            return False

    @classmethod
    def export_maps_tmx(
        cls,
        project: Project,
        asset_manager: AssetManager,
        output_dir: str,
    ) -> bool:
        """Export every project map to a separate TMX without changing the active map."""
        try:
            os.makedirs(output_dir, exist_ok=True)
            previous_map_id = project.active_map_id
            used_names: set = set()
            try:
                for map_model in project.maps.values():
                    project.active_map_id = map_model.id
                    base_name = cls._safe_map_export_name(
                        map_model.name, map_model.id
                    )
                    safe_name = base_name
                    suffix = 2
                    while safe_name.casefold() in used_names:
                        safe_name = f"{base_name}_{suffix}"
                        suffix += 1
                    used_names.add(safe_name.casefold())
                    target = os.path.join(output_dir, f"{safe_name}.tmx")
                    TiledTMX.export_project(project, asset_manager, target)
                cls._last_error = None
                return True
            finally:
                project.active_map_id = previous_map_id
        except (ExternalFormatError, OSError, ValueError) as exc:
            cls._set_error(
                f"Błąd eksportu TMX do katalogu '{output_dir}': {exc}"
            )
            return False

    @classmethod
    def import_tmx(
        cls, file_path: str, asset_manager: AssetManager
    ) -> Optional[Project]:
        try:
            project = TiledTMX.import_project(file_path, asset_manager)
            project.file_path = None
            project.is_modified = True
            cls._last_error = None
            return project
        except (ET.ParseError, ExternalFormatError, OSError, ValueError) as exc:
            cls._set_error(f"Błąd importu TMX '{file_path}': {exc}")
            return None

    @classmethod
    def get_last_warnings(cls) -> List[str]:
        return list(TiledTMX.last_warnings)

    @classmethod
    def import_png_as_map(
        cls,
        file_path: str,
        asset_manager: AssetManager,
        mode: str = "reference",
        tile_size: int = 32,
        opacity: float = 0.55,
        target_project: Optional[Project] = None,
    ) -> Optional[Project]:
        """
        Imports a PNG image directly as a 1:1 raster map or reference underlay.
        Preserves original resolution and alpha transparency without modifying the source PNG.
        """
        import math
        from ..models.asset import AssetType
        from ..models.layer import MapItem, ItemType

        try:
            if not os.path.isfile(file_path):
                cls._set_error(f"Plik PNG nie istnieje: '{file_path}'")
                return None

            asset, _, err = asset_manager.import_single_file(
                file_path,
                target_category_path="Mapy PNG",
                force_asset_type=AssetType.SINGLE_IMAGE,
            )
            if not asset:
                cls._set_error(err or f"Nie udało się wczytać pliku PNG: '{file_path}'")
                return None

            pm = asset_manager.get_pixmap(asset.id)
            if not pm or pm.isNull():
                cls._set_error(f"Uszkodzony lub nieprawidłowy obraz PNG: '{file_path}'")
                return None

            img_w = pm.width()
            img_h = pm.height()
            ts = max(8, int(tile_size))
            cols = max(1, math.ceil(img_w / ts))
            rows = max(1, math.ceil(img_h / ts))
            map_name = os.path.splitext(os.path.basename(file_path))[0]

            if target_project is not None:
                project = target_project
                new_map = project.add_map(
                    name=map_name, width=cols, height=rows, tile_size=ts
                )
                project.set_active_map(new_map.id)
            else:
                project = Project(
                    name=map_name,
                    map_width=cols,
                    map_height=rows,
                    tile_size=ts,
                )
                project.is_bg_transparent = True

            project.layers.clear()
            is_ref = (mode == "reference")
            img_layer_name = "Podkład referencyjny (PNG)" if is_ref else "Mapa rastrowa (PNG)"
            img_layer = project.add_layer(img_layer_name, layer_type="object")
            img_layer.opacity = max(0.05, min(1.0, float(opacity if is_ref else 1.0)))
            img_layer.locked = True

            raster_item = MapItem(
                asset_id=asset.id,
                col=0,
                row=0,
                item_type=ItemType.OBJECT,
                source_x=0,
                source_y=0,
                source_w=img_w,
                source_h=img_h,
                dest_w=img_w,
                dest_h=img_h,
                object_type="png_map_reference" if is_ref else "png_map_raster",
            )
            img_layer.add_object(raster_item)

            # Add an editable tile layer on top so the user can paint tiles immediately
            tile_layer = project.add_layer("Warstwa kafelków 1", layer_type="tile")
            project.active_layer_id = tile_layer.id
            project.is_modified = True
            cls._last_error = None
            return project
        except Exception as exc:
            cls._set_error(f"Błąd importu mapy PNG '{file_path}': {exc}")
            return None

    @staticmethod
    def get_public_schema() -> Dict[str, Any]:
        return copy.deepcopy(PROJECT_JSON_SCHEMA)
