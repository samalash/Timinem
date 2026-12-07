"""Synchronous unit tests for the local `uv run dev` task runner."""

import json
import sys
from typing import Any

from timinem.dev import build_parser, dispatch


def test_dev_up_down_logs_and_check() -> None:
    calls: list[list[str]] = []

    def stub_runner(cmd: list[str]) -> int:
        calls.append(cmd)
        return 0

    parser = build_parser()
    assert dispatch(parser.parse_args(["up"]), runner=stub_runner) == 0
    assert dispatch(parser.parse_args(["down"]), runner=stub_runner) == 0
    assert dispatch(parser.parse_args(["logs"]), runner=stub_runner) == 0
    assert dispatch(parser.parse_args(["check"]), runner=stub_runner) == 0

    assert calls == [
        ["docker", "compose", "up", "-d", "--wait", "yt-cipher", "lavalink"],
        ["docker", "compose", "down"],
        ["docker", "compose", "logs", "-f", "yt-cipher", "lavalink"],
        [sys.executable, "-m", "ruff", "check", "src", "launcher", "scripts", "tests"],
        [sys.executable, "-m", "pytest", "-v"],
    ]


def test_dev_run_tears_down_docker_even_on_ctrl_c() -> None:
    calls: list[list[str]] = []

    def stub_runner(cmd: list[str]) -> int:
        calls.append(cmd)
        if cmd == [sys.executable, "-m", "timinem"]:
            raise KeyboardInterrupt
        return 0

    parser = build_parser()
    rc = dispatch(parser.parse_args(["run"]), runner=stub_runner)

    assert rc == 130
    assert calls == [
        ["docker", "compose", "up", "-d", "--wait", "yt-cipher", "lavalink"],
        [sys.executable, "-m", "timinem"],
        ["docker", "compose", "down"],
    ]


def test_dev_run_keep_docker_skips_down() -> None:
    calls: list[list[str]] = []

    def stub_runner(cmd: list[str]) -> int:
        calls.append(cmd)
        return 0

    parser = build_parser()
    rc = dispatch(parser.parse_args(["run", "--keep-docker"]), runner=stub_runner)

    assert rc == 0
    assert calls == [
        ["docker", "compose", "up", "-d", "--wait", "yt-cipher", "lavalink"],
        [sys.executable, "-m", "timinem"],
    ]


def test_dev_clear_commands_explicit_and_env_fallback(capsys: Any) -> None:
    requests: list[tuple[str, str, dict[str, str], bytes | None]] = []

    def fake_http(
        url: str,
        *,
        method: str,
        headers: dict[str, str],
        data: bytes | None = None,
    ) -> tuple[int, str]:
        requests.append((url, method, headers, data))
        if method == "GET":
            return 200, json.dumps({"id": "999888777666555444"})
        return 200, "[]"

    parser = build_parser()

    # Explicit multiple guild IDs
    rc = dispatch(
        parser.parse_args(["clear-commands", "111111111111111111", "222222222222222222"]),
        env={"DISCORD_TOKEN": "bot-token-placeholder"},
        http_request=fake_http,
    )
    assert rc == 0
    assert len(requests) == 3
    assert requests[0][0].endswith("/oauth2/applications/@me")
    assert requests[0][1] == "GET"
    assert requests[0][2]["Authorization"] == "Bot bot-token-placeholder"
    assert requests[1][0].endswith(
        "/applications/999888777666555444/guilds/111111111111111111/commands"
    )
    assert (requests[1][1], requests[1][3]) == ("PUT", b"[]")
    assert requests[2][0].endswith(
        "/applications/999888777666555444/guilds/222222222222222222/commands"
    )
    assert (requests[2][1], requests[2][3]) == ("PUT", b"[]")
    out = capsys.readouterr().out
    assert "Cleared guild commands for 111111111111111111." in out
    assert "Cleared guild commands for 222222222222222222." in out

    # Fallback to SYNC_GUILD_ID in env
    requests.clear()
    rc = dispatch(
        parser.parse_args(["clear-commands"]),
        env={"TOKEN": "legacy-token", "SYNC_GUILD_ID": "333333333333333333"},
        http_request=fake_http,
    )
    assert rc == 0
    assert len(requests) == 2
    assert requests[1][0].endswith(
        "/applications/999888777666555444/guilds/333333333333333333/commands"
    )


def test_dev_clear_commands_validation_errors(capsys: Any) -> None:
    calls = 0

    def fake_http(*_args: Any, **_kwargs: Any) -> tuple[int, str]:
        nonlocal calls
        calls += 1
        return 200, "{}"

    parser = build_parser()

    assert (
        dispatch(
            parser.parse_args(["clear-commands", "111"]),
            env={},
            http_request=fake_http,
        )
        == 1
    )
    assert "DISCORD_TOKEN" in capsys.readouterr().err

    assert (
        dispatch(
            parser.parse_args(["clear-commands"]),
            env={"DISCORD_TOKEN": "tok"},
            http_request=fake_http,
        )
        == 1
    )
    assert "SYNC_GUILD_ID" in capsys.readouterr().err

    assert (
        dispatch(
            parser.parse_args(["clear-commands", "not-a-guild-id"]),
            env={"DISCORD_TOKEN": "tok"},
            http_request=fake_http,
        )
        == 1
    )
    assert "invalid guild ID" in capsys.readouterr().err
    assert calls == 0
