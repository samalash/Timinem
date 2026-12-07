"""Unit tests for 1-based queue operations, pagination, and duration formatting."""

from types import SimpleNamespace

import pytest

from timinem.queue_ops import (
    compute_seek_position,
    format_duration,
    move_item,
    normalize_index,
    parse_timestamp_ms,
    remove_item,
    slice_page,
    swap_items,
    track_display_title,
    track_display_uri,
)


def test_format_duration_variants() -> None:
    assert format_duration(None) == "00:00"
    assert format_duration(0) == "00:00"
    assert format_duration(70_000) == "01:10"
    assert format_duration(3_661_000) == "1:01:01"
    assert format_duration(123_000, is_stream=True) == "LIVE"


def test_normalize_index_validation() -> None:
    assert normalize_index(1, 3) == 0
    assert normalize_index(3, 3) == 2

    with pytest.raises(ValueError, match="empty"):
        normalize_index(1, 0)

    with pytest.raises(ValueError, match="between 1 and 3"):
        normalize_index(4, 3)


def test_move_swap_and_remove_items() -> None:
    tracks = ["a", "b", "c", "d"]

    moved_list, moved = move_item(tracks, 4, 2)
    assert moved == "d"
    assert moved_list == ["a", "d", "b", "c"]
    assert tracks == ["a", "b", "c", "d"]

    swapped_list, first, second = swap_items(tracks, 1, 3)
    assert (first, second) == ("a", "c")
    assert swapped_list == ["c", "b", "a", "d"]

    removed_list, removed = remove_item(tracks, 2)
    assert removed == "b"
    assert removed_list == ["a", "c", "d"]


def test_slice_page_clamps_bounds() -> None:
    items = [f"song-{i}" for i in range(1, 24)]

    page1, cur1, total1 = slice_page(items, 1, per_page=10)
    assert (cur1, total1) == (1, 3)
    assert len(page1) == 10
    assert page1[0] == "song-1"

    page_high, cur_high, total_high = slice_page(items, 99, per_page=10)
    assert (cur_high, total_high) == (3, 3)
    assert page_high == ["song-21", "song-22", "song-23"]

    empty_items, cur_empty, total_empty = slice_page([], 5, per_page=10)
    assert (empty_items, cur_empty, total_empty) == ([], 1, 1)


def test_track_display_title_and_uri() -> None:
    assert track_display_title(None) == "Unknown track"
    assert track_display_title(None, fallback="Current track") == "Current track"
    assert track_display_title(SimpleNamespace(title="Regular Song")) == "Regular Song"
    assert (
        track_display_title(
            SimpleNamespace(
                title="Unknown title",
                extras=SimpleNamespace(title_override="Custom Intro"),
            )
        )
        == "Custom Intro"
    )
    assert track_display_title(
        SimpleNamespace(title="Unknown title", extras={"title_override": "Dict Override"})
    ) == "Dict Override"

    assert track_display_uri(None) is None
    assert (
        track_display_uri(SimpleNamespace(uri="https://www.youtube.com/watch?v=abc"))
        == "https://www.youtube.com/watch?v=abc"
    )
    assert (
        track_display_uri(
            SimpleNamespace(
                uri="https://private-bucket.s3.invalid/secret.mp3",
                extras=SimpleNamespace(hide_uri=True),
            )
        )
        is None
    )
    assert (
        track_display_uri(
            SimpleNamespace(
                uri="/opt/Lavalink/custom_tracks/intro.mp3",
                extras={"hide_uri": True},
            )
        )
        is None
    )


def test_compute_seek_position_clamps_bounds() -> None:
    assert compute_seek_position(30_000, 10, track_length_ms=120_000) == 40_000
    assert compute_seek_position(115_000, 10, track_length_ms=120_000) == 120_000
    assert compute_seek_position(25_000, -10, track_length_ms=120_000) == 15_000
    assert compute_seek_position(5_000, -10, track_length_ms=120_000) == 0
    assert compute_seek_position(10_000, 15, track_length_ms=0) == 25_000
    assert compute_seek_position(5_000, -20, track_length_ms=0) == 0


def test_parse_timestamp_ms_valid_and_invalid() -> None:
    assert parse_timestamp_ms("0") == 0
    assert parse_timestamp_ms(" 90 ") == 90_000
    assert parse_timestamp_ms("1:30") == 90_000
    assert parse_timestamp_ms("02:05") == 125_000
    assert parse_timestamp_ms("1:02:05") == 3_725_000

    for bad in ("", "   ", "-5", "1:60", "1:60:00", "1:00:60", "1:2:3:4", "abc", "1:2.5"):
        with pytest.raises(ValueError):
            parse_timestamp_ms(bad)
