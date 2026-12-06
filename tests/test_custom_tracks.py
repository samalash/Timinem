"""Unit tests for private custom track manifest loading and URI resolution."""

import json
from pathlib import Path

import pytest

from timinem.custom_tracks import CustomTrackRegistry


def test_empty_manifest_returns_no_tracks() -> None:
    registry = CustomTrackRegistry.from_config(None)
    assert registry.lookup("anything") is None


def test_inline_json_and_local_path_resolution() -> None:
    manifest = json.dumps(
        {
            "Intro Theme": {
                "title": "Custom Intro Theme",
                "local_file": "intro.mp3",
            }
        }
    )
    registry = CustomTrackRegistry.from_config(
        manifest,
        lavalink_root="/opt/Lavalink/custom_tracks",
    )

    track = registry.lookup("  intro theme ")
    assert track is not None
    assert track.title == "Custom Intro Theme"
    assert registry.resolve_identifier(track) == "/opt/Lavalink/custom_tracks/intro.mp3"


def test_file_manifest_and_s3_presigner(tmp_path: Path) -> None:
    manifest_file = tmp_path / "custom_tracks.json"
    manifest_file.write_text(
        json.dumps(
            {
                "fanfare": {
                    "title": "Victory Fanfare",
                    "local_file": "fanfare.mp3",
                    "s3_key": "audio/fanfare.mp3",
                }
            }
        ),
        encoding="utf-8",
    )

    calls: list[tuple[str, str]] = []

    def fake_presign(bucket: str, key: str) -> str:
        calls.append((bucket, key))
        return f"https://example.invalid/{bucket}/{key}?sig=abc"

    registry = CustomTrackRegistry.from_config(
        str(manifest_file),
        s3_bucket="private-audio-bucket",
        presign_url=fake_presign,
    )

    track = registry.lookup("FANFARE")
    assert track is not None
    url = registry.resolve_identifier(track)
    assert url == "https://example.invalid/private-audio-bucket/audio/fanfare.mp3?sig=abc"
    assert calls == [("private-audio-bucket", "audio/fanfare.mp3")]


def test_missing_manifest_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        CustomTrackRegistry.from_config(str(tmp_path / "does_not_exist.json"))
