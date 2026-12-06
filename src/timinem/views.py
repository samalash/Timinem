"""Discord UI embeds and paginated views for the music queue."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord

from timinem.queue_ops import format_duration, slice_page

if TYPE_CHECKING:
    from timinem.player import TiminemPlayer

TRACKS_PER_PAGE = 10
MAX_DESCRIPTION_CHARS = 4000
MAX_TITLE_CHARS = 70


def _format_track_title(raw_title: str, max_len: int = MAX_TITLE_CHARS) -> str:
    """Normalize whitespace, truncate long titles, and escape markdown brackets."""
    collapsed = " ".join(raw_title.split())
    if len(collapsed) > max_len:
        collapsed = f"{collapsed[: max_len - 1].rstrip()}…"
    return collapsed.replace("[", "\\[").replace("]", "\\]")


def _join_lines_within_limit(lines: list[str], limit: int = MAX_DESCRIPTION_CHARS) -> str:
    """Join lines without ever slicing mid-line or mid-markdown link."""
    kept: list[str] = []
    total = 0
    for line in lines:
        sep = 1 if kept else 0
        if total + sep + len(line) > limit:
            break
        kept.append(line)
        total += sep + len(line)
    return "\n".join(kept)


def _format_track_line(track: object, *, index_1based: int | None = None) -> str:
    """Format a track as a single Discord markdown line with optional 1-based numbering."""
    length = getattr(track, "length", None)
    is_stream = bool(getattr(track, "is_stream", False))
    dur = format_duration(length, is_stream=is_stream)
    title = _format_track_title(_display_title(track))
    uri = getattr(track, "uri", None)

    prefix = f"**{index_1based}.** " if index_1based is not None else ""
    if uri:
        return f"{prefix}[{title}]({uri}) (`{dur}`)"
    return f"{prefix}`{title}` (`{dur}`)"


def build_queue_embed(player: TiminemPlayer, page: int = 1) -> tuple[discord.Embed, int, int]:
    """Build a paginated Discord embed summarizing the current track and upcoming queue."""
    upcoming = list(player.queue)
    page_items, current_page, total_pages = slice_page(upcoming, page, per_page=TRACKS_PER_PAGE)

    if page_items:
        start_num = (current_page - 1) * TRACKS_PER_PAGE + 1
        lines = [
            _format_track_line(track, index_1based=start_num + offset)
            for offset, track in enumerate(page_items)
        ]
        description = _join_lines_within_limit(["**Up Next**", *lines], limit=MAX_DESCRIPTION_CHARS)
    else:
        description = "**Up Next**\nQueue is empty."

    embed = discord.Embed(
        title="Music Queue",
        description=description,
        color=discord.Color.blurple(),
    )

    if player.current is not None:
        now_playing = _format_track_line(player.current)
        embed.add_field(name="Now Playing", value=now_playing[:1024], inline=False)
    else:
        embed.add_field(name="Now Playing", value="Nothing currently playing.", inline=False)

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
