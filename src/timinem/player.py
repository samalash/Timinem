"""Per-guild Wavelink player holding isolated queue, loop, and inactivity state."""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Awaitable, Callable
from typing import Literal

import wavelink

from timinem.queue_ops import move_item, remove_item, swap_items

LoopMode = Literal["off", "song", "queue"]


class TiminemPlayer(wavelink.Player):
    """Custom Wavelink player isolating all playback and timer state per Discord guild."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.autoplay = wavelink.AutoPlayMode.partial
        self.text_channel_id: int | None = None
        self.last_activity: float = time.monotonic()
        # Separate from wavelink.Player._inactivity_task so Wavelink's _inactivity_cancel()
        # does not cancel our empty-voice-channel disconnect timer on track starts.
        self._idle_disconnect_task: asyncio.Task[None] | None = None

    def mark_active(self) -> None:
        """Record recent guild playback or command activity and cancel any idle timer."""
        self.last_activity = time.monotonic()
        self.cancel_inactivity_disconnect()

    def schedule_inactivity_disconnect(
        self,
        timeout_seconds: float,
        on_timeout: Callable[[], Awaitable[None]],
    ) -> None:
        """Start or reset an asynchronous per-guild voice disconnect timer."""
        self.cancel_inactivity_disconnect()
        if timeout_seconds <= 0:
            return

        async def _runner() -> None:
            try:
                await asyncio.sleep(timeout_seconds)
                await on_timeout()
            except asyncio.CancelledError:
                return

        self._idle_disconnect_task = asyncio.create_task(_runner())

    @property
    def has_pending_inactivity_disconnect(self) -> bool:
        """Return True when a per-guild voice inactivity timer is currently armed."""
        return self._idle_disconnect_task is not None and not self._idle_disconnect_task.done()

    def cancel_inactivity_disconnect(self) -> None:
        """Cancel any pending per-guild voice disconnect timer."""
        try:
            current_task = asyncio.current_task()
        except RuntimeError:
            current_task = None

        if (
            self._idle_disconnect_task is not None
            and not self._idle_disconnect_task.done()
            and self._idle_disconnect_task is not current_task
        ):
            self._idle_disconnect_task.cancel()
        self._idle_disconnect_task = None

    def get_loop_label(self) -> str:
        """Return a human-readable label for the current Wavelink queue loop mode."""
        if self.queue.mode is wavelink.QueueMode.loop:
            return "SONG"
        if self.queue.mode is wavelink.QueueMode.loop_all:
            return "QUEUE"
        return "OFF"

    def set_loop_mode(self, mode: LoopMode) -> str:
        """Set the Wavelink queue loop mode from user selection."""
        mapping = {
            "off": wavelink.QueueMode.normal,
            "song": wavelink.QueueMode.loop,
            "queue": wavelink.QueueMode.loop_all,
        }
        self.queue.mode = mapping[mode]
        return self.get_loop_label()

    def _replace_queue_items(self, tracks: list[wavelink.Playable]) -> None:
        """Replace upcoming queue items in-place without clearing history or loop mode."""
        self.queue.clear()
        for track in tracks:
            self.queue.put(track)

    def move_track(self, src_1based: int, dst_1based: int) -> wavelink.Playable:
        """Move an upcoming track using 1-based queue positions."""
        updated, moved = move_item(list(self.queue), src_1based, dst_1based)
        self._replace_queue_items(updated)
        return moved

    def swap_tracks(
        self, first_1based: int, second_1based: int
    ) -> tuple[wavelink.Playable, wavelink.Playable]:
        """Swap two upcoming tracks using 1-based queue positions."""
        updated, first_track, second_track = swap_items(
            list(self.queue), first_1based, second_1based
        )
        self._replace_queue_items(updated)
        return first_track, second_track

    def remove_track(self, position_1based: int) -> wavelink.Playable:
        """Remove an upcoming track using a 1-based queue position."""
        updated, removed = remove_item(list(self.queue), position_1based)
        self._replace_queue_items(updated)
        return removed

    def pop_skipto(self, position_1based: int) -> wavelink.Playable:
        """Discard tracks before position_1based and return the target track."""
        tracks = list(self.queue)
        if not tracks:
            raise ValueError("The queue is currently empty.")
        if position_1based < 1 or position_1based > len(tracks):
            raise ValueError(f"Position must be between 1 and {len(tracks)}.")

        target = tracks[position_1based - 1]
        remaining = tracks[position_1based:]
        self._replace_queue_items(remaining)
        return target

    async def cleanup_and_disconnect(self) -> None:
        """Cancel timers, reset queue state, and disconnect cleanly from voice."""
        self.cancel_inactivity_disconnect()
        self.queue.reset()
        with contextlib.suppress(Exception):
            await self.disconnect()
