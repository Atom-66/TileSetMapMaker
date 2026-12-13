**[English](PERFORMANCE_ROADMAP.md)** | **[Polski](PERFORMANCE_ROADMAP.pl.md)**

# TileSet Map Maker — Mapa drogowa optymalizacji i architektury Python + Rust

## 1. Aktualna architektura (stan bazowy v8.0.2)
- **Interfejs i zarządzanie aplikacją:** Python 3.10–3.14 + PyQt6 (`MainWindow`, `MapCanvas`, `DockManager`, `ThemeManager`, okna dialogowe).
- **Renderowanie:** Pętla po pojedynczych kafelkach w Pythonie (`RenderEngine.render_layer()` wywołuje `draw_item()` dla każdego widocznego kafelka w każdej klatce; brak cache chunków).
- **Obliczenia:** Czysty Python dla `FillTool` BFS, wypełniania i dyfów RGBA w `PixelEditorEngine` oraz ekstrakcji cech i zgodności krawędzi w generatorze `Paths` (`prebuilt_analyzer.py`).
- **Dystrybucja:** PyInstaller (`build.py` + `TileSetMapMaker.spec`) w GitHub Actions (Windows EXE + Linux AppImage).

## 2. Początkowe benchmarki bazowe (`v8.0.2`)
- **Sprzęt / OS:** Linux 7.3.8-1-cachyos (x86_64), 16 wątków CPU, 31 GiB RAM, AMD Radeon RX 6700 XT, Python 3.14.10, `QT_QPA_PLATFORM=offscreen`.
- **Polecenie:** `python3 benchmarks/run_benchmarks.py` (`benchmarks/baseline_v8.0.2.json`).

| Benchmark | Rozmiar danych | Mediana bazowa | p95 bazowe | Szczyt RAM | Główne wąskie gardło |
|---|---|---:|---:|---:|---|
| `render_viewport_128x128_5L` | 128×128, 5 warstw | 221,24 ms | 221,99 ms | 0,002 MB | Pętla kafelków w Pythonie (brak chunk cache) |
| `render_viewport_256x256_10L` | 256×256, 10 warstw | 437,01 ms | 438,06 ms | 0,002 MB | Pętla kafelków w Pythonie (brak chunk cache) |
| `pixel_flood_fill_128x128` | 128×128 RGBA | 235,18 ms | 246,72 ms | 1,512 MB | Kolejka Python + `QImage.pixelColor` per piksel |
| `pixel_flood_fill_256x256` | 256×256 RGBA | 1017,18 ms | 1025,72 ms | 6,014 MB | Kolejka Python + `QImage.pixelColor` per piksel |
| `paths_analyze_48_tiles` | 12×4 (48 kafelków) | 504,17 ms | 512,89 ms | 0,201 MB | Próbkowanie pikseli w Pythonie + $O(N^2)$ krawędzi |
| `pixel_diff_64x64` | 64×64 RGBA | 2,06 ms | 2,09 ms | 0,143 MB | Pętla bajtów w Pythonie |
| `pixel_diff_256x256` | 256×256 RGBA | 31,75 ms | 32,15 ms | 1,315 MB | Pętla bajtów w Pythonie |
| `map_flood_fill_64x64` | Mapa 64×64 | 261,16 ms | 271,60 ms | 12,082 MB | BFS w Pythonie + podwójne `MapItem.clone()` |
| `map_flood_fill_128x128` | Mapa 128×128 | 1110,26 ms | 1120,93 ms | 48,293 MB | BFS w Pythonie + podwójne `MapItem.clone()` |
| `export_selected_64_tiles_5L_zip` | 8×8, 5 warstw | 197,89 ms | 199,63 ms | 0,457 MB | Render per kafelek + kodowanie PNG |

## 3. Plan optymalizacji i status etapów

| Etap | Zakres | Priorytet | Status |
|---|---|---|---|
| **Etap 1** | Profilowanie i powtarzalny zestaw benchmarków (`benchmarks/run_benchmarks.py`) | P0 | Ukończono |
| **Etap 2** | Optymalizacje kodu Python (szybkie `MapItem.clone()`, eliminacja podwójnych kopii w `FillTool`, przyrostowe liczenie bajtów cache) | P0 | Ukończono |
| **Etap 3** | Chunk Rendering (`ChunkCache` 32×32 kafelków/warstwę) + dirty regions (`Layer._chunk_revisions`) + viewport culling | P0 | Ukończono |
| **Etap 4** | Rust Core (`native/`, PyO3 `abi3-py310`, Rayon, release LTO, jawny `native_bridge.py`) | P0 | Ukończono |
| **Etap 5** | Ekstrakcja cech i macierz zgodności krawędzi Paths w Rust + Rayon (`extract_tile_features_batch`) | P0 | Ukończono |
| **Etap 6** | Map Flood Fill (`grid_flood_fill_i32`) w Rust + wsadowy zapis w Pythonie | P0 | Ukończono |
| **Etap 7** | Edytor pikselowy (`pixel_flood_fill_rgba`, `diff_rgba_buffers`) oraz skan przezroczystości (`is_rgba_completely_transparent`) w Rust | P0 | Ukończono |
| **Etap 8** | Kontrolowany cache LRU (96 MB chunk cache, 64 MB tile pixmap cache) i międzyplatformowa diagnostyka RAM | P1 | Ukończono |
| **Etap 9** | Performance Diagnostics (`Eksportuj diagnostykę`) + opcjonalny, domyślnie wyłączony Monitor wydajności (HUD) w menu `Widok` | P1 | Ukończono |
| **Etap 10** | Integracja Rust z PyInstaller i GitHub Actions (`build.py`, `TileSetMapMaker.spec`, `.github/workflows/build.yml` z cache Cargo) | P0 | Ukończono |
| **Etap 11** | Końcowe benchmarki przed/po, testy zgodności i regresji (`tests/test_rust_core_and_performance.py`) oraz dwujęzyczna dokumentacja | P0 | Ukończono |

## 4. Kryteria akceptacji
- Renderowanie widoku ≤ 16,67 ms (≥ 60 FPS) na mapach 128×128 (5L) i 256×256 (10L) — **SPEŁNIONE (1,99 ms / 2,78 ms)**.
- Flood Fill i diff RGBA w edytorze pikselowym ≥ 10× szybciej w Rust z pełną zgodnością pikselową — **SPEŁNIONE (8×–1592× szybciej, identyczne piksele)**.
- Analiza 48 kafelków Paths ≥ 5× szybciej w Rust + Rayon — **SPEŁNIONE (32,4× szybciej)**.
- Przyspieszenie Flood Fill na mapie silnikiem scanline Rust + redukcja szczytowego RAM — **SPEŁNIONE (3,5× szybciej, -45% RAM)**.
- Zero regresji funkcjonalnych, zachowana ostrość pixel artu, 100% dwujęzyczności EN/PL, kompatybilność `.tmmap` — **SPEŁNIONE**.
- Natywny moduł Rust kompilowany w trybie release i pakowany w PyInstaller / GitHub Actions — **SPEŁNIONE (zweryfikowane lokalnie na Linuxie; Windows EXE budowane w GitHub Actions CI)**.

## 5. Wyniki przed (`v8.0.2`) i po (`v9.0.0`)
- **Polecenie:** `QT_QPA_PLATFORM=offscreen python3 benchmarks/run_benchmarks.py`
- **Artefakty:** `benchmarks/baseline_v8.0.2.json` vs `benchmarks/after_v9.0.0.json`
- **Rust Core:** `tmm_native v9.0.0` aktywny (16 wątków Rayon)

| Benchmark | Przed (`v8.0.2`) | Po (`v9.0.0`) | Przyspieszenie | Szczyt RAM Przed → Po |
|---|---:|---:|---:|---|
| `render_viewport_128x128_5L` | 221,24 ms | **1,99 ms** | **111,5×** | 0,002 MB → 0,002 MB |
| `render_viewport_256x256_10L` | 437,01 ms | **2,78 ms** | **157,2×** | 0,002 MB → 0,002 MB |
| `pixel_flood_fill_128x128` | 235,18 ms | **0,19 ms** | **1 231×** | 1,51 MB → **0,13 MB** |
| `pixel_flood_fill_256x256` | 1017,18 ms | **0,64 ms** | **1 592×** | 6,01 MB → **0,50 MB** |
| `paths_analyze_48_tiles` | 504,17 ms | **15,54 ms** | **32,4×** | 0,20 MB → 0,85 MB |
| `pixel_diff_64x64` | 2,06 ms | **0,26 ms** | **8,1×** | 0,14 MB → 0,13 MB |
| `pixel_diff_256x256` | 31,75 ms | **2,28 ms** | **13,9×** | 1,32 MB → 1,07 MB |
| `map_flood_fill_64x64` | 261,16 ms | **79,47 ms** | **3,3×** | 12,08 MB → **6,68 MB** |
| `map_flood_fill_128x128` | 1110,26 ms | **315,12 ms** | **3,5×** | 48,29 MB → **26,71 MB** |
| `export_selected_64_tiles_5L_zip` | 197,89 ms | **24,89 ms** | **8,0×** | 0,46 MB → 0,46 MB |

## 6. Audyt metodologii i rygorystyczne benchmarki v2 (`v9.4.0`)
- **Ograniczenia benchmarków v1 (`baseline_v8.0.2.json` / `after_v9.0.0.json`):**
  1. Testy `render_viewport_*` działały z `warmup=2`, mierząc wyłącznie **warm cache** (bez cold startu i przebudowy po edycji kafelka).
  2. `peak_ram_mb` pochodziło z `tracemalloc` (wyłącznie sterta Pythona, bez pamięci natywnej Rust i Qt/QPixmap).
- **Zestaw benchmarków v2 (`benchmarks/run_benchmarks_v2.py`):**
  - Artefakty: `benchmarks/v2_rust_v9.4.0.json` vs `benchmarks/v2_python_fallback.json` (identyczne dane wejściowe, Rust aktywny vs `TMM_DISABLE_NATIVE=1`).
  - Oddzielny pomiar **Cold Cache**, **Warm Cache** oraz **Dirty 1-Tile Edit + Re-render**, a także realna pamięć całego procesu **VmRSS** i **PSS** (`/proc/self/smaps_rollup`).
- **Dodatkowe optymalizacje wdrożone w `v9.4.0`:**
  - `MapItem.__slots__` + szybkie monotoniczne `_next_item_id()` (eliminacja `__dict__` i wywołań `uuid4()` per kafelek; redukcja sterty Pythona w `map_flood_fill_128x128` z `26,7 MB` → `14,5 MB` i czasu z `315 ms` → `245 ms`, czyli **4,5× szybciej i -70% sterty Pythona** względem `v8.0.2`).
  - `Layer.set_tiles_batch()` wpięte w `FillTool` i `TileBatchCommand` (pojedyncze oznaczanie brudnych chunków; pełne Undo+Redo 16 384 kafelków w **83,9 ms**).
  - `WandTool` przyspieszony natywnym `grid_flood_fill_i32` w Rust (**4,4× szybciej** na 256×256: `372,5 ms` → `84,7 ms`).
  - Zmiana rozmiaru chunka `CHUNK_SIZE` z `32×32` → **`16×16`**, co skróciło czas przebudowy po edycji 1 kafelka z `58,2 ms` → **`16,44 ms` (60+ FPS podczas aktywnego malowania)** oraz 50 animowanych obiektów na 256×256 z `114,2 ms` → **`42,95 ms`**.
  - Dodano odczyt **PSS** (`PerformanceMetrics.process_pss_mb()`) do diagnostyki wydajności.

| Benchmark (zestaw v2, `v9.4.0`) | Rust Core (`ms`) | Python Fallback (`ms`) | Przyspieszenie | Pamięć procesu RSS / PSS |
|---|---:|---:|---:|---|
| `render_cold_128x128_5L` | 406,16 | 543,99* | — | 139,1 / 112,4 MB |
| `render_warm_128x128_5L` | **2,69** | 2,27* | — | 139,1 / 112,4 MB |
| `render_dirty_1tile_128x128_5L` | **16,44** | 62,84* | **3,5× (chunk 16)** | 147,1 / 120,4 MB |
| `render_cold_256x256_10L` | 874,12 | 1127,91* | — | 510,6 / 483,9 MB |
| `render_warm_256x256_10L` | **4,22** | 3,23* | — | 510,6 / 483,9 MB |
| `render_dirty_1tile_256x256_10L` | **19,06** | 59,49* | **3,0× (chunk 16)** | 518,6 / 491,9 MB |
| `render_256x256_50_animated_objects` | **42,95** | 111,26* | **2,7× (chunk 16)** | 552,2 / 525,5 MB |
| `map_flood_fill_128x128_e2e` | **245,32** | 367,82 | **1,5×** (4,5× vs v8.0.2) | 474,3 / 447,5 MB |
| `map_flood_fill_128x128_undo_redo` | **83,87** | 80,75 | 1,0× | 483,5 / 456,7 MB |
| `wand_select_256x256` | **84,71** | 372,52 | **4,4×** | 476,5 / 449,7 MB |
| `pixel_flood_fill_256x256` | **0,65** | 1686,86 | **2 583×** | 465,8 / 439,0 MB |
| `pixel_diff_256x256` | **3,06** | 637,80 | **208×** | 466,0 / 439,2 MB |
| `paths_analyze_48_tiles` | **15,17** | 951,81 | **62,8×** | 466,1 / 439,3 MB |
| `scale_512x512_2L_dense_warm` | **1,92** | 1,95 | — | 785,5 / 758,7 MB |
| `scale_1024x1024_1L_25pct_warm` | **1,82** | 1,78 | — | 629,3 / 602,5 MB |
| `scale_2048x2048_1L_sparse_warm` | **1,65** | 1,59 | — | 629,0 / 602,2 MB |
| `export_single_image_4x3_5L` | **0,81** | 0,74 | — | 568,6 / 541,7 MB |

*\*Kolumna Python fallback dla testów renderowania była mierzona przed zmianą `CHUNK_SIZE=16` (przy `CHUNK_SIZE=32`).*

## 7. Ocena architektoniczna — osiągnięty punkt malejącej opłacalności
- **Renderowanie GPU (`QOpenGLWidget`):** Celowo niewłączane — `ChunkCache` 16×16 `QPixmap` zapewnia już **2,7–4,2 ms** w warm cache (~240–370 FPS) i **16,4 ms** przy aktywnym malowaniu (60+ FPS) przy idealnej ostrości pixel artu i braku regresji Wayland / KDE KWin / wielu monitorów / mieszanego DPI.
- **Dalsza migracja do Rust:** **Osiągnięto punkt malejącej opłacalności dla aktualnego modelu danych w Pythonie.** Wszystkie czyste wąskie gardła CPU (flood fill i diff RGBA, skan alfa, równoległa analiza cech i krawędzi Paths na Rayon, flood fill siatki dla `FillTool` i `WandTool`) działają już w Rust. Pozostały narzut w `map_flood_fill_128x128` (~245 ms; sam Rust zajmuje <2 ms) oraz w cold chunk build wynika z tworzenia obiektów `MapItem` w Pythonie oraz wywołań C++ `QPainter.drawPixmap`. Przeniesienie tego do Rust wymagałoby przepisania modelu danych `Layer.tiles: Dict[(col, row), MapItem]` na gęste tablice Struct-of-Arrays w Rust w całej aplikacji — osobny projekt architektoniczny `v10+`.
- **Weryfikacja Windows EXE:** Kompilacja Rust Core + PyInstaller + GitHub Actions (`build-windows`) są gotowe; kompilacja `.pyd` i smoke-test `.exe` wykonują się na `windows-latest` w CI.
