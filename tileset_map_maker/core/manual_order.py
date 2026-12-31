# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Shared helpers for manual (drag & drop) ordering in library panels."""

from typing import Iterable, List, Sequence, Tuple


def move_items_before_after(
    order: Sequence[str],
    moving: Iterable[str],
    target: str,
    after: bool,
) -> List[str]:
    """Move ``moving`` entries next to ``target`` preserving relative order.

    Unknown entries are ignored. New/unknown items keep their place in the
    supplied base order. Dropping an item onto itself is a no-op.
    """
    base = [str(item) for item in order]
    moving_set = {str(item) for item in moving if str(item)}
    if target not in base or target in moving_set or not moving_set:
        return base
    ordered_moving = [item for item in base if item in moving_set]
    if not ordered_moving:
        return base
    remaining = [item for item in base if item not in moving_set]
    if target not in remaining:
        return base
    insert_at = remaining.index(target) + (1 if after else 0)
    return remaining[:insert_at] + ordered_moving + remaining[insert_at:]


def manual_order_key(sort_order: int, name: str) -> Tuple[int, int, str]:
    """Custom ordering key: explicit positive positions first, then new/legacy items."""
    try:
        value = int(sort_order or 0)
    except (TypeError, ValueError):
        value = 0
    if value > 0:
        return (0, value, str(name or "").casefold())
    return (1, 0, str(name or "").casefold())


def previous_order_for_move(
    order: Sequence[str],
    moving: Iterable[str],
) -> Tuple[List[str], List[str]]:
    """Split a base order into (remaining, moving) for drag preview helpers."""
    moving_set = {str(item) for item in moving if str(item)}
    remaining = [item for item in order if item not in moving_set]
    ordered_moving = [item for item in order if item in moving_set]
    return remaining, ordered_moving
