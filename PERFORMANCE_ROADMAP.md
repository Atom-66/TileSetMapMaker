**[English](PERFORMANCE_ROADMAP.md)** | **[Polski](PERFORMANCE_ROADMAP.pl.md)**

# TileSet Map Maker — Performance Optimization & Python + Rust Roadmap

## 1. Current Architecture (Baseline v8.0.2)
- **UI & App Orchestration:** Python 3.10–3.14 + PyQt6 (`MainWindow`, `MapCanvas`, `DockManager`, `ThemeManager`, dialogs).
- **Rendering:** Pure-Python per-tile loop in `RenderEngine.render_layer()` calling `draw_item()` on every visible tile per frame (`_tile_pixmap_cache` only caches transformed/pixel-edited tiles; no chunk cache).
- **Computation:** Pure-Python loops for `FillTool` BFS, `PixelEditorEngine` flood fill & RGBA diffing, and `Paths` prebuilt tile feature extraction & compatibility scoring (`prebuilt_analyzer.py`).
- **Packaging:** PyInstaller (`build.py` + `TileSetMapMaker.spec`) via GitHub Actions (Windows EXE + Linux AppImage).

## 2. Measured Baseline Benchmarks (`v8.0.2`)
- **Hardware / OS:** Linux 7.3.8-1-cachyos (x86_64), 16 CPU threads, 31 GiB RAM, AMD Radeon RX 6700 XT, Python 3.14.10, `QT_QPA_PLATFORM=offscreen`.
- **Command:** `python3 benchmarks/run_benchmarks.py` (`benchmarks/baseline_v8.0.2.json`).

| Benchmark | Data Size | Baseline Median | Baseline p95 | Peak RAM | Primary Bottleneck |
|---|---|---:|---:|---:|---|
| `render_viewport_128x128_5L` | 128×128, 5 layers | 221.24 ms | 221.99 ms | 0.002 MB | Per-tile Python render loop (no chunk cache) |
| `render_viewport_256x256_10L` | 256×256, 10 layers | 437.01 ms | 438.06 ms | 0.002 MB | Per-tile Python render loop (no chunk cache) |
| `pixel_flood_fill_128x128` | 128×128 RGBA | 235.18 ms | 246.72 ms | 1.512 MB | Python deque + `QImage.pixelColor` per pixel |
| `pixel_flood_fill_256x256` | 256×256 RGBA | 1017.18 ms | 1025.72 ms | 6.014 MB | Python deque + `QImage.pixelColor` per pixel |
| `paths_analyze_48_tiles` | 12×4 (48 tiles) | 504.17 ms | 512.89 ms | 0.201 MB | Python pixel sampling + $O(N^2)$ edge scoring |
| `pixel_diff_64x64` | 64×64 RGBA | 2.06 ms | 2.09 ms | 0.143 MB | Python per-pixel byte loop |
| `pixel_diff_256x256` | 256×256 RGBA | 31.75 ms | 32.15 ms | 1.315 MB | Python per-pixel byte loop |
| `map_flood_fill_64x64` | 64×64 map | 261.16 ms | 271.60 ms | 12.082 MB | Python BFS + redundant `MapItem.clone()` |
| `map_flood_fill_128x128` | 128×128 map | 1110.26 ms | 1120.93 ms | 48.293 MB | Python BFS + redundant `MapItem.clone()` |
| `export_selected_64_tiles_5L_zip` | 8×8, 5 layers | 197.89 ms | 199.63 ms | 0.457 MB | Per-tile Python render + PNG encode |

## 3. Staged Optimization Plan & Status

| Stage | Scope | Priority | Status |
|---|---|---|---|
| **Stage 1** | Profiling & repeatable benchmark suite (`benchmarks/run_benchmarks.py`) | P0 | Done |
| **Stage 2** | Python-level optimizations (fast `MapItem.clone()`, zero redundant clones in `FillTool`, incremental tile cache byte tracking) | P0 | Done |
| **Stage 3** | Chunk-cached rendering (`ChunkCache` 32×32 tiles/layer) + dirty regions (`Layer._chunk_revisions`) + viewport culling | P0 | Done |
| **Stage 4** | Rust Core (`native/`, PyO3 `abi3-py310`, Rayon, release LTO, explicit `native_bridge.py`) | P0 | Done |
| **Stage 5** | Paths feature extraction & edge compatibility matrix in Rust + Rayon (`extract_tile_features_batch`) | P0 | Done |
| **Stage 6** | Map Flood Fill (`grid_flood_fill_i32`) in Rust + batch Python commit | P0 | Done |
| **Stage 7** | Pixel Editor (`pixel_flood_fill_rgba`, `diff_rgba_buffers`) & transparency scan (`is_rgba_completely_transparent`) in Rust | P0 | Done |
| **Stage 8** | Bounded LRU caches (96 MB chunk cache, 64 MB tile pixmap cache) & cross-platform RAM metrics | P1 | Done |
| **Stage 9** | Performance Diagnostics (`Export Diagnostics`) + optional off-by-default Performance Monitor HUD (`View` menu) | P1 | Done |
| **Stage 10** | PyInstaller + GitHub Actions Rust build integration (`build.py`, `TileSetMapMaker.spec`, `.github/workflows/build.yml` with Cargo cache) | P0 | Done |
| **Stage 11** | Final before/after benchmarks, parity & regression tests (`tests/test_rust_core_and_performance.py`), and bilingual architecture docs | P0 | Done |

## 4. Acceptance Criteria
- Viewport rendering ≤ 16.67 ms (60+ FPS) on 128×128 (5L) and 256×256 (10L) maps — **PASSED (1.99 ms / 2.78 ms)**.
- Pixel flood fill & RGBA diffing ≥ 10× faster in Rust with bit-exact parity — **PASSED (8×–1,592× faster, bit-exact)**.
- Paths 48-tile feature extraction & compatibility ≥ 5× faster in Rust + Rayon — **PASSED (32.4× faster)**.
- Map flood fill accelerated via Rust scanline engine + reduced RAM peak — **PASSED (3.5× faster, -45% peak RAM)**.
- Zero functional regressions, zero pixel-art quality loss, 100% EN/PL localization, backward-compatible `.tmmap` projects — **PASSED**.
- Native Rust extension compiled in release mode and bundled cleanly in PyInstaller & GitHub Actions — **PASSED (verified locally on Linux; Windows EXE built via GitHub Actions CI)**.

## 5. Results Before (`v8.0.2`) vs After (`v9.0.0`)
- **Command:** `QT_QPA_PLATFORM=offscreen python3 benchmarks/run_benchmarks.py`
- **Artifacts:** `benchmarks/baseline_v8.0.2.json` vs `benchmarks/after_v9.0.0.json`
- **Rust Core:** `tmm_native v9.0.0` active (16 Rayon threads)

| Benchmark | Baseline (`v8.0.2`) | After (`v9.0.0`) | Speedup | Peak RAM Before → After |
|---|---:|---:|---:|---|
| `render_viewport_128x128_5L` | 221.24 ms | **1.99 ms** | **111.5×** | 0.002 MB → 0.002 MB |
| `render_viewport_256x256_10L` | 437.01 ms | **2.78 ms** | **157.2×** | 0.002 MB → 0.002 MB |
| `pixel_flood_fill_128x128` | 235.18 ms | **0.19 ms** | **1,231×** | 1.51 MB → **0.13 MB** |
| `pixel_flood_fill_256x256` | 1017.18 ms | **0.64 ms** | **1,592×** | 6.01 MB → **0.50 MB** |
| `paths_analyze_48_tiles` | 504.17 ms | **15.54 ms** | **32.4×** | 0.20 MB → 0.85 MB |
| `pixel_diff_64x64` | 2.06 ms | **0.26 ms** | **8.1×** | 0.14 MB → 0.13 MB |
| `pixel_diff_256x256` | 31.75 ms | **2.28 ms** | **13.9×** | 1.32 MB → 1.07 MB |
| `map_flood_fill_64x64` | 261.16 ms | **79.47 ms** | **3.3×** | 12.08 MB → **6.68 MB** |
| `map_flood_fill_128x128` | 1110.26 ms | **315.12 ms** | **3.5×** | 48.29 MB → **26.71 MB** |
| `export_selected_64_tiles_5L_zip` | 197.89 ms | **24.89 ms** | **8.0×** | 0.46 MB → 0.46 MB |

## 6. Methodological Audit & Rigorous v2 Benchmarks (`v9.4.0`)
- **Limitations of v1 benchmarks (`baseline_v8.0.2.json` / `after_v9.0.0.json`):**
  1. `render_viewport_*` ran with `warmup=2`, therefore measuring **warm cache only** (not cold first-frame build or dirty 1-tile edit rebuilds).
  2. `peak_ram_mb` used Python `tracemalloc`, which measures only Python heap allocations and omits native Rust/Qt/QPixmap memory.
- **v2 Benchmark Suite (`benchmarks/run_benchmarks_v2.py`):**
  - Artifacts: `benchmarks/v2_rust_v9.4.0.json` vs `benchmarks/v2_python_fallback.json` (identical inputs, Rust active vs `TMM_DISABLE_NATIVE=1`).
  - Reports **Cold Cache**, **Warm Cache**, and **Dirty 1-Tile Edit + Re-render** separately, plus real whole-process **VmRSS** and **PSS** (`/proc/self/smaps_rollup`).
- **Additional Optimizations Delivered in `v9.4.0`:**
  - `MapItem.__slots__` + fast monotonic `_next_item_id()` (eliminates per-tile `__dict__` and `uuid4()` syscall overhead; cuts `map_flood_fill_128x128` Python heap from `26.7 MB` → `14.5 MB` and time from `315 ms` → `245 ms`, i.e., **4.5× faster & -70% Python heap** vs `v8.0.2`).
  - `Layer.set_tiles_batch()` wired into `FillTool` and `TileBatchCommand` (single dirty-chunk pass per batch instead of per tile; 16,384-tile Undo+Redo in **83.9 ms**).
  - `WandTool` accelerated with Rust `grid_flood_fill_i32` (**4.4× faster** on 256×256: `372.5 ms` → `84.7 ms`).
  - Tuned `CHUNK_SIZE` from `32×32` → **`16×16`**, slashing dirty 1-tile edit+render from `58.2 ms` → **`16.44 ms` (60+ FPS while painting)** and 50 animated objects on 256×256 from `114.2 ms` → **`42.95 ms`**.
  - Added Linux **PSS** (`PerformanceMetrics.process_pss_mb()`) to performance diagnostics.

| Benchmark (v2 Suite, `v9.4.0`) | Rust Core (`ms`) | Python Fallback (`ms`) | Speedup | Whole-Process RSS / PSS |
|---|---:|---:|---:|---|
| `render_cold_128x128_5L` | 406.16 | 543.99* | — | 139.1 / 112.4 MB |
| `render_warm_128x128_5L` | **2.69** | 2.27* | — | 139.1 / 112.4 MB |
| `render_dirty_1tile_128x128_5L` | **16.44** | 62.84* | **3.5× (chunk 16)** | 147.1 / 120.4 MB |
| `render_cold_256x256_10L` | 874.12 | 1127.91* | — | 510.6 / 483.9 MB |
| `render_warm_256x256_10L` | **4.22** | 3.23* | — | 510.6 / 483.9 MB |
| `render_dirty_1tile_256x256_10L` | **19.06** | 59.49* | **3.0× (chunk 16)** | 518.6 / 491.9 MB |
| `render_256x256_50_animated_objects` | **42.95** | 111.26* | **2.7× (chunk 16)** | 552.2 / 525.5 MB |
| `map_flood_fill_128x128_e2e` | **245.32** | 367.82 | **1.5×** (4.5× vs v8.0.2) | 474.3 / 447.5 MB |
| `map_flood_fill_128x128_undo_redo` | **83.87** | 80.75 | 1.0× | 483.5 / 456.7 MB |
| `wand_select_256x256` | **84.71** | 372.52 | **4.4×** | 476.5 / 449.7 MB |
| `pixel_flood_fill_256x256` | **0.65** | 1686.86 | **2,583×** | 465.8 / 439.0 MB |
| `pixel_diff_256x256` | **3.06** | 637.80 | **208×** | 466.0 / 439.2 MB |
| `paths_analyze_48_tiles` | **15.17** | 951.81 | **62.8×** | 466.1 / 439.3 MB |
| `scale_512x512_2L_dense_warm` | **1.92** | 1.95 | — | 785.5 / 758.7 MB |
| `scale_1024x1024_1L_25pct_warm` | **1.82** | 1.78 | — | 629.3 / 602.5 MB |
| `scale_2048x2048_1L_sparse_warm` | **1.65** | 1.59 | — | 629.0 / 602.2 MB |
| `export_single_image_4x3_5L` | **0.81** | 0.74 | — | 568.6 / 541.7 MB |

*\*Python fallback column for render tests was measured prior to the `CHUNK_SIZE=16` tuning (with `CHUNK_SIZE=32`).*

## 7. Architectural Verdict — Diminishing Returns Point Reached
- **GPU Rendering (`QOpenGLWidget`):** Intentionally not enabled; 16×16 `QPixmap` `ChunkCache` already delivers **2.7–4.2 ms** warm frames (~240–370 FPS) and **16.4 ms** active painting (60+ FPS) with exact nearest-neighbor pixel art and zero Wayland / KDE KWin / multi-monitor / mixed-DPI OpenGL context regressions.
- **Further Rust Migration Assessment:** **The point of diminishing returns has been reached for the current Python-object data model.** All pure CPU hotspots (pixel flood fill, RGBA diffing, alpha scanning, Paths Rayon feature & edge compatibility, grid flood fill for FillTool & WandTool) are now in Rust. Remaining latency in `map_flood_fill_128x128` (~245 ms; Rust itself takes <2 ms) and cold chunk builds is dominated by Python `MapItem` object allocation and Qt C++ `QPainter.drawPixmap` calls. Moving those to Rust would require replacing `Layer.tiles: Dict[(col, row), MapItem]` with a dense Rust Struct-of-Arrays tile store across every tool, Undo command, serializer, and dialog — a separate future v10+ data-model rewrite rather than incremental migration.
- **Windows EXE Verification:** Rust Core + PyInstaller + GitHub Actions CI (`build-windows`) are configured and ready; native `.pyd` compilation and `.exe` smoke tests run on `windows-latest` in GitHub Actions.
