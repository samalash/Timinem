"""Synchronous unit tests for PO-token sidecar syncing and TiminemBot refresh cleanup."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Coroutine
from typing import Any, cast

import pytest
import wavelink

from timinem.bot import TiminemBot
from timinem.config import Settings
from timinem.pot_sync import fetch_pot_token, push_pot_to_lavalink, sync_pot_token_once


def _run_sync[T](coro: Coroutine[Any, Any, T]) -> T:
    """Drive a coroutine without creating an event loop (sandbox-safe)."""
    try:
        coro.send(None)
    except StopIteration as exc:
        return cast(T, exc.value)
    raise AssertionError("Expected coroutine to complete without yielding.")


def test_fetch_pot_token_supports_content_binding_and_visitor_data() -> None:
    calls: list[tuple[str, str, dict[str, str], bytes | None]] = []

    def fake_http(
        url: str,
        *,
        method: str,
        headers: dict[str, str],
        data: bytes | None = None,
        timeout: float = 0.0,
    ) -> tuple[int, str]:
        calls.append((url, method, headers, data))
        assert timeout > 0
        return 200, json.dumps({"poToken": "pot-abc", "contentBinding": "visitor-xyz"})

    po_token, visitor_data = fetch_pot_token(
        "http://127.0.0.1:4416/",
        bypass_cache=True,
        http_request=fake_http,
    )
    assert (po_token, visitor_data) == ("pot-abc", "visitor-xyz")
    assert calls[0][0] == "http://127.0.0.1:4416/get_pot"
    assert calls[0][1] == "POST"
    assert calls[0][2]["Content-Type"] == "application/json"
    assert json.loads(calls[0][3] or b"{}") == {"bypass_cache": True}

    def fallback_http(*_args: Any, **_kwargs: Any) -> tuple[int, str]:
        return 200, json.dumps({"poToken": "pot-2", "visitorData": "vis-2"})

    assert fetch_pot_token("http://127.0.0.1:4416", http_request=fallback_http) == (
        "pot-2",
        "vis-2",
    )


def test_fetch_pot_token_errors() -> None:
    with pytest.raises(RuntimeError, match="503"):
        fetch_pot_token(
            "http://127.0.0.1:4416",
            http_request=lambda *_a, **_kw: (503, "busy"),
        )

    with pytest.raises(RuntimeError, match="missing token fields"):
        fetch_pot_token(
            "http://127.0.0.1:4416",
            http_request=lambda *_a, **_kw: (200, json.dumps({"poToken": "only-pot"})),
        )


def test_push_pot_to_lavalink_and_sync_once() -> None:
    calls: list[tuple[str, str, dict[str, str], dict[str, Any]]] = []

    def fake_http(
        url: str,
        *,
        method: str,
        headers: dict[str, str],
        data: bytes | None = None,
        timeout: float = 0.0,
    ) -> tuple[int, str]:
        assert timeout > 0
        body = json.loads(data or b"{}")
        calls.append((url, method, headers, body))
        if url.endswith("/get_pot"):
            return 200, json.dumps({"poToken": "pot-live", "contentBinding": "vis-live"})
        return 204, ""

    sync_pot_token_once(
        "http://127.0.0.1:4416",
        "http://127.0.0.1:2333/",
        "lavalink-pass",
        bypass_cache=False,
        http_request=fake_http,
    )

    assert len(calls) == 2
    assert calls[0][0] == "http://127.0.0.1:4416/get_pot"
    assert calls[1][0] == "http://127.0.0.1:2333/youtube"
    assert calls[1][1] == "POST"
    assert calls[1][2]["Authorization"] == "lavalink-pass"
    assert calls[1][3] == {"poToken": "pot-live", "visitorData": "vis-live"}

    with pytest.raises(RuntimeError, match="401"):
        push_pot_to_lavalink(
            "http://127.0.0.1:2333",
            "wrong",
            po_token="pot",
            visitor_data="vis",
            http_request=lambda *_a, **_kw: (401, "unauthorized"),
        )


def test_shutdown_gracefully_cancels_pot_refresh_task(monkeypatch: pytest.MonkeyPatch) -> None:
    bot = TiminemBot(Settings(discord_token="test-token"))

    class _DummyTask:
        def __init__(self) -> None:
            self.cancelled = False

        def done(self) -> bool:
            return False

        def cancel(self) -> bool:
            self.cancelled = True
            return True

    pot_task = _DummyTask()
    bot._pot_refresh_task = cast(asyncio.Task[None], pot_task)

    closed = 0

    async def fake_pool_close() -> None:
        return None

    async def fake_close() -> None:
        nonlocal closed
        closed += 1

    monkeypatch.setattr(wavelink.Pool, "close", fake_pool_close)
    monkeypatch.setattr(bot, "close", fake_close)
    monkeypatch.setattr(type(bot), "voice_clients", property(lambda _self: []))
    monkeypatch.setattr(asyncio, "current_task", lambda: None)

    _run_sync(bot.shutdown_gracefully())

    assert pot_task.cancelled is True
    assert closed == 1
