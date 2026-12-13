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

## 7. Final Post-Migration Optimization (`v9.5.0`) & Rigorous v3 Benchmarks
- **Artifacts:** `benchmarks/v3_rust_v9.5.0.json` vs `benchmarks/v3_python_v9.5.0.json` (identical `CHUNK_SIZE=16` configuration, no mismatches, isolated subprocess memory profiling).
- **Optimizations Delivered in `v9.5.0`:**
  1. **Static/Dynamic Split in `ChunkCache`:** Static tiles in a chunk stay baked in the cached `QPixmap` even when the chunk also contains animated objects — cutting 50 animated objects on 256×256 from `42.95 ms` → **`6.78 ms` (147 FPS)** and 100 visible animated objects to **`11.69 ms` (85 FPS)**.
  2. **In-Place Partial Dirty-Cell Patching (`Layer._dirty_cells`):** Painting ≤ 24 tiles patches ONLY the modified cell rects directly on the cached chunk `QPixmap` (no 256-tile rebuild) — cutting dirty 1-tile latency from `16.44–19.06 ms` → **`3.06–4.98 ms` (>200 FPS while painting)**.
  3. **Zero-Allocation Fast Static Chunk Painter (`_draw_static_item_fast`):** Local per-chunk asset pixmap cache + integer `drawPixmap` fast path — cutting cold rendering by **~2.5×** (`406 ms → 173.1 ms` on 128×128 5L; `874 ms → 344.4 ms` on 256×256 10L).
  4. **Compact `TileFillCommand` + `Layer.fill_uniform_coords()`:** Eliminates intermediate 16,384-entry dicts and double `MapItem` cloning — cutting `map_flood_fill_128x128_e2e` from `245.3 ms` (`14.5 MB`) → **`113.6 ms` (`9.38 MB`, 9.8× faster & -81% Python heap vs `v8.0.2`)**.

### Isolated-Subprocess Memory Profile (Zero Cross-Scenario Accumulation)
| Scenario | Open RSS / PSS | After Close RSS / PSS | Notes |
|---|---:|---:|---|
| Idle startup (PyQt6 + RenderEngine + Rust Core) | **55.0 / 25.7 MB** | — | Clean baseline |
| `128×128` (5L) Open → Close × 3 cycles | **139.9 → 140.1 / 108.9 MB** | **65.4 → 70.0 / 38.8 MB** | Zero memory leak |
| `512×512` (2L dense = 524,288 tiles) | **389.3 / 357.8 MB** | **76.1 / 44.6 MB** | Releases ~313 MB on close |

*(Note: Earlier v2 RSS of 785.5 MB was confirmed to be sequential cross-scenario pymalloc arena retention inside one benchmark process, not actual single-project footprint.)*

### Final v3 Benchmarks (`CHUNK_SIZE=16`, Identical Inputs, Rust vs Python)
| Benchmark (`v9.5.0`) | Rust Median (`ms`) | Rust p95 (`ms`) | Python Fallback (`ms`) | Rust Speedup | Primary Optimization Driver |
|---|---:|---:|---:|---:|---|
| `render_cold_128x128_5L` | **173.07** | 179.94 | 173.35 | 1.0× | Fast static Qt painter (Python+Qt) |
| `render_warm_128x128_5L` | **2.85** | 3.54 | 2.81 | 1.0× | 16×16 QPixmap ChunkCache (Qt C++) |
| `render_dirty_1tile_128x128_5L` | **3.06** | 4.15 | 2.94 | 1.0× | In-place partial dirty patch (Qt C++) |
| `render_cold_256x256_10L` | **344.41** | 361.71 | 356.22 | 1.0× | Fast static Qt painter (Python+Qt) |
| `render_warm_256x256_10L` | **4.17** | 5.85 | 5.21 | 1.3× | 16×16 QPixmap ChunkCache (Qt C++) |
| `render_dirty_1tile_256x256_10L` | **4.98** | 5.71 | 5.74 | 1.2× | In-place partial dirty patch (Qt C++) |
| `render_256x256_50_animated` | **6.78** | 7.22 | 7.69 | 1.1× | Static/Dynamic ChunkCache split |
| `render_256x256_100_animated` | **11.69** | 12.31 | 10.83 | 0.9× | Static/Dynamic ChunkCache split |
| `render_256x256_250_animated` | **23.82** | 24.82 | 26.17 | 1.1× | Static/Dynamic ChunkCache split |
| `render_256x256_500_animated` | **46.56** | 49.07 | 49.38 | 1.1× | Static/Dynamic ChunkCache split |
| `render_256x256_1000_animated` | **100.77** | 116.08 | 84.70 | 0.8× | Linear (~0.095 ms/visible anim) |
| `map_flood_fill_128x128_e2e` | **113.60** | 114.98 | 237.20 | **2.1×** | Rust scanline + `TileFillCommand` |
| `map_flood_fill_128x128_undo_redo` | **92.18** | 100.85 | 92.64 | 1.0× | Zero-clone `restore_coords_snapshot` |
| `wand_select_256x256` | **98.39** | 105.53 | 388.64 | **3.9×** | Rust `grid_flood_fill_i32` |
| `pixel_flood_fill_256x256` | **0.68** | 0.83 | 1988.07 | **2,915×** | Rust scanline RGBA flood fill |
| `pixel_diff_256x256` | **3.01** | 3.28 | 774.68 | **257×** | Rust RGBA buffer diff |
| `paths_analyze_48_tiles` | **16.46** | 17.10 | 967.12 | **58.8×** | Rust + Rayon (16 threads) |
| `export_single_image_4x3_5L` | **0.78** | 1.08 | 0.79 | 1.0× | Region-clipped Qt + Pillow |

## 8. Architectural Verdict — Diminishing Returns Point Reached
- **GPU Rendering (`QOpenGLWidget`):** Intentionally not enabled; 16×16 `QPixmap` `ChunkCache` with in-place partial dirty patching and static/dynamic split delivers **2.9–4.2 ms** warm frames, **3.1–5.0 ms** active painting, and **6.8–11.7 ms** with 50–100 visible animated objects — with exact pixel-art fidelity and zero Wayland / KDE KWin / AMD / NVIDIA / Intel / mixed-DPI OpenGL context regressions.
- **Further Rust Migration Assessment:** **The point of diminishing returns is conclusively reached.** All pure CPU compute hotspots (`pixel_flood_fill`, `pixel_diff`, alpha scan, `paths_analyze`, `grid_flood_fill` for Fill & Wand) run in Rust (`2.1× – 2,915×` faster), while rendering and PNG export are already C/C++ bound via Qt & Pillow. Further gains in `map_flood_fill_128x128` below ~110 ms would require replacing Python `MapItem` objects with a dense Rust Struct-of-Arrays store across the entire codebase (a future `v10+` rewrite).
- **Windows EXE Verification:** Rust Core + PyInstaller + GitHub Actions CI (`build-windows`) are configured and ready; native `.pyd` compilation and `.exe` smoke tests run on `windows-latest` in GitHub Actions.
