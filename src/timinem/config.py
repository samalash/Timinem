"""Runtime configuration loaded from environment variables."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass


def _parse_int(raw: str | None, default: int, name: str, *, minimum: int = 0) -> int:
    """Parse an integer environment variable and enforce a lower bound."""
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}")
    return value


def _parse_optional_int(raw: str | None, name: str) -> int | None:
    """Parse an optional positive integer environment variable."""
    if raw is None or not raw.strip():
        return None
    value = _parse_int(raw, 0, name, minimum=1)
    return value


@dataclass(frozen=True, slots=True)
class Settings:
    """Immutable runtime settings for the Timinem bot."""

    discord_token: str
    lavalink_uri: str = "http://127.0.0.1:2333"
    lavalink_password: str = "youshallnotpass"
    voice_inactivity_minutes: int = 10
    auto_shutdown_minutes: int = 0
    sync_guild_id: int | None = None
    custom_tracks_manifest: str | None = None
    custom_tracks_s3_bucket: str | None = None
    custom_tracks_lavalink_root: str = "/opt/Lavalink/custom_tracks"
    pot_provider_url: str | None = None
    pot_refresh_minutes: int = 30

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        """Build a Settings instance from an environment mapping."""
        source = os.environ if env is None else env
        token = (source.get("DISCORD_TOKEN") or source.get("TOKEN") or "").strip()
        if not token:
            raise ValueError("DISCORD_TOKEN is required to start Timinem.")

        uri = (source.get("LAVALINK_URI") or "http://127.0.0.1:2333").strip()
        password = (source.get("LAVALINK_PASSWORD") or "youshallnotpass").strip()
        manifest = (source.get("CUSTOM_TRACKS_MANIFEST") or "").strip() or None
        s3_bucket = (source.get("CUSTOM_TRACKS_S3_BUCKET") or "").strip() or None
        lavalink_root = (
            source.get("CUSTOM_TRACKS_LAVALINK_ROOT") or "/opt/Lavalink/custom_tracks"
        ).strip()
        pot_provider_url = (source.get("POT_PROVIDER_URL") or "").strip() or None

        return cls(
            discord_token=token,
            lavalink_uri=uri,
            lavalink_password=password,
            voice_inactivity_minutes=_parse_int(
                source.get("VOICE_INACTIVITY_MINUTES"),
                10,
                "VOICE_INACTIVITY_MINUTES",
                minimum=1,
            ),
            auto_shutdown_minutes=_parse_int(
                source.get("AUTO_SHUTDOWN_MINUTES"),
                0,
                "AUTO_SHUTDOWN_MINUTES",
                minimum=0,
            ),
            sync_guild_id=_parse_optional_int(source.get("SYNC_GUILD_ID"), "SYNC_GUILD_ID"),
            custom_tracks_manifest=manifest,
            custom_tracks_s3_bucket=s3_bucket,
            custom_tracks_lavalink_root=lavalink_root,
            pot_provider_url=pot_provider_url,
            pot_refresh_minutes=_parse_int(
                source.get("POT_REFRESH_MINUTES"),
                30,
                "POT_REFRESH_MINUTES",
                minimum=0,
            ),
        )
