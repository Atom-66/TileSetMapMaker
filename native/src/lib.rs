// SPDX-License-Identifier: GPL-2.0-or-later
// Copyright (C) 2026 Atom-66
//! PyO3 Python extension module `tmm_native` for TileSet Map Maker.

mod map;
mod paths;
mod pixels;

use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDict, PyList};

/// Fast RGBA alpha check (true if all pixels have alpha == 0).
#[pyfunction]
fn is_rgba_completely_transparent(py: Python<'_>, rgba: &[u8]) -> bool {
    py.allow_threads(|| pixels::is_rgba_completely_transparent_rs(rgba))
}

/// Diff two flat RGBA8888 buffers into compact `(any_masked, any_painted, mask_bytes, paint_bytes)`.
#[pyfunction]
fn diff_rgba_buffers<'py>(
    py: Python<'py>,
    orig: &[u8],
    edit: &[u8],
    width: usize,
    height: usize,
) -> (bool, bool, Bound<'py, PyBytes>, Bound<'py, PyBytes>) {
    let (any_m, any_p, mask, paint) =
        py.allow_threads(|| pixels::diff_rgba_buffers_rs(orig, edit, width, height));
    (
        any_m,
        any_p,
        PyBytes::new(py, &mask),
        PyBytes::new(py, &paint),
    )
}

/// Scanline flood fill on a flat RGBA8888 buffer with tolerance and optional selection mask.
#[pyfunction]
#[pyo3(signature = (buf, width, height, sx, sy, fill_r, fill_g, fill_b, fill_a, tolerance=0, sel_mask=None))]
#[allow(clippy::too_many_arguments)]
fn pixel_flood_fill_rgba<'py>(
    py: Python<'py>,
    buf: &[u8],
    width: usize,
    height: usize,
    sx: usize,
    sy: usize,
    fill_r: u8,
    fill_g: u8,
    fill_b: u8,
    fill_a: u8,
    tolerance: u8,
    sel_mask: Option<&[u8]>,
) -> (usize, Bound<'py, PyBytes>) {
    let (changed, out) = py.allow_threads(|| {
        pixels::pixel_flood_fill_rgba_rs(
            buf,
            width,
            height,
            sx,
            sy,
            [fill_r, fill_g, fill_b, fill_a],
            tolerance,
            sel_mask,
        )
    });
    (changed, PyBytes::new(py, &out))
}

/// Scanline flood fill over a flat `i32` map tile signature grid.
#[pyfunction]
fn grid_flood_fill_i32(
    py: Python<'_>,
    grid: Vec<i32>,
    width: usize,
    height: usize,
    start_col: usize,
    start_row: usize,
) -> Vec<(usize, usize)> {
    py.allow_threads(|| map::grid_flood_fill_i32_rs(&grid, width, height, start_col, start_row))
}

/// Zero-copy scanline flood fill over a flat `u8` (`bytes`/`bytearray`) mask/grid.
/// Returns `(coords, min_col, min_row, max_col, max_row)`.
#[pyfunction]
fn grid_flood_fill_u8(
    py: Python<'_>,
    grid: &[u8],
    width: usize,
    height: usize,
    start_col: usize,
    start_row: usize,
) -> (Vec<(usize, usize)>, usize, usize, usize, usize) {
    py.allow_threads(|| map::grid_flood_fill_u8_rs(grid, width, height, start_col, start_row))
}

/// Parallel Paths tile feature extraction + optional edge compatibility matrix (Rayon).
#[pyfunction]
#[pyo3(signature = (rgba, img_w, img_h, start_col, start_row, cols, rows, tw, th, compat_dir=None))]
#[allow(clippy::too_many_arguments)]
fn analyze_tileset_features_rgba<'py>(
    py: Python<'py>,
    rgba: &[u8],
    img_w: usize,
    img_h: usize,
    start_col: usize,
    start_row: usize,
    cols: usize,
    rows: usize,
    tw: usize,
    th: usize,
    compat_dir: Option<u8>,
) -> PyResult<(Bound<'py, PyList>, Option<Vec<f64>>)> {
    let (feats, matrix) = py.allow_threads(|| {
        let f = paths::extract_tile_features_batch_rs(
            rgba, img_w, img_h, start_col, start_row, cols, rows, tw, th,
        );
        let m = compat_dir.map(|d| paths::compute_edge_compat_matrix_rs(&f, d));
        (f, m)
    });

    let py_list = PyList::empty(py);
    for f in feats {
        let d = PyDict::new(py);
        d.set_item("col", f.col)?;
        d.set_item("row", f.row)?;
        d.set_item("is_empty", f.is_empty)?;
        d.set_item("alpha_ratio", f.alpha_ratio)?;
        d.set_item("mean_rgb", f.mean_rgb)?;
        let edge_bins = PyDict::new(py);
        edge_bins.set_item("N", f.bins_n)?;
        edge_bins.set_item("E", f.bins_e)?;
        edge_bins.set_item("S", f.bins_s)?;
        edge_bins.set_item("W", f.bins_w)?;
        d.set_item("edge_bins", edge_bins)?;
        let edge_alpha = PyDict::new(py);
        edge_alpha.set_item("N", f.alpha_n)?;
        edge_alpha.set_item("E", f.alpha_e)?;
        edge_alpha.set_item("S", f.alpha_s)?;
        edge_alpha.set_item("W", f.alpha_w)?;
        d.set_item("edge_alpha", edge_alpha)?;
        let corner_alpha = PyDict::new(py);
        corner_alpha.set_item("NW", f.corner_nw)?;
        corner_alpha.set_item("NE", f.corner_ne)?;
        corner_alpha.set_item("SW", f.corner_sw)?;
        corner_alpha.set_item("SE", f.corner_se)?;
        d.set_item("corner_alpha", corner_alpha)?;
        py_list.append(d)?;
    }

    Ok((py_list, matrix))
}

/// Returns the number of Rayon worker threads available.
#[pyfunction]
fn rayon_num_threads() -> usize {
    rayon::current_num_threads()
}

#[pymodule]
fn tmm_native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("__version__", env!("CARGO_PKG_VERSION"))?;
    m.add_function(wrap_pyfunction!(is_rgba_completely_transparent, m)?)?;
    m.add_function(wrap_pyfunction!(diff_rgba_buffers, m)?)?;
    m.add_function(wrap_pyfunction!(pixel_flood_fill_rgba, m)?)?;
    m.add_function(wrap_pyfunction!(grid_flood_fill_i32, m)?)?;
    m.add_function(wrap_pyfunction!(grid_flood_fill_u8, m)?)?;
    m.add_function(wrap_pyfunction!(analyze_tileset_features_rgba, m)?)?;
    m.add_function(wrap_pyfunction!(rayon_num_threads, m)?)?;
    Ok(())
}
