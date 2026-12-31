# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import copy
import random
from collections import deque
from enum import IntEnum
from typing import Any, Dict, List, Optional, Tuple


class TerrainType(IntEnum):
    GRASS = 0
    FOREST = 1
    WATER = 2
    LAKE = 3
    MOUNTAIN = 4
    ROAD = 5
    SAND = 6
    DIRT = 7
    RIVER = 8
    BRIDGE = 9


# Resource categories exposed by the Terrain Generator "Resource Mapping" tab.
# Each category resolves to an ordered list of weighted resource entries:
#   {"kind": "tile",  "asset_id", "sx", "sy", "sw", "sh", "tiles_w", "tiles_h", "weight"}
#   {"kind": "path",  "autotile_id", "weight"}
#   {"kind": "stamp", "stamp_id", "w", "h", "weight"}
# An empty list means "skip / none".
GROUND_CATEGORIES = ("grass", "dirt", "sand", "mountain")
WATER_CATEGORIES = ("water", "lake", "river", "road", "bridge")
OBJECT_CATEGORIES = ("trees", "bushes", "rocks", "decorations")
RESOURCE_CATEGORIES = GROUND_CATEGORIES + ("water", "lake", "river", "road", "bridge") + OBJECT_CATEGORIES

# Routing groups used by layer routing and preview visibility toggles.
ROUTING_GROUPS = ("ground", "water", "objects")

CATEGORY_FOR_TERRAIN: Dict[int, str] = {
    int(TerrainType.GRASS): "grass",
    int(TerrainType.FOREST): "grass",
    int(TerrainType.DIRT): "dirt",
    int(TerrainType.SAND): "sand",
    int(TerrainType.MOUNTAIN): "mountain",
    int(TerrainType.WATER): "water",
    int(TerrainType.LAKE): "lake",
    int(TerrainType.RIVER): "river",
    int(TerrainType.ROAD): "road",
    int(TerrainType.BRIDGE): "bridge",
}

ROUTING_GROUP_FOR_CATEGORY: Dict[str, str] = {
    "grass": "ground",
    "dirt": "ground",
    "sand": "ground",
    "mountain": "ground",
    "water": "water",
    "lake": "water",
    "river": "water",
    "road": "water",
    "bridge": "water",
    "trees": "objects",
    "bushes": "objects",
    "rocks": "objects",
    "decorations": "objects",
}

DEFAULT_SCATTER: Dict[str, Dict[str, float]] = {
    "trees": {"density": 0.14, "min_spacing": 2, "cluster": 0.55},
    "bushes": {"density": 0.05, "min_spacing": 1, "cluster": 0.35},
    "rocks": {"density": 0.03, "min_spacing": 2, "cluster": 0.40},
    "decorations": {"density": 0.08, "min_spacing": 1, "cluster": 0.0},
}


def normalize_resource_entry(entry: Any) -> Optional[Dict[str, Any]]:
    """Sanitizes one weighted resource entry; returns None when unusable."""
    if not isinstance(entry, dict):
        return None
    kind = str(entry.get("kind", "")).strip().lower()
    try:
        weight = float(entry.get("weight", 1.0))
    except (TypeError, ValueError):
        weight = 1.0
    if weight <= 0:
        weight = 1.0
    if kind == "tile":
        asset_id = str(entry.get("asset_id", "") or "").strip()
        if not asset_id:
            return None
        try:
            sx = max(0, int(entry.get("sx", entry.get("source_x", 0)) or 0))
            sy = max(0, int(entry.get("sy", entry.get("source_y", 0)) or 0))
            sw = max(1, int(entry.get("sw", entry.get("source_w", 1)) or 1))
            sh = max(1, int(entry.get("sh", entry.get("source_h", 1)) or 1))
            tiles_w = max(1, int(entry.get("tiles_w", 1) or 1))
            tiles_h = max(1, int(entry.get("tiles_h", 1) or 1))
        except (TypeError, ValueError):
            return None
        return {
            "kind": "tile",
            "asset_id": asset_id,
            "sx": sx,
            "sy": sy,
            "sw": sw,
            "sh": sh,
            "tiles_w": tiles_w,
            "tiles_h": tiles_h,
            "weight": weight,
        }
    if kind == "path":
        autotile_id = str(entry.get("autotile_id", "") or "").strip()
        if not autotile_id:
            return None
        return {"kind": "path", "autotile_id": autotile_id, "weight": weight}
    if kind == "stamp":
        stamp_id = str(entry.get("stamp_id", "") or "").strip()
        if not stamp_id:
            return None
        result: Dict[str, Any] = {"kind": "stamp", "stamp_id": stamp_id, "weight": weight}
        for key in ("w", "h"):
            try:
                value = int(entry.get(key, 1) or 1)
            except (TypeError, ValueError):
                value = 1
            result[key] = max(1, value)
        return result
    return None


def normalize_resources(resources: Any) -> Dict[str, List[Dict[str, Any]]]:
    result: Dict[str, List[Dict[str, Any]]] = {}
    if not isinstance(resources, dict):
        return result
    for category in RESOURCE_CATEGORIES:
        raw_entries = resources.get(category, [])
        if not isinstance(raw_entries, (list, tuple)):
            continue
        entries: List[Dict[str, Any]] = []
        for raw in raw_entries:
            entry = normalize_resource_entry(raw)
            if entry is not None:
                entries.append(entry)
        if entries:
            result[category] = entries
    return result


def normalize_scatter(scatter: Any) -> Dict[str, Dict[str, float]]:
    merged: Dict[str, Dict[str, float]] = {}
    source = scatter if isinstance(scatter, dict) else {}
    for category, defaults in DEFAULT_SCATTER.items():
        raw = source.get(category, {})
        if not isinstance(raw, dict):
            raw = {}
        try:
            density = float(raw.get("density", defaults["density"]))
        except (TypeError, ValueError):
            density = defaults["density"]
        try:
            spacing = int(raw.get("min_spacing", defaults["min_spacing"]))
        except (TypeError, ValueError):
            spacing = int(defaults["min_spacing"])
        try:
            cluster = float(raw.get("cluster", defaults["cluster"]))
        except (TypeError, ValueError):
            cluster = defaults["cluster"]
        merged[category] = {
            "density": min(1.0, max(0.0, density)),
            "min_spacing": max(0, min(16, spacing)),
            "cluster": min(1.0, max(0.0, cluster)),
        }
    return merged


def normalize_layer_routing(routing: Any) -> Dict[str, str]:
    source = routing if isinstance(routing, dict) else {}
    return {group: str(source.get(group, "") or "") for group in ROUTING_GROUPS}


class TerrainConfig:
    def __init__(
        self,
        seed: int = 12345,
        scale: float = 18.0,
        water_level: float = 0.30,
        mountain_level: float = 0.76,
        forest_threshold: float = 0.59,
        river_count: int = 1,
        river_width: int = 1,
        road_count: int = 2,
        road_width: int = 1,
        tile_mappings: Optional[
            Dict[str, Tuple[str, int, int, int, int]]
        ] = None,
        ruleset_ids: Optional[Dict[str, str]] = None,
        autotile_ids: Optional[Dict[str, str]] = None,
        resources: Optional[Dict[str, List[Dict[str, Any]]]] = None,
        scatter: Optional[Dict[str, Dict[str, Any]]] = None,
        layer_routing: Optional[Dict[str, str]] = None,
        beach_width: int = 2,
        shallow_width: int = 2,
        dirt_amount: float = 0.12,
        river_meander: float = 0.35,
        road_meander: float = 0.25,
        river_crossings: bool = True,
    ):
        self.seed = int(seed)
        self.scale = max(2.0, float(scale))
        self.water_level = min(0.49, max(0.05, float(water_level)))
        self.mountain_level = min(0.95, max(0.51, float(mountain_level)))
        self.forest_threshold = min(0.95, max(0.51, float(forest_threshold)))
        self.river_count = max(0, int(river_count))
        self.river_width = max(1, int(river_width))
        self.road_count = max(0, int(road_count))
        self.road_width = max(1, int(road_width))
        self.tile_mappings = dict(tile_mappings or {})
        self.autotile_ids = dict(autotile_ids or ruleset_ids or {})
        self.ruleset_ids = self.autotile_ids
        self.resources = normalize_resources(resources)
        self.scatter = normalize_scatter(scatter)
        self.layer_routing = normalize_layer_routing(layer_routing)
        self.beach_width = max(0, min(12, int(beach_width)))
        self.shallow_width = max(0, min(12, int(shallow_width)))
        self.dirt_amount = min(0.6, max(0.0, float(dirt_amount)))
        self.river_meander = min(1.0, max(0.0, float(river_meander)))
        self.road_meander = min(1.0, max(0.0, float(road_meander)))
        self.river_crossings = bool(river_crossings)

    def has_any_mapping(self) -> bool:
        if any(self.resources.get(category) for category in RESOURCE_CATEGORIES):
            return True
        if self.tile_mappings:
            return True
        return any(bool(value) for value in self.ruleset_ids.values())

    def to_dict(self) -> Dict[str, Any]:
        return {
            "seed": self.seed,
            "scale": self.scale,
            "water_level": self.water_level,
            "mountain_level": self.mountain_level,
            "forest_threshold": self.forest_threshold,
            "river_count": self.river_count,
            "river_width": self.river_width,
            "road_count": self.road_count,
            "road_width": self.road_width,
            "tile_mappings": {
                key: list(value) for key, value in self.tile_mappings.items()
            },
            "ruleset_ids": dict(self.ruleset_ids),
            "resources": copy.deepcopy(self.resources),
            "scatter": copy.deepcopy(self.scatter),
            "layer_routing": dict(self.layer_routing),
            "beach_width": self.beach_width,
            "shallow_width": self.shallow_width,
            "dirt_amount": self.dirt_amount,
            "river_meander": self.river_meander,
            "road_meander": self.road_meander,
            "river_crossings": self.river_crossings,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TerrainConfig":
        return cls(
            seed=data.get("seed", 12345),
            scale=data.get("scale", 18.0),
            water_level=data.get("water_level", 0.30),
            mountain_level=data.get("mountain_level", 0.76),
            forest_threshold=data.get("forest_threshold", 0.59),
            river_count=data.get("river_count", 1),
            river_width=data.get("river_width", 1),
            road_count=data.get("road_count", 2),
            road_width=data.get("road_width", 1),
            tile_mappings={
                key: tuple(value)
                for key, value in data.get("tile_mappings", {}).items()
            },
            ruleset_ids=data.get("ruleset_ids", {}),
            resources=data.get("resources", {}),
            scatter=data.get("scatter", {}),
            layer_routing=data.get("layer_routing", {}),
            beach_width=data.get("beach_width", 2),
            shallow_width=data.get("shallow_width", 2),
            dirt_amount=data.get("dirt_amount", 0.12),
            river_meander=data.get("river_meander", 0.35),
            road_meander=data.get("road_meander", 0.25),
            river_crossings=data.get("river_crossings", True),
        )


class TerrainMask:
    """Compact editable mask used to force or protect terrain generation."""

    def __init__(self, width: int, height: int):
        self.width = max(1, int(width))
        self.height = max(1, int(height))
        self.values = bytearray(self.width * self.height)

    def set_rect(
        self, x: int, y: int, width: int, height: int, enabled: bool = True
    ) -> None:
        value = 1 if enabled else 0
        for row in range(max(0, y), min(self.height, y + height)):
            start = row * self.width + max(0, x)
            end = row * self.width + min(self.width, x + width)
            if end > start:
                self.values[start:end] = bytes([value]) * (end - start)

    def set_cell(self, x: int, y: int, enabled: bool = True) -> None:
        if 0 <= x < self.width and 0 <= y < self.height:
            self.values[y * self.width + x] = 1 if enabled else 0

    def __getitem__(self, coord: Tuple[int, int]) -> bool:
        x, y = coord
        return (
            0 <= x < self.width
            and 0 <= y < self.height
            and bool(self.values[y * self.width + x])
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "width": self.width,
            "height": self.height,
            "values": bytes(self.values).hex(),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TerrainMask":
        mask = cls(data.get("width", 1), data.get("height", 1))
        raw = bytes.fromhex(data.get("values", ""))
        mask.values[: min(len(raw), len(mask.values))] = raw[: len(mask.values)]
        return mask


class TerrainObject:
    """One scattered object placement (tile, path or multi-tile stamp)."""

    __slots__ = ("category", "col", "row", "entry", "w", "h")

    def __init__(
        self,
        category: str,
        col: int,
        row: int,
        entry: Dict[str, Any],
        w: int = 1,
        h: int = 1,
    ):
        self.category = category
        self.col = int(col)
        self.row = int(row)
        self.entry = copy.deepcopy(entry)
        self.w = max(1, int(w))
        self.h = max(1, int(h))

    def clone(self) -> "TerrainObject":
        return TerrainObject(self.category, self.col, self.row, self.entry, self.w, self.h)


class TerrainResult:
    def __init__(self, width: int, height: int, seed: int):
        self.width = width
        self.height = height
        self.seed = seed
        self.cells = bytearray(width * height)
        self.objects: List[TerrainObject] = []

    def get(self, x: int, y: int) -> TerrainType:
        return TerrainType(self.cells[y * self.width + x])

    def set(self, x: int, y: int, terrain: TerrainType) -> None:
        if 0 <= x < self.width and 0 <= y < self.height:
            self.cells[y * self.width + x] = int(terrain)

    def clone(self) -> "TerrainResult":
        result = TerrainResult(self.width, self.height, self.seed)
        result.cells[:] = self.cells
        result.objects = [obj.clone() for obj in self.objects]
        return result


class TerrainPreset:
    def __init__(self, name: str, config: TerrainConfig):
        self.name = name
        self.config = copy.deepcopy(config)

    def to_dict(self) -> Dict[str, Any]:
        return {"name": self.name, "config": self.config.to_dict()}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TerrainPreset":
        return cls(data.get("name", "Preset"), TerrainConfig.from_dict(data.get("config", {})))


class TerrainGenerator:
    """Deterministic, dependency-free multi-scale terrain generator."""

    PRESET_NAMES = ("Temperate", "Archipelago", "Alpine", "Dryland")

    def __init__(self):
        self.presets: Dict[str, TerrainPreset] = {}
        self.previous_result: Optional[TerrainResult] = None
        self.current_result: Optional[TerrainResult] = None
        self.last_config = TerrainConfig()
        self.masks: Dict[str, TerrainMask] = {}
        self._ensure_default_presets()

    def _ensure_default_presets(self) -> None:
        self.presets["temperate"] = TerrainPreset(
            "Temperate", TerrainConfig()
        )
        self.presets["archipelago"] = TerrainPreset(
            "Archipelago",
            TerrainConfig(
                scale=12,
                water_level=0.42,
                mountain_level=0.82,
                forest_threshold=0.62,
                river_count=3,
                beach_width=3,
                shallow_width=3,
            ),
        )
        self.presets["alpine"] = TerrainPreset(
            "Alpine",
            TerrainConfig(
                scale=22,
                water_level=0.20,
                mountain_level=0.64,
                forest_threshold=0.48,
                river_count=0,
                road_count=1,
                beach_width=1,
                dirt_amount=0.06,
            ),
        )
        self.presets["dryland"] = TerrainPreset(
            "Dryland",
            TerrainConfig(
                scale=16,
                water_level=0.12,
                mountain_level=0.84,
                forest_threshold=0.72,
                river_count=1,
                road_count=3,
                beach_width=1,
                shallow_width=1,
                dirt_amount=0.30,
            ),
        )

    @staticmethod
    def _hash_noise(x: int, y: int, seed: int) -> float:
        value = (
            (x & 0xFFFFFFFF) * 0x8DA6B343
            ^ (y & 0xFFFFFFFF) * 0xD8163841
            ^ (seed & 0xFFFFFFFF) * 0xCB1AB31F
        ) & 0xFFFFFFFF
        value = ((value ^ (value >> 16)) * 0x7FEB352D) & 0xFFFFFFFF
        value = ((value ^ (value >> 15)) * 0x846CA68B) & 0xFFFFFFFF
        value ^= value >> 16
        return (value & 0xFFFFFFFF) / 0xFFFFFFFF

    @classmethod
    def _smooth_noise(
        cls,
        x: int,
        y: int,
        scale: float,
        seed: int,
        cache: Optional[Dict[Tuple[int, int], float]] = None,
    ) -> float:
        gx, gy = x / scale, y / scale
        x0, y0 = int(gx), int(gy)
        tx, ty = gx - x0, gy - y0
        tx = tx * tx * (3 - 2 * tx)
        ty = ty * ty * (3 - 2 * ty)
        if cache is None:
            a = cls._hash_noise(x0, y0, seed)
            b = cls._hash_noise(x0 + 1, y0, seed)
            c = cls._hash_noise(x0, y0 + 1, seed)
            d = cls._hash_noise(x0 + 1, y0 + 1, seed)
        else:
            def value(px: int, py: int) -> float:
                coord = (px, py)
                cached = cache.get(coord)
                if cached is None:
                    cached = cls._hash_noise(px, py, seed)
                    cache[coord] = cached
                return cached

            a = value(x0, y0)
            b = value(x0 + 1, y0)
            c = value(x0, y0 + 1)
            d = value(x0 + 1, y0 + 1)
        top = a * (1 - tx) + b * tx
        bottom = c * (1 - tx) + d * tx
        return top * (1 - ty) + bottom * ty

    def generate(
        self,
        width: int,
        height: int,
        config: Optional[TerrainConfig] = None,
        masks: Optional[Dict[str, TerrainMask]] = None,
        stamp_info: Optional[Dict[str, Dict[str, int]]] = None,
    ) -> TerrainResult:
        config = config or self.last_config
        width, height = max(1, int(width)), max(1, int(height))
        result = TerrainResult(width, height, config.seed)
        rng = random.Random(config.seed)
        active_masks = masks or self.masks
        caches: Tuple[Dict[Tuple[int, int], float], ...] = ({}, {}, {}, {}, {})

        for y in range(height):
            row_offset = y * width
            for x in range(width):
                elevation = (
                    self._smooth_noise(x, y, config.scale, config.seed, caches[0]) * 0.65
                    + self._smooth_noise(x, y, config.scale / 3.5, config.seed + 17, caches[1]) * 0.25
                    + self._smooth_noise(
                        x, y, max(1.0, config.scale * 2.5), config.seed + 31, caches[2]
                    ) * 0.10
                )
                moisture = self._smooth_noise(
                    x + 101, y - 79, config.scale * 1.7, config.seed + 97, caches[3]
                )
                if elevation < config.water_level:
                    terrain = TerrainType.WATER
                elif elevation > config.mountain_level:
                    terrain = TerrainType.MOUNTAIN
                elif moisture > config.forest_threshold:
                    terrain = TerrainType.FOREST
                else:
                    terrain = TerrainType.GRASS
                result.cells[row_offset + x] = int(terrain)

        self._apply_coast_and_depth(result, config)

        if config.dirt_amount > 0.0:
            threshold = 1.0 - min(0.6, config.dirt_amount)
            for y in range(height):
                row_offset = y * width
                for x in range(width):
                    if result.cells[row_offset + x] != TerrainType.GRASS:
                        continue
                    patch_noise = self._smooth_noise(
                        x + 313, y + 57, max(2.0, config.scale * 0.8), config.seed + 211, caches[4]
                    )
                    if patch_noise > threshold:
                        result.cells[row_offset + x] = int(TerrainType.DIRT)

        for _ in range(config.river_count):
            self._carve_river(result, rng, config)
        for _ in range(config.road_count):
            self._carve_road(result, rng, config)

        for terrain_name, mask in active_masks.items():
            try:
                terrain = TerrainType[terrain_name.upper()]
            except KeyError:
                continue
            for y in range(min(height, mask.height)):
                offset = y * mask.width
                for x in range(min(width, mask.width)):
                    if mask.values[offset + x]:
                        result.set(x, y, terrain)

        self._scatter_objects(result, config, stamp_info)

        if self.current_result is not None:
            self.previous_result = self.current_result.clone()
        self.current_result = result.clone()
        self.last_config = copy.deepcopy(config)
        return result

    # ------------------------------------------------------------------
    # Coast / water depth classification
    # ------------------------------------------------------------------
    def _apply_coast_and_depth(self, result: TerrainResult, config: TerrainConfig) -> None:
        width, height = result.width, result.height
        cells = result.cells
        water_ids = (int(TerrainType.WATER), int(TerrainType.LAKE))

        # Shallow water: water cells close to any land cell become WATER, deep stays LAKE.
        if config.shallow_width > 0:
            dist = [-1] * (width * height)
            queue: deque[int] = deque()
            max_d = config.shallow_width
            for y in range(height):
                row_offset = y * width
                for x in range(width):
                    idx = row_offset + x
                    if cells[idx] in water_ids:
                        has_land_neighbor = False
                        if x > 0 and cells[idx - 1] not in water_ids:
                            has_land_neighbor = True
                        elif x + 1 < width and cells[idx + 1] not in water_ids:
                            has_land_neighbor = True
                        elif y > 0 and cells[idx - width] not in water_ids:
                            has_land_neighbor = True
                        elif y + 1 < height and cells[idx + width] not in water_ids:
                            has_land_neighbor = True
                        if has_land_neighbor:
                            dist[idx] = 1
                            cells[idx] = int(TerrainType.WATER)
                            queue.append(idx)
                        else:
                            dist[idx] = 0
                            cells[idx] = int(TerrainType.LAKE)
                    else:
                        dist[idx] = -1
            while queue:
                idx = queue.popleft()
                d = dist[idx]
                if d >= max_d:
                    continue
                x = idx % width
                y = idx // width
                for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                    if 0 <= nx < width and 0 <= ny < height:
                        nidx = ny * width + nx
                        if dist[nidx] == 0:
                            dist[nidx] = d + 1
                            cells[nidx] = int(TerrainType.WATER)
                            queue.append(nidx)
        else:
            for idx in range(width * height):
                if cells[idx] == int(TerrainType.WATER):
                    cells[idx] = int(TerrainType.LAKE)

        # Beach: land cells near water become SAND.
        if config.beach_width > 0:
            beach_dist = [-1] * (width * height)
            queue = deque()
            max_b = config.beach_width
            for y in range(height):
                row_offset = y * width
                for x in range(width):
                    idx = row_offset + x
                    terrain = cells[idx]
                    if terrain in (int(TerrainType.GRASS), int(TerrainType.FOREST), int(TerrainType.DIRT)):
                        near_water = False
                        if x > 0 and cells[idx - 1] in water_ids:
                            near_water = True
                        elif x + 1 < width and cells[idx + 1] in water_ids:
                            near_water = True
                        elif y > 0 and cells[idx - width] in water_ids:
                            near_water = True
                        elif y + 1 < height and cells[idx + width] in water_ids:
                            near_water = True
                        if near_water:
                            beach_dist[idx] = 1
                            cells[idx] = int(TerrainType.SAND)
                            queue.append(idx)
            while queue:
                idx = queue.popleft()
                d = beach_dist[idx]
                if d >= max_b:
                    continue
                x = idx % width
                y = idx // width
                for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                    if 0 <= nx < width and 0 <= ny < height:
                        nidx = ny * width + nx
                        if beach_dist[nidx] == -1 and cells[nidx] in (
                            int(TerrainType.GRASS),
                            int(TerrainType.FOREST),
                            int(TerrainType.DIRT),
                        ):
                            beach_dist[nidx] = d + 1
                            cells[nidx] = int(TerrainType.SAND)
                            queue.append(nidx)

    @staticmethod
    def _stamp_line(
        result: TerrainResult,
        points: List[Tuple[int, int]],
        width: int,
        terrain: TerrainType,
    ) -> None:
        radius = max(0, (width - 1) // 2)
        for x, y in points:
            for oy in range(-radius, radius + 1):
                for ox in range(-radius, radius + 1):
                    if ox * ox + oy * oy <= radius * radius + 1:
                        result.set(x + ox, y + oy, terrain)

    @staticmethod
    def _bresenham(
        x0: int, y0: int, x1: int, y1: int
    ) -> List[Tuple[int, int]]:
        points = []
        dx, sx = abs(x1 - x0), 1 if x0 < x1 else -1
        dy, sy = -abs(y1 - y0), 1 if y0 < y1 else -1
        error = dx + dy
        while True:
            points.append((x0, y0))
            if x0 == x1 and y0 == y1:
                break
            doubled = 2 * error
            if doubled >= dy:
                error += dy
                x0 += sx
            if doubled <= dx:
                error += dx
                y0 += sy
        return points

    def _carve_road(
        self, result: TerrainResult, rng: random.Random, config: TerrainConfig
    ) -> None:
        width = config.road_width
        meander = config.road_meander
        if result.width < 2 or result.height < 2:
            return
        horizontal = rng.random() < 0.5
        points: List[Tuple[int, int]] = []
        if horizontal:
            y = rng.randrange(result.height)
            drift = 0
            for x in range(result.width):
                if rng.random() < meander * 0.55:
                    drift += rng.choice((-1, 0, 1))
                drift = max(-max(1, result.height // 3), min(max(1, result.height // 3), drift))
                yy = max(0, min(result.height - 1, y + drift))
                points.append((x, yy))
        else:
            x = rng.randrange(result.width)
            drift = 0
            for y in range(result.height):
                if rng.random() < meander * 0.55:
                    drift += rng.choice((-1, 0, 1))
                drift = max(-max(1, result.width // 3), min(max(1, result.width // 3), drift))
                xx = max(0, min(result.width - 1, x + drift))
                points.append((xx, y))
        radius = max(0, (width - 1) // 2)
        for x, y in points:
            for oy in range(-radius, radius + 1):
                for ox in range(-radius, radius + 1):
                    if ox * ox + oy * oy > radius * radius + 1:
                        continue
                    cx, cy = x + ox, y + oy
                    if not (0 <= cx < result.width and 0 <= cy < result.height):
                        continue
                    existing = result.get(cx, cy)
                    if existing in (TerrainType.RIVER, TerrainType.WATER, TerrainType.LAKE):
                        if config.river_crossings:
                            result.set(cx, cy, TerrainType.BRIDGE)
                        else:
                            result.set(cx, cy, TerrainType.ROAD)
                    else:
                        result.set(cx, cy, TerrainType.ROAD)

    def _carve_river(
        self, result: TerrainResult, rng: random.Random, config: TerrainConfig
    ) -> None:
        meander = config.river_meander
        points: List[Tuple[int, int]] = []
        vertical = rng.random() < 0.5
        if vertical:
            x = rng.randrange(result.width)
            drift = rng.choice((-1, 1))
            for y in range(result.height):
                if rng.random() < meander * 0.45:
                    x += drift
                elif rng.random() < meander * 0.35:
                    drift = rng.choice((-1, 0, 1)) or drift
                x = max(0, min(result.width - 1, x))
                points.append((x, y))
        else:
            y = rng.randrange(result.height)
            drift = rng.choice((-1, 1))
            for x in range(result.width):
                if rng.random() < meander * 0.45:
                    y += drift
                elif rng.random() < meander * 0.35:
                    drift = rng.choice((-1, 0, 1)) or drift
                y = max(0, min(result.height - 1, y))
                points.append((x, y))
        self._stamp_line(result, points, config.river_width, TerrainType.RIVER)

    # ------------------------------------------------------------------
    # Weighted variant selection + object scatter
    # ------------------------------------------------------------------
    @staticmethod
    def pick_weighted(entries: List[Dict[str, Any]], rng: random.Random) -> Dict[str, Any]:
        total = sum(float(entry.get("weight", 1.0)) for entry in entries)
        if total <= 0:
            return entries[0]
        target = rng.random() * total
        accum = 0.0
        for entry in entries:
            accum += float(entry.get("weight", 1.0))
            if accum >= target:
                return entry
        return entries[-1]

    def _scatter_objects(
        self,
        result: TerrainResult,
        config: TerrainConfig,
        stamp_info: Optional[Dict[str, Dict[str, int]]] = None,
    ) -> None:
        has_entries = any(config.resources.get(cat) for cat in OBJECT_CATEGORIES)
        if not has_entries:
            return
        info = stamp_info or {}
        salt = {"trees": 401, "bushes": 463, "rocks": 541, "decorations": 619}
        blocked_terrain = {
            int(TerrainType.WATER),
            int(TerrainType.LAKE),
            int(TerrainType.RIVER),
            int(TerrainType.ROAD),
            int(TerrainType.BRIDGE),
            int(TerrainType.MOUNTAIN),
        }
        occupied: set[Tuple[int, int]] = set()
        for obj in result.objects:
            for dy in range(obj.h):
                for dx in range(obj.w):
                    occupied.add((obj.col + dx, obj.row + dy))
        width, height = result.width, result.height

        for category in OBJECT_CATEGORIES:
            entries = config.resources.get(category) or []
            if not entries:
                continue
            params = config.scatter.get(category, DEFAULT_SCATTER[category])
            density = float(params.get("density", 0.0))
            if density <= 0.0:
                continue
            spacing = int(params.get("min_spacing", 1))
            cluster = float(params.get("cluster", 0.0))
            rng = random.Random((config.seed * 2654435761 + salt[category]) & 0xFFFFFFFF)
            noise_cache: Dict[Tuple[int, int], float] = {}
            cluster_scale = max(2.0, config.scale * 0.55)

            for y in range(height):
                for x in range(width):
                    terrain = result.cells[y * width + x]
                    if terrain in blocked_terrain:
                        continue
                    if category == "trees" and terrain not in (
                        int(TerrainType.GRASS),
                        int(TerrainType.FOREST),
                    ):
                        continue
                    if category == "bushes" and terrain not in (
                        int(TerrainType.GRASS),
                        int(TerrainType.FOREST),
                        int(TerrainType.SAND),
                    ):
                        continue
                    if category == "rocks" and terrain not in (
                        int(TerrainType.GRASS),
                        int(TerrainType.FOREST),
                        int(TerrainType.SAND),
                        int(TerrainType.DIRT),
                    ):
                        continue
                    if category == "decorations" and terrain not in (
                        int(TerrainType.GRASS),
                        int(TerrainType.FOREST),
                        int(TerrainType.DIRT),
                    ):
                        continue

                    boost = 1.0
                    if cluster > 0.0:
                        cluster_noise = self._smooth_noise(
                            x, y, cluster_scale, config.seed + salt[category], noise_cache
                        )
                        boost = 1.9 if cluster_noise > (1.0 - cluster) else 0.18
                    if category == "trees" and terrain == int(TerrainType.FOREST):
                        boost *= 1.6
                    probability = min(0.95, density * boost)
                    if rng.random() >= probability:
                        continue

                    entry = self.pick_weighted(entries, rng)
                    kind = entry.get("kind")
                    w, h = 1, 1
                    if kind == "tile":
                        w = max(1, int(entry.get("tiles_w", 1)))
                        h = max(1, int(entry.get("tiles_h", 1)))
                    elif kind == "stamp":
                        meta = info.get(str(entry.get("stamp_id", "")), {})
                        w = max(1, int(meta.get("w", entry.get("w", 1) or 1)))
                        h = max(1, int(meta.get("h", entry.get("h", 1) or 1)))
                    if x + w > width or y + h > height:
                        continue
                    footprint = [
                        (x + dx, y + dy) for dy in range(h) for dx in range(w)
                    ]
                    if any(
                        result.cells[fy * width + fx] in blocked_terrain
                        or (fx, fy) in occupied
                        for fx, fy in footprint
                    ):
                        continue
                    conflict = False
                    for fx, fy in footprint:
                        for oy in range(-spacing, spacing + 1):
                            for ox in range(-spacing, spacing + 1):
                                if (fx + ox, fy + oy) in occupied:
                                    conflict = True
                                    break
                            if conflict:
                                break
                        if conflict:
                            break
                    if conflict:
                        continue
                    occupied.update(footprint)
                    result.objects.append(
                        TerrainObject(category, x, y, entry, w, h)
                    )

    def restore_previous(self) -> Optional[TerrainResult]:
        if self.previous_result is None:
            return None
        restored = self.previous_result.clone()
        self.previous_result, self.current_result = self.current_result, restored
        return restored

    def add_preset(self, name: str, config: Optional[TerrainConfig] = None) -> str:
        preset_id = name.strip().casefold().replace(" ", "_")
        self.presets[preset_id] = TerrainPreset(
            name.strip(), copy.deepcopy(config or self.last_config)
        )
        return preset_id

    def remove_preset(self, preset_id: str) -> bool:
        builtin_ids = {name.casefold() for name in self.PRESET_NAMES}
        if preset_id in builtin_ids:
            return False
        return self.presets.pop(preset_id, None) is not None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "presets": {
                key: preset.to_dict() for key, preset in self.presets.items()
            },
            "last_config": self.last_config.to_dict(),
            "masks": {
                key: mask.to_dict() for key, mask in self.masks.items()
            },
        }

    def load_from_dict(self, data: Dict[str, Any]) -> None:
        self.presets = {
            key: TerrainPreset.from_dict(value)
            for key, value in data.get("presets", {}).items()
            if isinstance(value, dict)
        }
        self._ensure_default_presets()
        self.last_config = TerrainConfig.from_dict(
            data.get("last_config", {})
        )
        self.masks = {
            key: TerrainMask.from_dict(value)
            for key, value in data.get("masks", {}).items()
            if isinstance(value, dict)
        }
