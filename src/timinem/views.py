"""Discord UI embeds and paginated views for the music queue."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord

from timinem.queue_ops import format_duration, slice_page

if TYPE_CHECKING:
    from timinem.player import TiminemPlayer

TRACKS_PER_PAGE = 10


def build_queue_embed(player: TiminemPlayer, page: int = 1) -> tuple[discord.Embed, int, int]:
    """Build a paginated Discord embed summarizing the current track and upcoming queue."""
    upcoming = list(player.queue)
    page_items, current_page, total_pages = slice_page(upcoming, page, per_page=TRACKS_PER_PAGE)

    embed = discord.Embed(title="Music Queue", color=discord.Color.blurple())
    if player.current is not None:
        current_duration = format_duration(
            player.current.length, is_stream=player.current.is_stream
        )
        current_title = _display_title(player.current)
        if player.current.uri:
            now_playing = f"[{current_title}]({player.current.uri}) (`{current_duration}`)"
        else:
            now_playing = f"`{current_title}` (`{current_duration}`)"
        embed.add_field(name="Now Playing", value=now_playing, inline=False)
    else:
        embed.add_field(name="Now Playing", value="Nothing currently playing.", inline=False)

    if page_items:
        start_num = (current_page - 1) * TRACKS_PER_PAGE + 1
        lines = []
        for offset, track in enumerate(page_items):
            dur = format_duration(track.length, is_stream=track.is_stream)
            title = _display_title(track)
            if track.uri:
                lines.append(f"**{start_num + offset}.** [{title}]({track.uri}) (`{dur}`)")
            else:
                lines.append(f"**{start_num + offset}.** `{title}` (`{dur}`)")
        embed.add_field(name="Up Next", value="\n".join(lines)[:1024], inline=False)
    else:
        embed.add_field(name="Up Next", value="Queue is empty.", inline=False)

    total_ms = sum(t.length for t in upcoming if not t.is_stream and t.length)
    embed.set_footer(
        text=(
            f"Page {current_page}/{total_pages} | "
            f"{len(upcoming)} queued | "
            f"Total: {format_duration(total_ms)} | "
            f"Loop: {player.get_loop_label()}"
        )
    )
    return embed, current_page, total_pages


def _display_title(track: object) -> str:
    """Return any custom title override stored in Wavelink extras, else track.title."""
    extras = getattr(track, "extras", None)
    if extras is not None:
        override = getattr(extras, "title_override", None)
        if override:
            return str(override)
    return str(getattr(track, "title", "Unknown Track"))


class QueueView(discord.ui.View):
    """Interactive pagination buttons for /queue."""

    def __init__(self, player: TiminemPlayer, *, page: int = 1, timeout: float = 120.0) -> None:
        super().__init__(timeout=timeout)
        self.player = player
        self.page = page
        self.message: discord.InteractionMessage | None = None
        self._sync_buttons()

    def _sync_buttons(self) -> tuple[discord.Embed, int, int]:
        embed, current_page, total_pages = build_queue_embed(self.player, self.page)
        self.page = current_page
        self.prev_button.disabled = current_page <= 1
        self.next_button.disabled = current_page >= total_pages
        return embed, current_page, total_pages

    @discord.ui.button(label="Previous", style=discord.ButtonStyle.secondary)
    async def prev_button(
        self, interaction: discord.Interaction, _button: discord.ui.Button[QueueView]
    ) -> None:
        self.page = max(1, self.page - 1)
        embed, _, _ = self._sync_buttons()
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="Next", style=discord.ButtonStyle.secondary)
    async def next_button(
        self, interaction: discord.Interaction, _button: discord.ui.Button[QueueView]
    ) -> None:
        self.page += 1
        embed, _, _ = self._sync_buttons()
        await interaction.response.edit_message(embed=embed, view=self)

    async def on_timeout(self) -> None:
        for item in self.children:
            if isinstance(item, discord.ui.Button):
                item.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                return
