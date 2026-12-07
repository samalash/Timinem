"""Timinem Discord bot client, Lavalink pool startup, and idle shutdown watchdog."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import cast

import discord
import wavelink
from discord.ext import commands

from timinem.cogs.music import MusicCog
from timinem.config import Settings
from timinem.custom_tracks import CustomTrackRegistry
from timinem.player import TiminemPlayer

logger = logging.getLogger(__name__)


class TiminemBot(commands.Bot):
    """Discord bot managing per-guild voice players and optional cloud auto-shutdown."""

    def __init__(self, settings: Settings) -> None:
        intents = discord.Intents.default()
        intents.voice_states = True
        super().__init__(command_prefix=commands.when_mentioned, intents=intents)
        self.settings = settings
        self.custom_tracks = CustomTrackRegistry.from_config(
            settings.custom_tracks_manifest,
            s3_bucket=settings.custom_tracks_s3_bucket,
            lavalink_root=settings.custom_tracks_lavalink_root,
        )
        self._last_activity = time.monotonic()
        self._watchdog_task: asyncio.Task[None] | None = None

    def touch_activity(self) -> None:
        """Update global activity timestamp used by the idle process shutdown watchdog."""
        self._last_activity = time.monotonic()

    async def setup_hook(self) -> None:
        """Connect to Lavalink, register cogs, sync slash commands, and start watchdog."""
        await self._connect_lavalink_with_retry()
        await self.add_cog(MusicCog(self))

        if self.settings.sync_guild_id is not None:
            guild_obj = discord.Object(id=self.settings.sync_guild_id)
            self.tree.copy_global_to(guild=guild_obj)
            synced = await self.tree.sync(guild=guild_obj)
            logger.info("Synced %d guild commands to %s.", len(synced), self.settings.sync_guild_id)
        else:
            synced = await self.tree.sync()
            logger.info("Synced %d global application commands.", len(synced))

        if self.settings.auto_shutdown_minutes > 0:
            self._watchdog_task = asyncio.create_task(self._idle_shutdown_watchdog())

    async def _connect_lavalink_with_retry(self, *, max_attempts: int = 12) -> None:
        """Connect to Lavalink v4, retrying briefly while a sidecar container boots."""
        node = wavelink.Node(
            uri=self.settings.lavalink_uri,
            password=self.settings.lavalink_password,
            inactive_player_timeout=self.settings.voice_inactivity_minutes * 60,
        )
        for attempt in range(1, max_attempts + 1):
            try:
                await wavelink.Pool.connect(nodes=[node], client=self)
                logger.info("Connected to Lavalink at %s.", self.settings.lavalink_uri)
                return
            except Exception as exc:
                if attempt == max_attempts:
                    raise
                delay = min(5.0, 1.5 * attempt)
                logger.warning(
                    "Lavalink connection attempt %d/%d failed (%s); retrying in %.1fs...",
                    attempt,
                    max_attempts,
                    exc,
                    delay,
                )
                await asyncio.sleep(delay)

    async def on_ready(self) -> None:
        logger.info("Logged in as %s.", self.user)
        await self.change_presence(
            activity=discord.Activity(type=discord.ActivityType.watching, name="you sleep.")
        )

    async def _idle_shutdown_watchdog(self) -> None:
        """Exit cleanly when all guilds are idle past AUTO_SHUTDOWN_MINUTES."""
        timeout_seconds = self.settings.auto_shutdown_minutes * 60
        try:
            while not self.is_closed():
                await asyncio.sleep(30)
                if self.voice_clients:
                    self.touch_activity()
                    continue
                idle_for = time.monotonic() - self._last_activity
                if idle_for >= timeout_seconds:
                    logger.info(
                        "All guilds idle for %.0fs (limit %ds); exiting cleanly.",
                        idle_for,
                        timeout_seconds,
                    )
                    await self.shutdown_gracefully()
                    return
        except asyncio.CancelledError:
            return

    async def shutdown_gracefully(self) -> None:
        """Disconnect all guild voice players, close Lavalink nodes, and exit the bot."""
        try:
            current_task = asyncio.current_task()
        except RuntimeError:
            current_task = None

        if (
            self._watchdog_task is not None
            and not self._watchdog_task.done()
            and self._watchdog_task is not current_task
        ):
            self._watchdog_task.cancel()

        for vc in list(self.voice_clients):
            player = cast(TiminemPlayer, vc)
            try:
                await player.cleanup_and_disconnect()
            except Exception:
                logger.exception("Failed to clean up voice client during shutdown.")

        try:
            await wavelink.Pool.close()
        except Exception:
            logger.exception("Failed to close Wavelink pool cleanly.")
        finally:
            await self.close()
