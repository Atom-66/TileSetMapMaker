# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
from .models import (
    EDGE_DIRECTIONS,
    OPPOSITE_EDGE,
    VARIANT_ROLES,
    EdgeSignature,
    PathVariant,
    CustomPathVariant,
    Placement,
    CompatibilityResult,
    SheetAnalysis,
)
from .analyzer import TileAnalyzer
from .connection_rules import ConnectionRuleEngine
from .solver import PathSolver
from .renderer import PathMapRenderer
from .prebuilt_analyzer import (
    TILESETTER_12X4_GRID,
    TileEdgeFeature,
    MaterialGroupInfo,
    PrebuiltAnalysisResult,
    PrebuiltLayoutInfo,
    extract_tile_feature,
    compute_edge_compatibility,
    detect_material_groups,
    detect_sheet_material_groups,
    detect_tilesetter_12x4_layout,
    detect_tilesetter_4x12_layout,
    detect_tilesetter_blocks_in_sheet,
    detect_prebuilt_layout_organization,
    analyze_prebuilt_region,
)

__all__ = [
    "EDGE_DIRECTIONS",
    "OPPOSITE_EDGE",
    "VARIANT_ROLES",
    "EdgeSignature",
    "PathVariant",
    "CustomPathVariant",
    "Placement",
    "CompatibilityResult",
    "SheetAnalysis",
    "TileAnalyzer",
    "ConnectionRuleEngine",
    "PathSolver",
    "PathMapRenderer",
    "TileEdgeFeature",
    "MaterialGroupInfo",
    "PrebuiltAnalysisResult",
    "extract_tile_feature",
    "compute_edge_compatibility",
    "detect_material_groups",
    "analyze_prebuilt_region",
]
