"""Music playback slash commands and decoupled per-guild Wavelink event listeners."""

from __future__ import annotations

import contextlib
import logging
from typing import TYPE_CHECKING, Literal, cast

import discord
import wavelink
from discord import app_commands
from discord.ext import commands

from timinem.player import TiminemPlayer
from timinem.queue_ops import (
    compute_seek_position,
    format_duration,
    parse_timestamp_ms,
    track_display_title,
    track_display_uri,
)
from timinem.views import QueueView, build_queue_embed

if TYPE_CHECKING:
    from timinem.bot import TiminemBot

logger = logging.getLogger(__name__)


class MusicCog(commands.Cog):
    """Handles per-guild music slash commands and automatic voice lifecycle events."""

    def __init__(self, bot: TiminemBot) -> None:
        self.bot = bot

    # ------------------------------------------------------------------
    # Shared guild & voice helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _get_player(guild: discord.Guild | None) -> TiminemPlayer | None:
        if guild is None or guild.voice_client is None:
            return None
        return cast(TiminemPlayer, guild.voice_client)

    @staticmethod
    def _member_voice_channel(
        interaction: discord.Interaction,
    ) -> discord.VoiceChannel | discord.StageChannel | None:
        if not isinstance(interaction.user, discord.Member) or interaction.user.voice is None:
            return None
        return interaction.user.voice.channel

    @staticmethod
    def _has_human_listeners(player: TiminemPlayer) -> bool:
        if player.channel is None:
            return False
        return any(not m.bot for m in player.channel.members)

    async def _require_guild_player(
        self, interaction: discord.Interaction, *, require_same_channel: bool = True
    ) -> TiminemPlayer | None:
        """Validate that the bot has an active player (and optionally shares the user's VC)."""
        if interaction.guild is None:
            await interaction.response.send_message(
                ":x: This command can only be used inside a server.", ephemeral=True
            )
            return None

        player = self._get_player(interaction.guild)
        if player is None or not player.connected:
            await interaction.response.send_message(
                ":x: I am not connected to a voice channel.", ephemeral=True
            )
            return None

        if require_same_channel:
            user_vc = self._member_voice_channel(interaction)
            if user_vc is None or (player.channel is not None and user_vc.id != player.channel.id):
                await interaction.response.send_message(
                    ":x: Join my voice channel first to use this command.", ephemeral=True
                )
                return None

        if require_same_channel or self._has_human_listeners(player):
            player.mark_active()
        self.bot.touch_activity()
        return player

    async def _connect_or_move(
        self,
        interaction: discord.Interaction,
        voice_channel: discord.VoiceChannel | discord.StageChannel,
    ) -> TiminemPlayer | None:
        """Join the user's voice channel or move an existing guild player there."""
        assert interaction.guild is not None
        bot_member = interaction.guild.me
        perms = voice_channel.permissions_for(bot_member)
        if not perms.connect or not perms.speak:
            await interaction.response.send_message(
                ":x: I need permission to connect and speak in that voice channel.",
                ephemeral=True,
            )
            return None

        player = self._get_player(interaction.guild)
        if player is None:
            player = await voice_channel.connect(cls=TiminemPlayer, self_deaf=True)
        elif player.channel is not None and player.channel.id != voice_channel.id:
            await player.move_to(voice_channel)

        player.text_channel_id = interaction.channel_id
        player.mark_active()
        self.bot.touch_activity()
        return player

    def _schedule_idle_leave(self, player: TiminemPlayer, *, reason: str) -> None:
        """Schedule a per-guild voice disconnect after VOICE_INACTIVITY_MINUTES."""
        timeout_seconds = self.bot.settings.voice_inactivity_minutes * 60
        guild_id = player.guild.id if player.guild else "unknown"

        async def _disconnect() -> None:
            logger.info("Disconnecting guild %s due to inactivity (%s).", guild_id, reason)
            await player.cleanup_and_disconnect()
            self.bot.touch_activity()

        player.schedule_inactivity_disconnect(timeout_seconds, _disconnect)

    # ------------------------------------------------------------------
    # Event listeners (decoupled from /play)
    # ------------------------------------------------------------------

    @commands.Cog.listener()
    async def on_wavelink_track_start(self, payload: wavelink.TrackStartEventPayload) -> None:
        """Update activity on track start without canceling empty-VC disconnect timers."""
        player = cast(TiminemPlayer | None, payload.player)
        if player is None:
            return
        if self._has_human_listeners(player):
            player.mark_active()
        elif not player.has_pending_inactivity_disconnect:
            self._schedule_idle_leave(player, reason="voice channel empty")
        self.bot.touch_activity()
        logger.info(
            "Guild %s started track: %s",
            player.guild.id if player.guild else "unknown",
            track_display_title(payload.track),
        )

    @commands.Cog.listener()
    async def on_wavelink_track_end(self, payload: wavelink.TrackEndEventPayload) -> None:
        """Start the guild inactivity timer if playback ends with nothing left in queue."""
        player = cast(TiminemPlayer | None, payload.player)
        if player is None:
            return
        self.bot.touch_activity()

        if (
            not player.playing
            and player.queue.is_empty
            and player.queue.mode is wavelink.QueueMode.normal
        ):
            self._schedule_idle_leave(player, reason="queue empty")

    @commands.Cog.listener()
    async def on_wavelink_track_exception(
        self, payload: wavelink.TrackExceptionEventPayload
    ) -> None:
        """Log Lavalink track errors and surface a short notice in the guild text channel."""
        player = cast(TiminemPlayer | None, payload.player)
        guild_id = player.guild.id if player and player.guild else "unknown"
        raw_message = payload.exception.get("message") or payload.exception.get("cause") or ""
        summary = raw_message.splitlines()[0].strip() if raw_message else "Unknown playback error."
        track_title = track_display_title(payload.track)
        logger.warning(
            "Track exception in guild %s for %s: %s",
            guild_id,
            track_title,
            summary,
        )

        if player is None or player.text_channel_id is None:
            return
        channel = self.bot.get_channel(player.text_channel_id)
        if isinstance(channel, discord.abc.Messageable):
            with contextlib.suppress(discord.HTTPException):
                await channel.send(f":x: Could not play `{track_title}`: {summary}")

    @commands.Cog.listener()
    async def on_wavelink_inactive_player(self, player: TiminemPlayer) -> None:
        """Handle Wavelink's built-in inactive player timeout cleanly."""
        guild_id = player.guild.id if player.guild else "unknown"
        logger.info("Wavelink inactive player fired for guild %s; disconnecting.", guild_id)
        await player.cleanup_and_disconnect()
        self.bot.touch_activity()

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        """Disconnect after inactivity if the bot is left alone, or clean up if kicked."""
        if self.bot.user is not None and member.id == self.bot.user.id:
            if before.channel is not None and after.channel is None:
                # Bot was disconnected from voice externally; clean up any stale player timers.
                player = self._get_player(member.guild)
                if player is not None:
                    await player.cleanup_and_disconnect()
            return

        player = self._get_player(member.guild)
        if player is None or player.channel is None:
            return
        if before.channel != player.channel and after.channel != player.channel:
            return

        if not self._has_human_listeners(player):
            if not player.has_pending_inactivity_disconnect:
                self._schedule_idle_leave(player, reason="voice channel empty")
        elif player.playing or player.paused:
            player.cancel_inactivity_disconnect()

    # ------------------------------------------------------------------
    # Slash commands
    # ------------------------------------------------------------------

    @app_commands.command(name="ping", description="Replies with Pong and Lavalink latency.")
    async def ping(self, interaction: discord.Interaction) -> None:
        self.bot.touch_activity()
        ws_ms = round(self.bot.latency * 1000)
        await interaction.response.send_message(f"Pong! (`{ws_ms}ms`)")

    @app_commands.command(name="join", description="Joins your current voice channel.")
    async def join(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                ":x: This command can only be used inside a server.", ephemeral=True
            )
            return

        voice_channel = self._member_voice_channel(interaction)
        if voice_channel is None:
            await interaction.response.send_message(
                ":x: Join a voice channel first.", ephemeral=True
            )
            return

        player = await self._connect_or_move(interaction, voice_channel)
        if player is None:
            return

        if not player.playing:
            self._schedule_idle_leave(player, reason="joined idle")
        await interaction.response.send_message(f"Joined **{voice_channel.name}**.")

    @app_commands.command(
        name="leave", description="Leaves the voice channel and clears the queue."
    )
    async def leave(self, interaction: discord.Interaction) -> None:
        player = await self._require_guild_player(interaction)
        if player is None:
            return

        await player.cleanup_and_disconnect()
        await interaction.response.send_message("Left the voice channel.")

    @app_commands.command(name="play", description="Plays a song or playlist from YouTube.")
    @app_commands.describe(song="Search query, video URL, or playlist URL.")
    async def play(self, interaction: discord.Interaction, song: str) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                ":x: This command can only be used inside a server.", ephemeral=True
            )
            return

        voice_channel = self._member_voice_channel(interaction)
        if voice_channel is None:
            await interaction.response.send_message(
                ":x: Please join a voice channel before playing.", ephemeral=True
            )
            return

        if not wavelink.Pool.nodes:
            await interaction.response.send_message(
                ":x: Audio server is still starting up. Please try again in a few seconds.",
                ephemeral=True,
            )
            return

        player = await self._connect_or_move(interaction, voice_channel)
        if player is None:
            return

        await interaction.response.defer(thinking=True)

        custom = self.bot.custom_tracks.lookup(song)
        try:
            if custom is not None:
                identifier = self.bot.custom_tracks.resolve_identifier(custom)
                results = await wavelink.Pool.fetch_tracks(identifier)
                if isinstance(results, list):
                    for track in results:
                        track.extras = {"title_override": custom.title, "hide_uri": True}
            else:
                results = await wavelink.Playable.search(song, source=wavelink.TrackSource.YouTube)
        except Exception as exc:
            logger.exception("Track lookup failed for query %r", song)
            await interaction.followup.send(f":x: Failed to load `{song}`: `{exc}`")
            return

        if not results:
            await interaction.followup.send(
                ":x: No results found. Try a different search term or link."
            )
            return

        was_playing = player.playing or player.paused
        if isinstance(results, wavelink.Playlist):
            tracks = list(results.tracks)
            if not tracks:
                await interaction.followup.send(":x: That playlist appears to be empty.")
                return
            for track in tracks:
                player.queue.put(track)
            if not was_playing:
                first = player.queue.get()
                await player.play(first)
                summary = f"Playing playlist **{results.name}** (`{len(tracks)}` tracks)."
            else:
                summary = f"Added playlist **{results.name}** (`{len(tracks)}` tracks) to queue."
            await interaction.followup.send(summary)
            return

        track = results[0]
        dur = format_duration(track.length, is_stream=track.is_stream)
        title = track_display_title(track)
        uri = track_display_uri(track)
        link = f" ({uri})" if uri else ""

        if not was_playing:
            await player.play(track)
            await interaction.followup.send(
                f"Searched: `{song}`\n\nPlaying:\n`{title}`{link}\nDuration: `{dur}`"
            )
        else:
            player.queue.put(track)
            position = len(player.queue)
            await interaction.followup.send(
                f"Searched: `{song}`\n\nAdded to queue:\n`{title}`{link}\n"
                f"Duration: `{dur}`\n\nPosition **{position}** in queue."
            )

    async def _require_seekable_track(
        self, interaction: discord.Interaction, player: TiminemPlayer
    ) -> wavelink.Playable | None:
        """Ensure the player has an active, seekable track before seeking."""
        if player.current is None or (not player.playing and not player.paused):
            await interaction.response.send_message(
                ":x: Nothing is currently playing.", ephemeral=True
            )
            return None
        if player.current.is_stream or not getattr(player.current, "is_seekable", True):
            await interaction.response.send_message(
                ":x: This track does not support seeking.", ephemeral=True
            )
            return None
        return player.current

    async def _seek_relative(
        self, interaction: discord.Interaction, delta_seconds: int, *, verb: str
    ) -> None:
        player = await self._require_guild_player(interaction)
        if player is None:
            return
        track = await self._require_seekable_track(interaction, player)
        if track is None:
            return

        target_ms = compute_seek_position(
            player.position, delta_seconds, track_length_ms=track.length
        )
        await player.seek(target_ms)
        await interaction.response.send_message(
            f"{verb} **{abs(delta_seconds)}s** in `{track_display_title(track)}` "
            f"(`{format_duration(target_ms)}` / `{format_duration(track.length)}`)."
        )

    @app_commands.command(name="pause", description="Pauses the current song.")
    async def pause(self, interaction: discord.Interaction) -> None:
        player = await self._require_guild_player(interaction)
        if player is None:
            return
        if not player.playing:
            await interaction.response.send_message(
                ":x: Nothing is currently playing.", ephemeral=True
            )
            return
        if player.paused:
            await interaction.response.send_message("Already paused.", ephemeral=True)
            return
        await player.pause(True)
        await interaction.response.send_message("Paused playback.")

    @app_commands.command(name="unpause", description="Resumes the paused song.")
    async def unpause(self, interaction: discord.Interaction) -> None:
        player = await self._require_guild_player(interaction)
        if player is None:
            return
        if not player.paused:
            await interaction.response.send_message("Playback is not paused.", ephemeral=True)
            return
        await player.pause(False)
        await interaction.response.send_message("Resumed playback.")

    @app_commands.command(name="forward", description="Seeks forward in the current song.")
    @app_commands.describe(seconds="Seconds to seek forward (default: 10).")
    async def forward(
        self,
        interaction: discord.Interaction,
        seconds: app_commands.Range[int, 1, 3600] = 10,
    ) -> None:
        await self._seek_relative(interaction, seconds, verb="Fast-forwarded")

    @app_commands.command(name="rewind", description="Rewinds the current song.")
    @app_commands.describe(seconds="Seconds to rewind (default: 10).")
    async def rewind(
        self,
        interaction: discord.Interaction,
        seconds: app_commands.Range[int, 1, 3600] = 10,
    ) -> None:
        await self._seek_relative(interaction, -seconds, verb="Rewound")

    @app_commands.command(
        name="restart", description="Restarts the current song from the beginning."
    )
    async def restart(self, interaction: discord.Interaction) -> None:
        player = await self._require_guild_player(interaction)
        if player is None:
            return
        track = await self._require_seekable_track(interaction, player)
        if track is None:
            return

        await player.seek(0)
        await interaction.response.send_message(f"Restarted `{track_display_title(track)}`.")

    @app_commands.command(
        name="seek", description="Seeks to a specific timestamp in the current song."
    )
    @app_commands.describe(timestamp="Timestamp to jump to (e.g. 90, 1:30, or 1:02:05).")
    async def seek(self, interaction: discord.Interaction, timestamp: str) -> None:
        player = await self._require_guild_player(interaction)
        if player is None:
            return
        track = await self._require_seekable_track(interaction, player)
        if track is None:
            return

        try:
            target_ms = parse_timestamp_ms(timestamp)
        except ValueError as exc:
            await interaction.response.send_message(f":x: {exc}", ephemeral=True)
            return

        if track.length > 0 and target_ms > track.length:
            await interaction.response.send_message(
                f":x: Timestamp `{format_duration(target_ms)}` exceeds the track length "
                f"(`{format_duration(track.length)}`).",
                ephemeral=True,
            )
            return

        await player.seek(target_ms)
        await interaction.response.send_message(
            f"Seeked to `{format_duration(target_ms)}` / `{format_duration(track.length)}` "
            f"in `{track_display_title(track)}`."
        )

    @app_commands.command(name="skip", description="Skips the current song.")
    async def skip(self, interaction: discord.Interaction) -> None:
        player = await self._require_guild_player(interaction)
        if player is None:
            return
        if not player.playing and not player.paused:
            await interaction.response.send_message(
                ":x: Nothing is currently playing.", ephemeral=True
            )
            return

        current_title = track_display_title(player.current, fallback="Current track")
        await player.skip(force=True)
        await interaction.response.send_message(f"Skipped `{current_title}`.")

    @app_commands.command(name="skipto", description="Skips to a specified song position in queue.")
    @app_commands.describe(song_position="1-based position in the upcoming queue.")
    async def skipto(
        self, interaction: discord.Interaction, song_position: app_commands.Range[int, 1, 500]
    ) -> None:
        player = await self._require_guild_player(interaction)
        if player is None:
            return

        try:
            target = player.pop_skipto(song_position)
        except ValueError as exc:
            await interaction.response.send_message(f":x: {exc}", ephemeral=True)
            return

        await player.play(target, replace=True)
        await interaction.response.send_message(
            f"Skipped to position **{song_position}**: `{track_display_title(target)}`."
        )

    @app_commands.command(name="stop", description="Stops the current song and clears the queue.")
    async def stop(self, interaction: discord.Interaction) -> None:
        player = await self._require_guild_player(interaction)
        if player is None:
            return

        player.queue.clear()
        player.queue.mode = wavelink.QueueMode.normal
        await player.stop()
        self._schedule_idle_leave(player, reason="stopped")
        await interaction.response.send_message("Stopped playback and cleared the queue.")

    @app_commands.command(name="clear", description="Clears all upcoming songs from the queue.")
    async def clear(self, interaction: discord.Interaction) -> None:
        player = await self._require_guild_player(interaction)
        if player is None:
            return

        count = len(player.queue)
        player.queue.clear()
        await interaction.response.send_message(f"Cleared **{count}** song(s) from the queue.")

    @app_commands.command(name="queue", description="Displays the current song and queue.")
    async def queue_cmd(self, interaction: discord.Interaction) -> None:
        player = await self._require_guild_player(interaction, require_same_channel=False)
        if player is None:
            return

        embed, _, total_pages = build_queue_embed(player, page=1)
        if total_pages > 1:
            view = QueueView(player, page=1)
            await interaction.response.send_message(embed=embed, view=view)
            view.message = await interaction.original_response()
        else:
            await interaction.response.send_message(embed=embed)

    @app_commands.command(name="loop", description="Sets loop mode (song | queue | off).")
    @app_commands.describe(mode="Choose loop mode.")
    @app_commands.choices(
        mode=[
            app_commands.Choice(name="Song", value="song"),
            app_commands.Choice(name="Queue", value="queue"),
            app_commands.Choice(name="Off", value="off"),
        ]
    )
    async def loop_cmd(
        self, interaction: discord.Interaction, mode: app_commands.Choice[str]
    ) -> None:
        player = await self._require_guild_player(interaction)
        if player is None:
            return

        label = player.set_loop_mode(cast(Literal["off", "song", "queue"], mode.value))
        await interaction.response.send_message(f"Loop mode set to **{label}**.")

    @app_commands.command(name="shuffle", description="Shuffles the upcoming song queue.")
    async def shuffle(self, interaction: discord.Interaction) -> None:
        player = await self._require_guild_player(interaction)
        if player is None:
            return
        if len(player.queue) < 2:
            await interaction.response.send_message(
                ":x: Need at least 2 queued songs to shuffle.", ephemeral=True
            )
            return

        player.queue.shuffle()
        await interaction.response.send_message(
            f"Shuffled **{len(player.queue)}** queued songs."
        )

    @app_commands.command(
        name="move", description="Moves a song in the queue to a different position."
    )
    @app_commands.describe(
        current_position="Current 1-based position in the queue.",
        new_position="New 1-based position in the queue.",
    )
    async def move(
        self,
        interaction: discord.Interaction,
        current_position: app_commands.Range[int, 1, 500],
        new_position: app_commands.Range[int, 1, 500],
    ) -> None:
        player = await self._require_guild_player(interaction)
        if player is None:
            return

        try:
            moved = player.move_track(current_position, new_position)
        except ValueError as exc:
            await interaction.response.send_message(f":x: {exc}", ephemeral=True)
            return

        await interaction.response.send_message(
            f"Moved `{track_display_title(moved)}` from position **{current_position}** "
            f"to **{new_position}**."
        )

    @app_commands.command(name="swap", description="Swaps two songs in the queue.")
    @app_commands.describe(
        first_song="First song's 1-based position in the queue.",
        second_song="Second song's 1-based position in the queue.",
    )
    async def swap(
        self,
        interaction: discord.Interaction,
        first_song: app_commands.Range[int, 1, 500],
        second_song: app_commands.Range[int, 1, 500],
    ) -> None:
        player = await self._require_guild_player(interaction)
        if player is None:
            return

        try:
            first, second = player.swap_tracks(first_song, second_song)
        except ValueError as exc:
            await interaction.response.send_message(f":x: {exc}", ephemeral=True)
            return

        await interaction.response.send_message(
            f"Swapped **{first_song}** (`{track_display_title(first)}`) and "
            f"**{second_song}** (`{track_display_title(second)}`)."
        )

    @app_commands.command(name="remove", description="Removes a specified song from the queue.")
    @app_commands.describe(song_position="1-based position in the queue to remove.")
    async def remove(
        self, interaction: discord.Interaction, song_position: app_commands.Range[int, 1, 500]
    ) -> None:
        player = await self._require_guild_player(interaction)
        if player is None:
            return

        try:
            removed = player.remove_track(song_position)
        except ValueError as exc:
            await interaction.response.send_message(f":x: {exc}", ephemeral=True)
            return

        await interaction.response.send_message(
            f"Removed `{track_display_title(removed)}` from position **{song_position}**."
        )

    @app_commands.command(name="shutdown", description="Gracefully shuts down the bot instance.")
    @app_commands.default_permissions(manage_guild=True)
    async def shutdown(self, interaction: discord.Interaction) -> None:
        is_admin = isinstance(interaction.user, discord.Member) and (
            interaction.user.guild_permissions.manage_guild
        )
        is_owner = await self.bot.is_owner(interaction.user)
        if not is_admin and not is_owner:
            await interaction.response.send_message(
                ":x: Manage Server permission is required to shut down the bot.", ephemeral=True
            )
            return

        await interaction.response.send_message("Shutting down Timinem gracefully...")
        await self.bot.shutdown_gracefully()
