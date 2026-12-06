"""Synchronous unit tests for the local `uv run dev` task runner."""

import sys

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
