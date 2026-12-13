// SPDX-License-Identifier: GPL-2.0-or-later
// Copyright (C) 2026 Atom-66
//! High-performance RGBA pixel operations for the integrated Pixel Editor and exporters.

/// Fast alpha-channel scan: returns true if every pixel has alpha == 0.
#[inline]
pub fn is_rgba_completely_transparent_rs(rgba: &[u8]) -> bool {
    rgba.chunks_exact(4).all(|px| px[3] == 0)
}

/// Computes compact non-destructive mask & paint RGBA buffers from `orig` vs `edit`.
/// Returns `(any_masked, any_painted, mask_rgba, paint_rgba)`.
pub fn diff_rgba_buffers_rs(
    orig: &[u8],
    edit: &[u8],
    width: usize,
    height: usize,
) -> (bool, bool, Vec<u8>, Vec<u8>) {
    let total_bytes = width * height * 4;
    if orig.len() < total_bytes || edit.len() < total_bytes || total_bytes == 0 {
        return (false, false, Vec::new(), Vec::new());
    }

    let mut mask_buf = vec![255u8; total_bytes];
    let mut paint_buf = vec![0u8; total_bytes];
    let mut any_masked = false;
    let mut any_painted = false;

    for i in (0..total_bytes).step_by(4) {
        let or_ = orig[i];
        let og = orig[i + 1];
        let ob = orig[i + 2];
        let oa = orig[i + 3];

        let er = edit[i];
        let eg = edit[i + 1];
        let eb = edit[i + 2];
        let ea = edit[i + 3];

        if (oa == 0 && ea == 0) || (or_ == er && og == eg && ob == eb && oa == ea) {
            continue;
        }
        mask_buf[i + 3] = 0;
        any_masked = true;
        if ea > 0 {
            paint_buf[i] = er;
            paint_buf[i + 1] = eg;
            paint_buf[i + 2] = eb;
            paint_buf[i + 3] = ea;
            any_painted = true;
        }
    }

    if !any_masked && !any_painted {
        return (false, false, Vec::new(), Vec::new());
    }
    (any_masked, any_painted, mask_buf, paint_buf)
}

/// Iterative scanline flood fill on a flat RGBA8888 buffer with tolerance and optional selection mask.
/// Returns `(changed_pixels, new_rgba_buffer)`.
#[allow(clippy::too_many_arguments)]
pub fn pixel_flood_fill_rgba_rs(
    buf: &[u8],
    width: usize,
    height: usize,
    sx: usize,
    sy: usize,
    fill_rgba: [u8; 4],
    tolerance: u8,
    sel_mask: Option<&[u8]>,
) -> (usize, Vec<u8>) {
    let total_px = width * height;
    let total_bytes = total_px * 4;
    if width == 0 || height == 0 || sx >= width || sy >= height || buf.len() < total_bytes {
        return (0, buf.to_vec());
    }
    if let Some(mask) = sel_mask {
        if mask.len() >= total_px && mask[sy * width + sx] == 0 {
            return (0, buf.to_vec());
        }
    }

    let start_idx = (sy * width + sx) * 4;
    let target = [
        buf[start_idx],
        buf[start_idx + 1],
        buf[start_idx + 2],
        buf[start_idx + 3],
    ];
    if tolerance == 0 && target == fill_rgba {
        return (0, buf.to_vec());
    }

    let mut out = buf[..total_bytes].to_vec();
    let mut visited = vec![0u8; total_px];
    let tol = tolerance as i32;
    let tr = target[0] as i32;
    let tg = target[1] as i32;
    let tb = target[2] as i32;
    let ta = target[3] as i32;

    let matches = |data: &[u8], p_idx: usize| -> bool {
        if let Some(mask) = sel_mask {
            if mask.len() >= total_px && mask[p_idx] == 0 {
                return false;
            }
        }
        let bi = p_idx * 4;
        if tol == 0 {
            data[bi] == target[0]
                && data[bi + 1] == target[1]
                && data[bi + 2] == target[2]
                && data[bi + 3] == target[3]
        } else {
            (data[bi] as i32 - tr).abs() <= tol
                && (data[bi + 1] as i32 - tg).abs() <= tol
                && (data[bi + 2] as i32 - tb).abs() <= tol
                && (data[bi + 3] as i32 - ta).abs() <= tol
        }
    };

    let mut stack: Vec<(usize, usize)> = Vec::with_capacity(256);
    stack.push((sx, sy));
    let mut changed = 0usize;

    while let Some((x, y)) = stack.pop() {
        let row_off = y * width;
        if visited[row_off + x] != 0 || !matches(&out, row_off + x) {
            continue;
        }
        let mut lx = x;
        while lx > 0 && visited[row_off + lx - 1] == 0 && matches(&out, row_off + lx - 1) {
            lx -= 1;
        }
        let mut rx = x;
        while rx + 1 < width && visited[row_off + rx + 1] == 0 && matches(&out, row_off + rx + 1) {
            rx += 1;
        }

        let mut span_above = false;
        let mut span_below = false;
        for cx in lx..=rx {
            let p_idx = row_off + cx;
            visited[p_idx] = 1;
            let bi = p_idx * 4;
            out[bi] = fill_rgba[0];
            out[bi + 1] = fill_rgba[1];
            out[bi + 2] = fill_rgba[2];
            out[bi + 3] = fill_rgba[3];
            changed += 1;

            if y > 0 {
                let up_idx = (y - 1) * width + cx;
                let up_ok = visited[up_idx] == 0 && matches(&out, up_idx);
                if up_ok && !span_above {
                    stack.push((cx, y - 1));
                    span_above = true;
                } else if !up_ok {
                    span_above = false;
                }
            }
            if y + 1 < height {
                let dn_idx = (y + 1) * width + cx;
                let dn_ok = visited[dn_idx] == 0 && matches(&out, dn_idx);
                if dn_ok && !span_below {
                    stack.push((cx, y + 1));
                    span_below = true;
                } else if !dn_ok {
                    span_below = false;
                }
            }
        }
    }

    (changed, out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_pixel_diff_and_flood_fill() {
        let orig = vec![10, 20, 30, 255, 10, 20, 30, 255, 10, 20, 30, 255, 10, 20, 30, 255];
        let mut edit = orig.clone();
        edit[3] = 0; // erased pixel 0
        edit[4] = 200; // repainted pixel 1
        let (any_m, any_p, mask, paint) = diff_rgba_buffers_rs(&orig, &edit, 2, 2);
        assert!(any_m && any_p);
        assert_eq!(mask[3], 0);
        assert_eq!(mask[7], 0);
        assert_eq!(mask[11], 255);
        assert_eq!(paint[4], 200);
        assert_eq!(paint[3], 0);

        let (changed, filled) =
            pixel_flood_fill_rgba_rs(&orig, 2, 2, 0, 0, [255, 0, 0, 255], 0, None);
        assert_eq!(changed, 4);
        assert_eq!(&filled[0..4], &[255, 0, 0, 255]);
        assert!(!is_rgba_completely_transparent_rs(&filled));
        assert!(is_rgba_completely_transparent_rs(&[0u8; 16]));
    }
}
