"""Synchronous unit tests for TiminemBot shutdown and presence behavior."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any, cast

import discord
import pytest
import wavelink

from timinem.bot import TiminemBot
from timinem.config import Settings


def _run_sync[T](coro: Coroutine[Any, Any, T]) -> T:
    """Drive a coroutine without creating an event loop (sandbox-safe)."""
    try:
        coro.send(None)
    except StopIteration as exc:
        return cast(T, exc.value)
    raise AssertionError("Expected coroutine to complete without yielding.")


class _FakeWatchdogTask:
    def __init__(self, *, done: bool = False) -> None:
        self._done = done
        self.cancelled = False

    def done(self) -> bool:
        return self._done

    def cancel(self) -> bool:
        self.cancelled = True
        return True


class _FakeVoiceClient:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.cleaned_up = False

    async def cleanup_and_disconnect(self) -> None:
        self.cleaned_up = True
        if self.fail:
            raise RuntimeError("voice disconnect failed")


def _make_bot(
    monkeypatch: pytest.MonkeyPatch, voice_clients: list[Any] | None = None
) -> tuple[TiminemBot, dict[str, int]]:
    bot = TiminemBot(Settings(discord_token="test-token"))
    state = {"closed": 0, "pool_closed": 0}

    async def fake_close() -> None:
        state["closed"] += 1

    monkeypatch.setattr(bot, "close", fake_close)
    monkeypatch.setattr(type(bot), "voice_clients", property(lambda _self: voice_clients or []))
    return bot, state


def test_shutdown_gracefully_does_not_cancel_self_when_called_from_watchdog(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vc = _FakeVoiceClient()
    bot, state = _make_bot(monkeypatch, voice_clients=[vc])
    watchdog = _FakeWatchdogTask()
    bot._watchdog_task = cast(asyncio.Task[None], watchdog)

    async def fake_pool_close() -> None:
        state["pool_closed"] += 1

    monkeypatch.setattr(wavelink.Pool, "close", fake_pool_close)
    monkeypatch.setattr(asyncio, "current_task", lambda: watchdog)

    _run_sync(bot.shutdown_gracefully())

    assert watchdog.cancelled is False
    assert vc.cleaned_up is True
    assert state["pool_closed"] == 1
    assert state["closed"] == 1


def test_shutdown_gracefully_cancels_watchdog_from_another_task(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bot, state = _make_bot(monkeypatch)
    watchdog = _FakeWatchdogTask()
    other_task = _FakeWatchdogTask()
    bot._watchdog_task = cast(asyncio.Task[None], watchdog)

    async def fake_pool_close() -> None:
        state["pool_closed"] += 1

    monkeypatch.setattr(wavelink.Pool, "close", fake_pool_close)
    monkeypatch.setattr(asyncio, "current_task", lambda: other_task)

    _run_sync(bot.shutdown_gracefully())

    assert watchdog.cancelled is True
    assert state["pool_closed"] == 1
    assert state["closed"] == 1


def test_shutdown_gracefully_still_closes_bot_if_pool_close_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    failing_vc = _FakeVoiceClient(fail=True)
    bot, state = _make_bot(monkeypatch, voice_clients=[failing_vc])

    async def failing_pool_close() -> None:
        state["pool_closed"] += 1
        raise RuntimeError("lavalink pool error")

    monkeypatch.setattr(wavelink.Pool, "close", failing_pool_close)
    monkeypatch.setattr(asyncio, "current_task", lambda: None)

    _run_sync(bot.shutdown_gracefully())

    assert failing_vc.cleaned_up is True
    assert state["pool_closed"] == 1
    assert state["closed"] == 1


def test_on_ready_sets_custom_status_presence(monkeypatch: pytest.MonkeyPatch) -> None:
    bot = TiminemBot(Settings(discord_token="test-token"))
    recorded: list[Any] = []

    async def fake_change_presence(*, activity: Any = None, **_kwargs: Any) -> None:
        recorded.append(activity)

    monkeypatch.setattr(bot, "change_presence", fake_change_presence)

    _run_sync(bot.on_ready())

    assert len(recorded) == 1
    activity = recorded[0]
    assert isinstance(activity, discord.CustomActivity)
    payload = activity.to_dict()
    assert payload["type"] == 4
    assert payload["state"] == "Watching you sleep."
