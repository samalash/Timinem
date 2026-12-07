"""Synchronous unit tests for paginated /queue embed formatting."""

from dataclasses import dataclass
from typing import Any, cast

from timinem.player import TiminemPlayer
from timinem.views import build_queue_embed


@dataclass
class _DummyTrack:
    title: str
    uri: str | None
    length: int
    is_stream: bool = False
    extras: Any = None


class _DummyPlayer:
    def __init__(self, current: _DummyTrack | None, queue: list[_DummyTrack]) -> None:
        self.current = current
        self.queue = queue

    def get_loop_label(self) -> str:
        return "OFF"


def test_build_queue_embed_renders_10_long_links_intact() -> None:
    tracks = [
        _DummyTrack(
            title=f"Artist {i} - Very Long Song Title [Official Music Video] (Deluxe Edition)",
            uri=f"https://www.youtube.com/watch?v=video{i:06d}",
            length=215_000,
        )
        for i in range(1, 26)
    ]
    current = _DummyTrack(
        title="Current Song [Official Audio]",
        uri="https://www.youtube.com/watch?v=current001",
        length=180_000,
    )
    player = cast(TiminemPlayer, _DummyPlayer(current=current, queue=tracks))

    embed, page, total_pages = build_queue_embed(player, page=1)

    assert (page, total_pages) == (1, 3)
    assert embed.description is not None
    assert len(embed.description) <= 4096
    for i in range(1, 11):
        assert f"**{i}.**" in embed.description
        assert f"https://www.youtube.com/watch?v=video{i:06d}" in embed.description

    # Brackets inside titles must be escaped so Discord markdown links stay valid.
    assert r"\[Official Music Video\]" in embed.description
    assert all(len(field.value or "") <= 1024 for field in embed.fields)
    assert embed.footer.text is not None
    assert "Page 1/3 | 25 queued" in embed.footer.text


def test_build_queue_embed_empty_queue() -> None:
    player = cast(TiminemPlayer, _DummyPlayer(current=None, queue=[]))

    embed, page, total_pages = build_queue_embed(player, page=1)

    assert (page, total_pages) == (1, 1)
    assert embed.description == "**Up Next**\nQueue is empty."
    assert len(embed.fields) == 1
    assert embed.fields[0].name == "Now Playing"
    assert embed.fields[0].value == "Nothing currently playing."


def test_build_queue_embed_prefers_title_override_and_hides_private_uri() -> None:
    custom_current = _DummyTrack(
        title="Unknown title",
        uri="https://private-bucket.s3.invalid/custom.mp3?X-Amz-Signature=secret",
        length=45_000,
        extras={"title_override": "Custom Track", "hide_uri": True},
    )
    custom_queued = _DummyTrack(
        title="Unknown title",
        uri="/opt/Lavalink/custom_tracks/intro.mp3",
        length=30_000,
        extras={"title_override": "Custom Intro", "hide_uri": True},
    )
    player = cast(TiminemPlayer, _DummyPlayer(current=custom_current, queue=[custom_queued]))

    embed, _, _ = build_queue_embed(player, page=1)

    assert embed.description is not None
    assert "`Custom Intro` (`00:30`)" in embed.description
    assert "/opt/Lavalink" not in embed.description
    assert embed.fields[0].value == "`Custom Track` (`00:45`)"
    assert "X-Amz-Signature" not in (embed.fields[0].value or "")
