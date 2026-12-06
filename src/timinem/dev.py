"""Cross-platform local development task runner (`uv run dev <command>`)."""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Callable, Sequence

Runner = Callable[[list[str]], int]


def _default_runner(cmd: list[str]) -> int:
    """Execute a command in the foreground and return its exit code."""
    completed = subprocess.run(cmd, check=False)
    return completed.returncode


def build_compose_command(*args: str) -> list[str]:
    """Build a `docker compose` command list."""
    return ["docker", "compose", *args]


def _run_step(cmd: list[str], runner: Runner) -> int:
    """Run a single command, gracefully converting Ctrl+C into exit code 130."""
    try:
        return runner(cmd)
    except KeyboardInterrupt:
        return 130


def dispatch(args: argparse.Namespace, *, runner: Runner = _default_runner) -> int:
    """Dispatch a parsed `dev` subcommand using the provided command runner."""
    cmd = args.command

    if cmd == "up":
        return _run_step(
            build_compose_command("up", "-d", "--wait", "yt-cipher", "lavalink"), runner
        )

    if cmd == "down":
        return _run_step(build_compose_command("down"), runner)

    if cmd == "logs":
        return _run_step(build_compose_command("logs", "-f", "yt-cipher", "lavalink"), runner)

    if cmd == "bot":
        return _run_step([sys.executable, "-m", "timinem"], runner)

    if cmd == "check":
        ruff_rc = _run_step(
            [sys.executable, "-m", "ruff", "check", "src", "launcher", "scripts", "tests"],
            runner,
        )
        if ruff_rc != 0:
            return ruff_rc
        return _run_step([sys.executable, "-m", "pytest", "-v"], runner)

    if cmd == "run":
        up_rc = _run_step(
            build_compose_command("up", "-d", "--wait", "yt-cipher", "lavalink"), runner
        )
        if up_rc != 0:
            return up_rc
        try:
            return _run_step([sys.executable, "-m", "timinem"], runner)
        finally:
            if not args.keep_docker:
                _run_step(build_compose_command("down"), runner)

    raise ValueError(f"Unknown command: {cmd}")


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser for `uv run dev`."""
    parser = argparse.ArgumentParser(
        prog="dev",
        description="Local Docker + Python task runner for Timinem.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("up", help="Start yt-cipher and Lavalink in Docker and wait until healthy.")
    sub.add_parser("bot", help="Run the bot locally (assumes Lavalink is already running).")
    run_parser = sub.add_parser(
        "run",
        help="Start Docker audio services, run the bot, and run `docker compose down` on exit.",
    )
    run_parser.add_argument(
        "--keep-docker",
        action="store_true",
        help="Leave Docker containers running after the bot exits.",
    )
    sub.add_parser("down", help="Stop and remove the Docker Compose containers.")
    sub.add_parser("logs", help="Follow yt-cipher and Lavalink container logs.")
    sub.add_parser("check", help="Run ruff lint and pytest unit tests.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for `uv run dev`."""
    parser = build_parser()
    parsed = parser.parse_args(argv)
    return dispatch(parsed)


if __name__ == "__main__":
    raise SystemExit(main())
