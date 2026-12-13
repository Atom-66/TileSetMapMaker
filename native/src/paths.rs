// SPDX-License-Identifier: GPL-2.0-or-later
// Copyright (C) 2026 Atom-66
//! Parallel Paths tile feature extraction and edge-compatibility scoring via Rayon.

use rayon::prelude::*;

/// Compact multi-band visual feature matching Python's `TileEdgeFeature`.
#[derive(Clone, Debug)]
pub struct NativeTileFeature {
    pub col: usize,
    pub row: usize,
    pub is_empty: bool,
    pub alpha_ratio: f64,
    pub mean_rgb: (f64, f64, f64),
    pub bins_n: Vec<(f64, f64, f64, f64)>,
    pub bins_e: Vec<(f64, f64, f64, f64)>,
    pub bins_s: Vec<(f64, f64, f64, f64)>,
    pub bins_w: Vec<(f64, f64, f64, f64)>,
    pub alpha_n: f64,
    pub alpha_e: f64,
    pub alpha_s: f64,
    pub alpha_w: f64,
    pub corner_nw: f64,
    pub corner_ne: f64,
    pub corner_sw: f64,
    pub corner_se: f64,
}

#[inline]
fn sample_rgba(rgba: &[u8], img_w: usize, x: usize, y: usize) -> (u8, u8, u8, u8) {
    let idx = (y * img_w + x) * 4;
    (rgba[idx], rgba[idx + 1], rgba[idx + 2], rgba[idx + 3])
}

fn extract_one_tile(
    rgba: &[u8],
    img_w: usize,
    col: usize,
    row: usize,
    tw: usize,
    th: usize,
) -> NativeTileFeature {
    let x0 = col * tw;
    let y0 = row * th;
    let step_x = (tw / 12).max(1);
    let step_y = (th / 12).max(1);

    let mut r_sum = 0.0f64;
    let mut g_sum = 0.0f64;
    let mut b_sum = 0.0f64;
    let mut opaque = 0usize;
    let mut total = 0usize;

    let mut y = y0;
    while y < y0 + th {
        let mut x = x0;
        while x < x0 + tw {
            let (r, g, b, a) = sample_rgba(rgba, img_w, x, y);
            total += 1;
            if a > 25 {
                opaque += 1;
                r_sum += r as f64;
                g_sum += g as f64;
                b_sum += b as f64;
            }
            x += step_x;
        }
        y += step_y;
    }

    let alpha_ratio = opaque as f64 / (total.max(1) as f64);
    let is_empty = alpha_ratio < 0.02;
    let mean_rgb = if opaque > 0 {
        let inv = 1.0 / (opaque as f64);
        (r_sum * inv, g_sum * inv, b_sum * inv)
    } else {
        (0.0, 0.0, 0.0)
    };

    let band = (tw.min(th) / 6).clamp(2, 4);
    let bins_h = (tw / 3).clamp(4, 8);
    let bins_v = (th / 3).clamp(4, 8);

    let edge_strip = |dir: u8| -> (Vec<(f64, f64, f64, f64)>, f64) {
        let nb = if dir == 0 || dir == 2 { bins_h } else { bins_v };
        if is_empty {
            return (vec![(0.0, 0.0, 0.0, 0.0); nb], 0.0);
        }
        let mut out_bins = Vec::with_capacity(nb);
        let mut a_total = 0.0f64;
        for bi in 0..nb {
            let mut br = 0.0f64;
            let mut bg = 0.0f64;
            let mut bb = 0.0f64;
            let mut ba = 0.0f64;
            let mut cnt = 0usize;
            if dir == 0 || dir == 2 {
                // N or S
                let bx0 = x0 + (bi * tw) / nb;
                let bx1 = (x0 + ((bi + 1) * tw) / nb).max(bx0 + 1);
                let by0 = if dir == 0 { y0 } else { (y0 + th).saturating_sub(band).max(y0) };
                let by1 = if dir == 0 { (y0 + band).min(y0 + th) } else { y0 + th };
                let sx = ((bx1 - bx0) / 3).max(1);
                for py in by0..by1 {
                    let mut px = bx0;
                    while px < bx1 {
                        let (r, g, b, a) = sample_rgba(rgba, img_w, px, py);
                        br += r as f64;
                        bg += g as f64;
                        bb += b as f64;
                        ba += a as f64;
                        cnt += 1;
                        px += sx;
                    }
                }
            } else {
                // E or W
                let by0 = y0 + (bi * th) / nb;
                let by1 = (y0 + ((bi + 1) * th) / nb).max(by0 + 1);
                let bx0 = if dir == 3 { x0 } else { (x0 + tw).saturating_sub(band).max(x0) };
                let bx1 = if dir == 3 { (x0 + band).min(x0 + tw) } else { x0 + tw };
                let sy = ((by1 - by0) / 3).max(1);
                let mut py = by0;
                while py < by1 {
                    for px in bx0..bx1 {
                        let (r, g, b, a) = sample_rgba(rgba, img_w, px, py);
                        br += r as f64;
                        bg += g as f64;
                        bb += b as f64;
                        ba += a as f64;
                        cnt += 1;
                    }
                    py += sy;
                }
            }
            let inv = 1.0 / (cnt.max(1) as f64);
            let bin_a = ba * inv;
            a_total += bin_a / 255.0;
            out_bins.push((br * inv, bg * inv, bb * inv, bin_a));
        }
        (out_bins, a_total / (nb.max(1) as f64))
    };

    let (bins_n, alpha_n) = edge_strip(0);
    let (bins_e, alpha_e) = edge_strip(1);
    let (bins_s, alpha_s) = edge_strip(2);
    let (bins_w, alpha_w) = edge_strip(3);

    let cw = (tw / 4).max(2);
    let ch = (th / 4).max(2);
    let patch_alpha = |px0: usize, py0: usize| -> f64 {
        if is_empty {
            return 0.0;
        }
        let mut s = 0.0f64;
        let mut n = 0usize;
        let sx = (cw / 3).max(1);
        let sy = (ch / 3).max(1);
        let mut py = py0;
        while py < (py0 + ch).min(y0 + th) {
            let mut px = px0;
            while px < (px0 + cw).min(x0 + tw) {
                let (_, _, _, a) = sample_rgba(rgba, img_w, px, py);
                s += (a as f64) / 255.0;
                n += 1;
                px += sx;
            }
            py += sy;
        }
        s / (n.max(1) as f64)
    };

    NativeTileFeature {
        col,
        row,
        is_empty,
        alpha_ratio,
        mean_rgb,
        bins_n,
        bins_e,
        bins_s,
        bins_w,
        alpha_n,
        alpha_e,
        alpha_s,
        alpha_w,
        corner_nw: patch_alpha(x0, y0),
        corner_ne: patch_alpha((x0 + tw).saturating_sub(cw).max(x0), y0),
        corner_sw: patch_alpha(x0, (y0 + th).saturating_sub(ch).max(y0)),
        corner_se: patch_alpha(
            (x0 + tw).saturating_sub(cw).max(x0),
            (y0 + th).saturating_sub(ch).max(y0),
        ),
    }
}

/// Parallel extraction of tile features across a `(cols x rows)` region using Rayon.
#[allow(clippy::too_many_arguments)]
pub fn extract_tile_features_batch_rs(
    rgba: &[u8],
    img_w: usize,
    img_h: usize,
    start_col: usize,
    start_row: usize,
    cols: usize,
    rows: usize,
    tw: usize,
    th: usize,
) -> Vec<NativeTileFeature> {
    if tw == 0 || th == 0 || rgba.len() < img_w * img_h * 4 {
        return Vec::new();
    }
    let mut coords = Vec::with_capacity(cols * rows);
    for r in start_row..(start_row + rows) {
        for c in start_col..(start_col + cols) {
            if (c + 1) * tw <= img_w && (r + 1) * th <= img_h {
                coords.push((c, r));
            }
        }
    }
    coords
        .into_par_iter()
        .map(|(c, r)| extract_one_tile(rgba, img_w, c, r, tw, th))
        .collect()
}

/// Computes pairwise edge compatibility score (0.0..1.0) matching Python `compute_edge_compatibility`.
#[inline]
pub fn edge_compat_score(
    bins_a: &[(f64, f64, f64, f64)],
    bins_b: &[(f64, f64, f64, f64)],
) -> f64 {
    if bins_a.is_empty() || bins_a.len() != bins_b.len() {
        return 0.0;
    }
    let mut alpha_diff_sum = 0.0f64;
    let mut color_diff_sum = 0.0f64;
    let mut opaque_bins = 0usize;
    for (&(r1, g1, b1, a1), &(r2, g2, b2, a2)) in bins_a.iter().zip(bins_b.iter()) {
        alpha_diff_sum += (a1 - a2).abs() / 255.0;
        if a1 > 40.0 && a2 > 40.0 {
            opaque_bins += 1;
            let dr = (r1 - r2) / 255.0;
            let dg = (g1 - g2) / 255.0;
            let db = (b1 - b2) / 255.0;
            let dist = (0.30 * dr * dr + 0.59 * dg * dg + 0.11 * db * db).sqrt();
            color_diff_sum += dist;
        }
    }
    let n = bins_a.len() as f64;
    let alpha_score = (1.0 - (alpha_diff_sum / n) * 1.35).max(0.0);
    if opaque_bins == 0 {
        return 0.25 * alpha_score;
    }
    let mean_color_dist = color_diff_sum / (opaque_bins as f64);
    let color_score = (1.0 - (mean_color_dist - 0.04).max(0.0) * 2.4).max(0.0);
    let coverage_bonus = ((opaque_bins as f64) / (n * 0.6).max(1.0)).min(1.0);
    let raw = ((0.45 * alpha_score + 0.55 * color_score) * (0.65 + 0.35 * coverage_bonus))
        .clamp(0.0, 1.0);
    (raw * 1000.0).round() / 1000.0
}

/// Parallel N x N edge compatibility matrix for a given direction (0=N, 1=E, 2=S, 3=W).
pub fn compute_edge_compat_matrix_rs(features: &[NativeTileFeature], dir: u8) -> Vec<f64> {
    let n = features.len();
    if n == 0 {
        return Vec::new();
    }
    (0..n)
        .into_par_iter()
        .flat_map_iter(|i| {
            let fa = &features[i];
            let bins_a = match dir {
                0 => &fa.bins_n,
                1 => &fa.bins_e,
                2 => &fa.bins_s,
                _ => &fa.bins_w,
            };
            (0..n).map(move |j| {
                let fb = &features[j];
                if fa.is_empty || fb.is_empty {
                    return 0.0;
                }
                let bins_b = match dir {
                    0 => &fb.bins_s, // opp(N) = S
                    1 => &fb.bins_w, // opp(E) = W
                    2 => &fb.bins_n, // opp(S) = N
                    _ => &fb.bins_e, // opp(W) = E
                };
                edge_compat_score(bins_a, bins_b)
            })
        })
        .collect()
}
