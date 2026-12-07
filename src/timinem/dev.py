"""Cross-platform local development task runner (`uv run dev <command>`)."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence

from dotenv import load_dotenv

Runner = Callable[[list[str]], int]
HttpRequest = Callable[..., tuple[int, str]]

DISCORD_API_BASE = "https://discord.com/api/v10"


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


def _default_http_request(
    url: str,
    *,
    method: str,
    headers: dict[str, str],
    data: bytes | None = None,
) -> tuple[int, str]:
    """Perform an HTTP request and return (status_code, response_body)."""
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return exc.code, body


def clear_guild_commands(
    guild_ids: Sequence[str],
    *,
    env: Mapping[str, str] | None = None,
    http_request: HttpRequest = _default_http_request,
) -> int:
    """Clear guild-scoped slash commands on Discord for the given guild IDs."""
    if env is None:
        load_dotenv()
        source: Mapping[str, str] = os.environ
    else:
        source = env

    token = (source.get("DISCORD_TOKEN") or source.get("TOKEN") or "").strip()
    if not token:
        print(
            "Error: DISCORD_TOKEN is required (set it in .env or environment).",
            file=sys.stderr,
        )
        return 1

    raw_ids = list(guild_ids) if guild_ids else [source.get("SYNC_GUILD_ID") or ""]
    targets = [gid.strip() for gid in raw_ids if gid.strip()]
    if not targets:
        print(
            "Error: pass one or more guild IDs or set SYNC_GUILD_ID in .env.",
            file=sys.stderr,
        )
        return 1

    for gid in targets:
        if not gid.isdigit():
            print(f"Error: invalid guild ID {gid!r} (expected digits only).", file=sys.stderr)
            return 1

    headers = {
        "Authorization": f"Bot {token}",
        "Content-Type": "application/json",
        "User-Agent": "Timinem/2.0",
    }
    try:
        app_status, app_body = http_request(
            f"{DISCORD_API_BASE}/oauth2/applications/@me",
            method="GET",
            headers=headers,
        )
    except OSError as exc:
        print(f"Error: failed to reach Discord API ({exc}).", file=sys.stderr)
        return 1

    if app_status < 200 or app_status >= 300:
        print(f"Error: Discord application lookup failed ({app_status}).", file=sys.stderr)
        return 1

    app_id = str(json.loads(app_body)["id"])
    for gid in targets:
        url = f"{DISCORD_API_BASE}/applications/{app_id}/guilds/{gid}/commands"
        try:
            status, body = http_request(url, method="PUT", headers=headers, data=b"[]")
        except OSError as exc:
            print(f"Error: failed clearing commands for {gid} ({exc}).", file=sys.stderr)
            return 1
        if status < 200 or status >= 300:
            print(
                f"Error: failed clearing commands for {gid} ({status}: {body}).",
                file=sys.stderr,
            )
            return 1
        print(f"Cleared guild commands for {gid}.")

    return 0


def dispatch(
    args: argparse.Namespace,
    *,
    runner: Runner = _default_runner,
    env: Mapping[str, str] | None = None,
    http_request: HttpRequest = _default_http_request,
) -> int:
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

    if cmd == "clear-commands":
        return clear_guild_commands(args.guild_ids, env=env, http_request=http_request)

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
    clear_parser = sub.add_parser(
        "clear-commands",
        help="Clear guild-scoped slash commands (useful to remove duplicates after local testing).",
    )
    clear_parser.add_argument(
        "guild_ids",
        nargs="*",
        metavar="GUILD_ID",
        help="Guild ID(s) to clear (defaults to SYNC_GUILD_ID from .env).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for `uv run dev`."""
    parser = build_parser()
    parsed = parser.parse_args(argv)
    return dispatch(parsed)


if __name__ == "__main__":
    raise SystemExit(main())
