"""Synchronous unit tests for MusicCog voice timers, title display, and seek commands."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, cast

import discord
import wavelink

from timinem.cogs.music import MusicCog
from timinem.config import Settings
from timinem.player import TiminemPlayer


def _run_sync[T](coro: Coroutine[Any, Any, T]) -> T:
    """Drive a coroutine without creating an event loop (sandbox-safe)."""
    try:
        coro.send(None)
    except StopIteration as exc:
        return cast(T, exc.value)
    raise AssertionError("Expected coroutine to complete without yielding.")


@dataclass
class _FakeMember:
    id: int
    bot: bool = False
    guild: _FakeGuild | None = None
    voice: Any = None


class _FakeChannel:
    def __init__(self, channel_id: int, members: list[_FakeMember]) -> None:
        self.id = channel_id
        self.members = members


class _FakeGuild:
    def __init__(self, guild_id: int = 100, voice_client: Any = None) -> None:
        self.id = guild_id
        self.voice_client = voice_client


class _FakeBot:
    def __init__(self, bot_user_id: int = 999, voice_inactivity_minutes: int = 10) -> None:
        self.user = SimpleNamespace(id=bot_user_id)
        self.settings = Settings(
            discord_token="test-token",
            voice_inactivity_minutes=voice_inactivity_minutes,
        )
        self.activity_touches = 0

    def touch_activity(self) -> None:
        self.activity_touches += 1


class _FakeResponse:
    def __init__(self) -> None:
        self.messages: list[tuple[str, bool]] = []

    async def send_message(
        self, content: str = "", *, ephemeral: bool = False, **_kwargs: Any
    ) -> None:
        self.messages.append((content, ephemeral))


class _FakeInteraction:
    def __init__(self, guild: _FakeGuild, user: Any) -> None:
        self.guild = guild
        self.user = user
        self.response = _FakeResponse()


class _FakePlayer:
    def __init__(
        self,
        *,
        guild: _FakeGuild,
        channel: _FakeChannel | None,
        playing: bool = True,
        paused: bool = False,
        pending_timer: bool = False,
    ) -> None:
        self.guild = guild
        self.channel = channel
        self.connected = channel is not None
        self.playing = playing
        self.paused = paused
        self.has_pending_inactivity_disconnect = pending_timer
        self.mark_active_calls = 0
        self.cancel_calls = 0
        self.schedule_calls: list[float] = []
        self.current: Any = None
        self.position = 0
        self.skip_calls: list[bool] = []
        self.seek_calls: list[int] = []

    async def skip(self, *, force: bool = False) -> None:
        self.skip_calls.append(force)

    async def seek(self, position: int = 0, /) -> None:
        self.seek_calls.append(position)
        self.position = position

    def mark_active(self) -> None:
        self.mark_active_calls += 1
        self.cancel_inactivity_disconnect()

    def schedule_inactivity_disconnect(self, timeout_seconds: float, _on_timeout: Any) -> None:
        self.has_pending_inactivity_disconnect = True
        self.schedule_calls.append(timeout_seconds)

    def cancel_inactivity_disconnect(self) -> None:
        self.cancel_calls += 1
        self.has_pending_inactivity_disconnect = False


def test_track_start_in_empty_vc_preserves_existing_inactivity_timer() -> None:
    bot = _FakeBot()
    cog = MusicCog(cast(Any, bot))
    channel = _FakeChannel(1, [_FakeMember(999, bot=True)])
    guild = _FakeGuild()
    player = _FakePlayer(guild=guild, channel=channel, pending_timer=True)
    guild.voice_client = player

    payload = SimpleNamespace(player=player, track=SimpleNamespace(title="Next Song"))
    _run_sync(cog.on_wavelink_track_start(cast(wavelink.TrackStartEventPayload, payload)))

    assert player.mark_active_calls == 0
    assert player.cancel_calls == 0
    assert player.has_pending_inactivity_disconnect is True
    assert player.schedule_calls == []
    assert bot.activity_touches == 1


def test_track_start_in_empty_vc_arms_timer_when_none_pending() -> None:
    bot = _FakeBot(voice_inactivity_minutes=12)
    cog = MusicCog(cast(Any, bot))
    channel = _FakeChannel(1, [_FakeMember(999, bot=True)])
    guild = _FakeGuild()
    player = _FakePlayer(guild=guild, channel=channel, pending_timer=False)
    guild.voice_client = player

    payload = SimpleNamespace(player=player, track=SimpleNamespace(title="Solo Track"))
    _run_sync(cog.on_wavelink_track_start(cast(wavelink.TrackStartEventPayload, payload)))

    assert player.mark_active_calls == 0
    assert player.has_pending_inactivity_disconnect is True
    assert player.schedule_calls == [720]


def test_track_start_with_human_listener_marks_player_active() -> None:
    bot = _FakeBot()
    cog = MusicCog(cast(Any, bot))
    channel = _FakeChannel(1, [_FakeMember(999, bot=True), _FakeMember(42, bot=False)])
    guild = _FakeGuild()
    player = _FakePlayer(guild=guild, channel=channel, pending_timer=True)
    guild.voice_client = player

    payload = SimpleNamespace(player=player, track=SimpleNamespace(title="Party Song"))
    _run_sync(cog.on_wavelink_track_start(cast(wavelink.TrackStartEventPayload, payload)))

    assert player.mark_active_calls == 1
    assert player.cancel_calls == 1
    assert player.has_pending_inactivity_disconnect is False


def test_voice_state_update_ignores_unrelated_vc_and_manages_empty_timer() -> None:
    bot = _FakeBot(voice_inactivity_minutes=10)
    cog = MusicCog(cast(Any, bot))
    bot_vc = _FakeChannel(10, [_FakeMember(999, bot=True)])
    other_vc = _FakeChannel(20, [_FakeMember(55, bot=False)])
    guild = _FakeGuild()
    player = _FakePlayer(guild=guild, channel=bot_vc, playing=True, pending_timer=False)
    guild.voice_client = player

    human = _FakeMember(42, bot=False)
    human.guild = guild

    # Event in an unrelated channel must be ignored.
    _run_sync(
        cog.on_voice_state_update(
            cast(discord.Member, human),
            cast(discord.VoiceState, SimpleNamespace(channel=other_vc)),
            cast(discord.VoiceState, SimpleNamespace(channel=None)),
        )
    )
    assert player.schedule_calls == []

    # Last human leaves bot's VC -> arms timer once.
    _run_sync(
        cog.on_voice_state_update(
            cast(discord.Member, human),
            cast(discord.VoiceState, SimpleNamespace(channel=bot_vc)),
            cast(discord.VoiceState, SimpleNamespace(channel=None)),
        )
    )
    assert player.schedule_calls == [600]

    # Another bot event in bot's VC while still empty does NOT reset pending timer.
    other_bot = _FakeMember(888, bot=True)
    other_bot.guild = guild
    _run_sync(
        cog.on_voice_state_update(
            cast(discord.Member, other_bot),
            cast(discord.VoiceState, SimpleNamespace(channel=bot_vc)),
            cast(discord.VoiceState, SimpleNamespace(channel=None)),
        )
    )
    assert player.schedule_calls == [600]

    # Human rejoins bot's VC while playing -> cancels pending timer.
    bot_vc.members.append(human)
    _run_sync(
        cog.on_voice_state_update(
            cast(discord.Member, human),
            cast(discord.VoiceState, SimpleNamespace(channel=None)),
            cast(discord.VoiceState, SimpleNamespace(channel=bot_vc)),
        )
    )
    assert player.cancel_calls == 1
    assert player.has_pending_inactivity_disconnect is False


def test_player_has_pending_inactivity_disconnect_property() -> None:
    player = object.__new__(TiminemPlayer)
    player._idle_disconnect_task = None
    assert player.has_pending_inactivity_disconnect is False

    player._idle_disconnect_task = cast(Any, SimpleNamespace(done=lambda: False))
    assert player.has_pending_inactivity_disconnect is True

    # Wavelink's internal _inactivity_cancel() must not disturb _idle_disconnect_task.
    player._inactivity_task = None
    player._inactivity_cancel()
    assert player.has_pending_inactivity_disconnect is True

    player._idle_disconnect_task = cast(Any, SimpleNamespace(done=lambda: True))
    assert player.has_pending_inactivity_disconnect is False


class _DummyIdleTask:
    def __init__(self, *, done: bool = False) -> None:
        self._done = done
        self.cancelled = False

    def done(self) -> bool:
        return self._done

    def cancel(self) -> bool:
        self.cancelled = True
        return True


def test_cleanup_and_disconnect_does_not_cancel_self_when_called_from_timer(
    monkeypatch: Any,
) -> None:
    player = object.__new__(TiminemPlayer)
    idle_task = _DummyIdleTask()
    player._idle_disconnect_task = cast(Any, idle_task)
    events: list[str] = []

    class _DummyQueue:
        def reset(self) -> None:
            events.append("reset")

    async def fake_disconnect() -> None:
        events.append("disconnect")

    player.queue = cast(Any, _DummyQueue())
    monkeypatch.setattr(player, "disconnect", fake_disconnect)
    monkeypatch.setattr(asyncio, "current_task", lambda: idle_task)

    _run_sync(player.cleanup_and_disconnect())

    assert idle_task.cancelled is False
    assert player._idle_disconnect_task is None
    assert events == ["reset", "disconnect"]


def test_cleanup_and_disconnect_cancels_timer_from_another_task(monkeypatch: Any) -> None:
    player = object.__new__(TiminemPlayer)
    idle_task = _DummyIdleTask()
    other_task = _DummyIdleTask()
    player._idle_disconnect_task = cast(Any, idle_task)
    events: list[str] = []

    class _DummyQueue:
        def reset(self) -> None:
            events.append("reset")

    async def fake_disconnect() -> None:
        events.append("disconnect")

    player.queue = cast(Any, _DummyQueue())
    monkeypatch.setattr(player, "disconnect", fake_disconnect)
    monkeypatch.setattr(asyncio, "current_task", lambda: other_task)

    _run_sync(player.cleanup_and_disconnect())

    assert idle_task.cancelled is True
    assert player._idle_disconnect_task is None
    assert events == ["reset", "disconnect"]


def test_skip_uses_title_override_for_custom_tracks(monkeypatch: Any) -> None:
    monkeypatch.setattr(discord, "Member", _FakeMember)
    bot = _FakeBot()
    cog = MusicCog(cast(Any, bot))
    channel = _FakeChannel(10, [_FakeMember(999, bot=True), _FakeMember(42, bot=False)])
    guild = _FakeGuild()
    player = _FakePlayer(guild=guild, channel=channel, playing=True)
    player.current = SimpleNamespace(
        title="Unknown title",
        extras=SimpleNamespace(title_override="Custom Track", hide_uri=True),
    )
    guild.voice_client = player

    user = _FakeMember(42, bot=False, voice=SimpleNamespace(channel=channel))
    interaction = _FakeInteraction(guild, user)

    _run_sync(cog.skip.callback(cog, cast(discord.Interaction, interaction)))

    assert player.skip_calls == [True]
    assert interaction.response.messages == [("Skipped `Custom Track`.", False)]


def _setup_seek_test(
    monkeypatch: Any,
    *,
    playing: bool = True,
    paused: bool = False,
    position: int = 30_000,
    length: int = 120_000,
    is_stream: bool = False,
    is_seekable: bool = True,
    title: str = "Demo Song",
    title_override: str | None = None,
) -> tuple[MusicCog, _FakePlayer, _FakeInteraction]:
    monkeypatch.setattr(discord, "Member", _FakeMember)
    bot = _FakeBot()
    cog = MusicCog(cast(Any, bot))
    channel = _FakeChannel(10, [_FakeMember(999, bot=True), _FakeMember(42, bot=False)])
    guild = _FakeGuild()
    player = _FakePlayer(guild=guild, channel=channel, playing=playing, paused=paused)
    player.position = position
    if playing or paused:
        extras = SimpleNamespace(title_override=title_override) if title_override else None
        player.current = SimpleNamespace(
            title=title,
            length=length,
            is_stream=is_stream,
            is_seekable=is_seekable,
            extras=extras,
        )
    guild.voice_client = player
    user = _FakeMember(42, bot=False, voice=SimpleNamespace(channel=channel))
    return cog, player, _FakeInteraction(guild, user)


def test_forward_rewind_and_restart_seek_correctly(monkeypatch: Any) -> None:
    # /forward default 10s
    cog, player, interaction = _setup_seek_test(monkeypatch, position=30_000, length=120_000)
    _run_sync(cog.forward.callback(cog, cast(discord.Interaction, interaction)))
    assert player.seek_calls == [40_000]
    assert interaction.response.messages == [
        ("Fast-forwarded **10s** in `Demo Song` (`00:40` / `02:00`).", False)
    ]

    # /forward clamps at track end
    cog, player, interaction = _setup_seek_test(monkeypatch, position=115_000, length=120_000)
    _run_sync(cog.forward.callback(cog, cast(discord.Interaction, interaction), 20))
    assert player.seek_calls == [120_000]
    assert interaction.response.messages == [
        ("Fast-forwarded **20s** in `Demo Song` (`02:00` / `02:00`).", False)
    ]

    # /rewind default 10s + clamps at 0
    cog, player, interaction = _setup_seek_test(
        monkeypatch,
        position=5_000,
        length=120_000,
        title="Unknown title",
        title_override="Custom Intro",
    )
    _run_sync(cog.rewind.callback(cog, cast(discord.Interaction, interaction)))
    assert player.seek_calls == [0]
    assert interaction.response.messages == [
        ("Rewound **10s** in `Custom Intro` (`00:00` / `02:00`).", False)
    ]

    # /restart while paused seeks to 0 and uses title_override
    cog, player, interaction = _setup_seek_test(
        monkeypatch,
        playing=False,
        paused=True,
        position=65_000,
        length=120_000,
        title="Unknown title",
        title_override="Custom Track",
    )
    _run_sync(cog.restart.callback(cog, cast(discord.Interaction, interaction)))
    assert player.seek_calls == [0]
    assert interaction.response.messages == [("Restarted `Custom Track`.", False)]


def test_seek_commands_reject_idle_and_unseekable_tracks(monkeypatch: Any) -> None:
    # Nothing playing
    cog, player, interaction = _setup_seek_test(monkeypatch, playing=False, paused=False)
    _run_sync(cog.forward.callback(cog, cast(discord.Interaction, interaction)))
    assert player.seek_calls == []
    assert interaction.response.messages == [(":x: Nothing is currently playing.", True)]

    # Livestream
    cog, player, interaction = _setup_seek_test(monkeypatch, is_stream=True)
    _run_sync(cog.rewind.callback(cog, cast(discord.Interaction, interaction)))
    assert player.seek_calls == []
    assert interaction.response.messages == [(":x: This track does not support seeking.", True)]

    # Unseekable track
    cog, player, interaction = _setup_seek_test(monkeypatch, is_seekable=False)
    _run_sync(cog.restart.callback(cog, cast(discord.Interaction, interaction)))
    assert player.seek_calls == []
    assert interaction.response.messages == [(":x: This track does not support seeking.", True)]


def test_seek_timestamp_command(monkeypatch: Any) -> None:
    # Valid MM:SS timestamp + title_override
    cog, player, interaction = _setup_seek_test(
        monkeypatch,
        length=240_000,
        title="Unknown title",
        title_override="Custom Track",
    )
    _run_sync(cog.seek.callback(cog, cast(discord.Interaction, interaction), "1:30"))
    assert player.seek_calls == [90_000]
    assert interaction.response.messages == [
        ("Seeked to `01:30` / `04:00` in `Custom Track`.", False)
    ]

    # Invalid format rejected ephemerally without seeking
    cog, player, interaction = _setup_seek_test(monkeypatch, length=240_000)
    _run_sync(cog.seek.callback(cog, cast(discord.Interaction, interaction), "1:75"))
    assert player.seek_calls == []
    assert interaction.response.messages == [
        (":x: Seconds must be below 60 in `MM:SS` format.", True)
    ]

    # Exceeding track length rejected ephemerally without seeking
    cog, player, interaction = _setup_seek_test(monkeypatch, length=120_000)
    _run_sync(cog.seek.callback(cog, cast(discord.Interaction, interaction), "2:05"))
    assert player.seek_calls == []
    assert interaction.response.messages == [
        (":x: Timestamp `02:05` exceeds the track length (`02:00`).", True)
    ]

    # Idle / unseekable rejected
    cog, player, interaction = _setup_seek_test(monkeypatch, playing=False, paused=False)
    _run_sync(cog.seek.callback(cog, cast(discord.Interaction, interaction), "30"))
    assert player.seek_calls == []
    assert interaction.response.messages == [(":x: Nothing is currently playing.", True)]

    cog, player, interaction = _setup_seek_test(monkeypatch, is_stream=True)
    _run_sync(cog.seek.callback(cog, cast(discord.Interaction, interaction), "30"))
    assert player.seek_calls == []
    assert interaction.response.messages == [(":x: This track does not support seeking.", True)]


def test_shutdown_command_message_and_call(monkeypatch: Any) -> None:
    monkeypatch.setattr(discord, "Member", _FakeMember)
    bot = _FakeBot()
    shutdown_calls = 0

    async def fake_is_owner(_user: Any) -> bool:
        return True

    async def fake_shutdown() -> None:
        nonlocal shutdown_calls
        shutdown_calls += 1

    monkeypatch.setattr(bot, "is_owner", fake_is_owner, raising=False)
    monkeypatch.setattr(bot, "shutdown_gracefully", fake_shutdown, raising=False)

    cog = MusicCog(cast(Any, bot))
    user = _FakeMember(42, bot=False)
    monkeypatch.setattr(
        user, "guild_permissions", SimpleNamespace(manage_guild=True), raising=False
    )
    interaction = _FakeInteraction(_FakeGuild(), user)

    _run_sync(cog.shutdown.callback(cog, cast(discord.Interaction, interaction)))

    assert shutdown_calls == 1
    assert interaction.response.messages == [("Shutting down Timinem...", False)]
