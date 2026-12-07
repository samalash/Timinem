"""Pure 1-based queue indexing, mutation, pagination, and duration helpers."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any


def format_duration(ms: int | None, *, is_stream: bool = False) -> str:
    """Format a track duration in milliseconds as HH:MM:SS, MM:SS, or LIVE."""
    if is_stream:
        return "LIVE"
    if ms is None or ms <= 0:
        return "00:00"

    total_seconds = ms // 1000
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def normalize_index(position_1based: int, length: int) -> int:
    """Convert a 1-based user position into a validated 0-based list index."""
    if length <= 0:
        raise ValueError("The queue is currently empty.")
    if position_1based < 1 or position_1based > length:
        raise ValueError(f"Position must be between 1 and {length}.")
    return position_1based - 1


def move_item[T](items: list[T], src_1based: int, dst_1based: int) -> tuple[list[T], T]:
    """Move an item from src_1based to dst_1based, returning a new list and the moved item."""
    src_idx = normalize_index(src_1based, len(items))
    dst_idx = normalize_index(dst_1based, len(items))
    updated = list(items)
    moved = updated.pop(src_idx)
    updated.insert(dst_idx, moved)
    return updated, moved


def swap_items[T](items: list[T], first_1based: int, second_1based: int) -> tuple[list[T], T, T]:
    """Swap two items by 1-based positions, returning a new list and both items."""
    first_idx = normalize_index(first_1based, len(items))
    second_idx = normalize_index(second_1based, len(items))
    updated = list(items)
    first_item = updated[first_idx]
    second_item = updated[second_idx]
    updated[first_idx], updated[second_idx] = second_item, first_item
    return updated, first_item, second_item


def remove_item[T](items: list[T], position_1based: int) -> tuple[list[T], T]:
    """Remove an item at position_1based, returning a new list and the removed item."""
    idx = normalize_index(position_1based, len(items))
    updated = list(items)
    removed = updated.pop(idx)
    return updated, removed


def slice_page[T](items: list[T], page: int, per_page: int = 10) -> tuple[list[T], int, int]:
    """Return (page_items, clamped_page, total_pages) for 1-based pagination."""
    if per_page <= 0:
        raise ValueError("per_page must be >= 1")
    total_pages = max(1, math.ceil(len(items) / per_page))
    clamped = max(1, min(page, total_pages))
    start = (clamped - 1) * per_page
    return list(items[start : start + per_page]), clamped, total_pages


def _extra_value(track: object | None, key: str) -> Any:
    """Read a key from track.extras whether it is a Mapping or namespace."""
    extras = getattr(track, "extras", None)
    if extras is None:
        return None
    if isinstance(extras, Mapping):
        return extras.get(key)
    return getattr(extras, key, None)


def track_display_title(track: object | None, *, fallback: str = "Unknown track") -> str:
    """Return any custom title override stored in Wavelink extras, else track.title."""
    if track is None:
        return fallback
    override = _extra_value(track, "title_override")
    if override:
        return str(override)
    title = getattr(track, "title", None)
    return str(title) if title else fallback


def track_display_uri(track: object | None) -> str | None:
    """Return the track URI unless hidden (e.g. private presigned S3 URLs or local paths)."""
    if track is None or _extra_value(track, "hide_uri"):
        return None
    uri = getattr(track, "uri", None)
    return str(uri) if uri else None


def compute_seek_position(
    current_ms: int,
    delta_seconds: int,
    *,
    track_length_ms: int,
) -> int:
    """Compute a clamped target position in milliseconds for a relative seek."""
    target = max(0, current_ms + delta_seconds * 1000)
    if track_length_ms > 0:
        return min(target, track_length_ms)
    return target


def parse_timestamp_ms(raw: str) -> int:
    """Parse a timestamp string (`90`, `1:30`, or `1:02:05`) into milliseconds."""
    cleaned = raw.strip()
    if not cleaned:
        raise ValueError("Enter a timestamp like `90`, `1:30`, or `1:02:05`.")

    parts = cleaned.split(":")
    if len(parts) > 3:
        raise ValueError("Use `seconds`, `MM:SS`, or `HH:MM:SS` (for example `1:30`).")

    if any(not (part.isascii() and part.isdigit()) for part in parts):
        raise ValueError("Timestamp must contain non-negative whole numbers only.")

    values = [int(part) for part in parts]
    if len(values) == 1:
        total_seconds = values[0]
    elif len(values) == 2:
        minutes, seconds = values
        if seconds >= 60:
            raise ValueError("Seconds must be below 60 in `MM:SS` format.")
        total_seconds = minutes * 60 + seconds
    else:
        hours, minutes, seconds = values
        if minutes >= 60 or seconds >= 60:
            raise ValueError("Minutes and seconds must be below 60 in `HH:MM:SS` format.")
        total_seconds = hours * 3600 + minutes * 60 + seconds

    return total_seconds * 1000
