"""Unit tests for environment configuration parsing."""

import pytest

from timinem.config import Settings


def test_settings_from_env_defaults() -> None:
    settings = Settings.from_env({"DISCORD_TOKEN": "bot-token-placeholder"})
    assert settings.discord_token == "bot-token-placeholder"
    assert settings.lavalink_uri == "http://127.0.0.1:2333"
    assert settings.lavalink_password == "youshallnotpass"
    assert settings.voice_inactivity_minutes == 10
    assert settings.auto_shutdown_minutes == 0
    assert settings.sync_guild_id is None
    assert settings.custom_tracks_manifest is None
    assert settings.pot_provider_url is None
    assert settings.pot_refresh_minutes == 30


def test_settings_from_env_custom_values() -> None:
    settings = Settings.from_env(
        {
            "TOKEN": "legacy-env-name-token",
            "LAVALINK_URI": "http://lavalink:2333",
            "LAVALINK_PASSWORD": "secret-pass",
            "VOICE_INACTIVITY_MINUTES": "15",
            "AUTO_SHUTDOWN_MINUTES": "20",
            "SYNC_GUILD_ID": "123456789012345678",
            "CUSTOM_TRACKS_MANIFEST": '{"intro": {"title": "Intro", "local_file": "intro.mp3"}}',
            "CUSTOM_TRACKS_S3_BUCKET": "my-private-bucket",
            "POT_PROVIDER_URL": " http://127.0.0.1:4416 ",
            "POT_REFRESH_MINUTES": "45",
        }
    )
    assert settings.discord_token == "legacy-env-name-token"
    assert settings.lavalink_uri == "http://lavalink:2333"
    assert settings.lavalink_password == "secret-pass"
    assert settings.voice_inactivity_minutes == 15
    assert settings.auto_shutdown_minutes == 20
    assert settings.sync_guild_id == 123456789012345678
    assert settings.custom_tracks_s3_bucket == "my-private-bucket"
    assert settings.pot_provider_url == "http://127.0.0.1:4416"
    assert settings.pot_refresh_minutes == 45


def test_settings_requires_token() -> None:
    with pytest.raises(ValueError, match="DISCORD_TOKEN"):
        Settings.from_env({})


def test_settings_rejects_invalid_integers() -> None:
    with pytest.raises(ValueError, match="VOICE_INACTIVITY_MINUTES"):
        Settings.from_env({"DISCORD_TOKEN": "tok", "VOICE_INACTIVITY_MINUTES": "0"})

    with pytest.raises(ValueError, match="AUTO_SHUTDOWN_MINUTES"):
        Settings.from_env({"DISCORD_TOKEN": "tok", "AUTO_SHUTDOWN_MINUTES": "abc"})

    with pytest.raises(ValueError, match="POT_REFRESH_MINUTES"):
        Settings.from_env({"DISCORD_TOKEN": "tok", "POT_REFRESH_MINUTES": "-1"})
