"""Optional registry for private custom audio tracks (local or private S3)."""

from __future__ import annotations

import json
import posixpath
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import boto3


@dataclass(frozen=True, slots=True)
class CustomTrack:
    """Metadata describing a private custom track trigger."""

    key: str
    title: str
    local_file: str | None = None
    s3_key: str | None = None


class CustomTrackRegistry:
    """Resolves optional custom track triggers without hardcoding private assets in git."""

    def __init__(
        self,
        tracks: dict[str, CustomTrack] | None = None,
        *,
        s3_bucket: str | None = None,
        lavalink_root: str = "/opt/Lavalink/custom_tracks",
        presign_url: Callable[[str, str], str] | None = None,
    ) -> None:
        self._tracks = {k.strip().lower(): v for k, v in (tracks or {}).items()}
        self._s3_bucket = s3_bucket
        self._lavalink_root = lavalink_root.rstrip("/")
        self._presign_url = presign_url

    @classmethod
    def from_config(
        cls,
        manifest: str | None,
        *,
        s3_bucket: str | None = None,
        lavalink_root: str = "/opt/Lavalink/custom_tracks",
        presign_url: Callable[[str, str], str] | None = None,
    ) -> CustomTrackRegistry:
        """Load a registry from a JSON string or JSON file path."""
        if not manifest:
            return cls(
                {},
                s3_bucket=s3_bucket,
                lavalink_root=lavalink_root,
                presign_url=presign_url,
            )

        stripped = manifest.strip()
        if stripped.startswith("{"):
            raw_data: Any = json.loads(stripped)
        else:
            path = Path(stripped)
            if not path.is_file():
                raise FileNotFoundError(f"Custom tracks manifest not found: {path}")
            raw_data = json.loads(path.read_text(encoding="utf-8"))

        if not isinstance(raw_data, dict):
            raise ValueError("Custom tracks manifest must be a JSON object keyed by trigger.")

        parsed: dict[str, CustomTrack] = {}
        for trigger, entry in raw_data.items():
            if not isinstance(entry, dict):
                raise ValueError(f"Custom track entry for {trigger!r} must be an object.")
            normalized = str(trigger).strip().lower()
            parsed[normalized] = CustomTrack(
                key=normalized,
                title=str(entry.get("title") or trigger),
                local_file=str(entry["local_file"]) if entry.get("local_file") else None,
                s3_key=str(entry["s3_key"]) if entry.get("s3_key") else None,
            )

        return cls(
            parsed,
            s3_bucket=s3_bucket,
            lavalink_root=lavalink_root,
            presign_url=presign_url,
        )

    def lookup(self, query: str) -> CustomTrack | None:
        """Find a custom track matching query case-insensitively."""
        return self._tracks.get(query.strip().lower())

    def resolve_identifier(self, track: CustomTrack) -> str:
        """Resolve a custom track into a Lavalink-playable URI or local file path."""
        if self._s3_bucket and track.s3_key:
            presigner = self._presign_url or _default_s3_presigner
            return presigner(self._s3_bucket, track.s3_key)

        if track.local_file:
            # Join with POSIX semantics because Lavalink runs inside a Linux container.
            clean_file = track.local_file.lstrip("/")
            return posixpath.join(self._lavalink_root, clean_file)

        raise ValueError(
            f"Custom track {track.key!r} has neither an S3 key (with bucket) nor a local_file."
        )


def _default_s3_presigner(bucket: str, key: str, expires_in: int = 300) -> str:
    """Generate a short-lived S3 presigned GET URL for private audio playback."""
    client = boto3.client("s3")
    return client.generate_presigned_url(
        "get_object",
        Params={"Bucket": bucket, "Key": key},
        ExpiresIn=expires_in,
    )
