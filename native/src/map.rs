// SPDX-License-Identifier: GPL-2.0-or-later
// Copyright (C) 2026 Atom-66
//! High-performance map grid operations (scanline Flood Fill).

/// Iterative scanline flood fill on a flat `width * height` grid of integer tile signatures.
/// Returns all contiguous `(col, row)` coordinates matching `grid[start_row * width + start_col]`.
pub fn grid_flood_fill_i32_rs(
    grid: &[i32],
    width: usize,
    height: usize,
    start_col: usize,
    start_row: usize,
) -> Vec<(usize, usize)> {
    let total = width * height;
    if width == 0 || height == 0 || start_col >= width || start_row >= height || grid.len() < total {
        return Vec::new();
    }

    let target = grid[start_row * width + start_col];
    let mut visited = vec![0u8; total];
    let mut result: Vec<(usize, usize)> = Vec::with_capacity(256);
    let mut stack: Vec<(usize, usize)> = Vec::with_capacity(256);
    stack.push((start_col, start_row));

    while let Some((x, y)) = stack.pop() {
        let row_off = y * width;
        if visited[row_off + x] != 0 || grid[row_off + x] != target {
            continue;
        }
        let mut lx = x;
        while lx > 0 && visited[row_off + lx - 1] == 0 && grid[row_off + lx - 1] == target {
            lx -= 1;
        }
        let mut rx = x;
        while rx + 1 < width && visited[row_off + rx + 1] == 0 && grid[row_off + rx + 1] == target {
            rx += 1;
        }

        let mut span_above = false;
        let mut span_below = false;
        for cx in lx..=rx {
            let idx = row_off + cx;
            visited[idx] = 1;
            result.push((cx, y));

            if y > 0 {
                let up_idx = (y - 1) * width + cx;
                let up_ok = visited[up_idx] == 0 && grid[up_idx] == target;
                if up_ok && !span_above {
                    stack.push((cx, y - 1));
                    span_above = true;
                } else if !up_ok {
                    span_above = false;
                }
            }
            if y + 1 < height {
                let dn_idx = (y + 1) * width + cx;
                let dn_ok = visited[dn_idx] == 0 && grid[dn_idx] == target;
                if dn_ok && !span_below {
                    stack.push((cx, y + 1));
                    span_below = true;
                } else if !dn_ok {
                    span_below = false;
                }
            }
        }
    }

    result
}

/// Zero-copy iterative scanline flood fill on a flat `width * height` byte (`u8`) mask/grid.
/// Returns `(coords, min_col, min_row, max_col, max_row)` in a single pass.
pub fn grid_flood_fill_u8_rs(
    grid: &[u8],
    width: usize,
    height: usize,
    start_col: usize,
    start_row: usize,
) -> (Vec<(usize, usize)>, usize, usize, usize, usize) {
    let total = width * height;
    if width == 0 || height == 0 || start_col >= width || start_row >= height || grid.len() < total {
        return (Vec::new(), 0, 0, 0, 0);
    }

    let target = grid[start_row * width + start_col];
    let mut visited = vec![0u8; total];
    let mut result: Vec<(usize, usize)> = Vec::with_capacity(256);
    let mut stack: Vec<(usize, usize)> = Vec::with_capacity(256);
    stack.push((start_col, start_row));

    let mut min_c = start_col;
    let mut max_c = start_col;
    let mut min_r = start_row;
    let mut max_r = start_row;

    while let Some((x, y)) = stack.pop() {
        let row_off = y * width;
        if visited[row_off + x] != 0 || grid[row_off + x] != target {
            continue;
        }
        let mut lx = x;
        while lx > 0 && visited[row_off + lx - 1] == 0 && grid[row_off + lx - 1] == target {
            lx -= 1;
        }
        let mut rx = x;
        while rx + 1 < width && visited[row_off + rx + 1] == 0 && grid[row_off + rx + 1] == target {
            rx += 1;
        }

        if lx < min_c {
            min_c = lx;
        }
        if rx > max_c {
            max_c = rx;
        }
        if y < min_r {
            min_r = y;
        }
        if y > max_r {
            max_r = y;
        }

        let mut span_above = false;
        let mut span_below = false;
        for cx in lx..=rx {
            let idx = row_off + cx;
            visited[idx] = 1;
            result.push((cx, y));

            if y > 0 {
                let up_idx = (y - 1) * width + cx;
                let up_ok = visited[up_idx] == 0 && grid[up_idx] == target;
                if up_ok && !span_above {
                    stack.push((cx, y - 1));
                    span_above = true;
                } else if !up_ok {
                    span_above = false;
                }
            }
            if y + 1 < height {
                let dn_idx = (y + 1) * width + cx;
                let dn_ok = visited[dn_idx] == 0 && grid[dn_idx] == target;
                if dn_ok && !span_below {
                    stack.push((cx, y + 1));
                    span_below = true;
                } else if !dn_ok {
                    span_below = false;
                }
            }
        }
    }

    (result, min_c, min_r, max_c, max_r)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_grid_flood_fill_i32() {
        // 4x4 grid with a barrier of 1s separating two 0 regions
        let grid = vec![
            0, 0, 1, 0,
            0, 0, 1, 0,
            1, 1, 1, 0,
            0, 0, 0, 0,
        ];
        let cells = grid_flood_fill_i32_rs(&grid, 4, 4, 0, 0);
        assert_eq!(cells.len(), 4);
    }

    #[test]
    fn test_grid_flood_fill_u8_bounds() {
        let grid: Vec<u8> = vec![
            0, 0, 1, 0,
            0, 0, 1, 0,
            1, 1, 1, 0,
            0, 0, 0, 0,
        ];
        let (cells, min_c, min_r, max_c, max_r) = grid_flood_fill_u8_rs(&grid, 4, 4, 0, 0);
        assert_eq!(cells.len(), 4);
        assert_eq!((min_c, min_r, max_c, max_r), (0, 0, 1, 1));
    }
}
