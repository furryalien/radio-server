"""A Morse message, sent once or repeated as a beacon (ADR 0194).

Policy only: when to send, when to skip and what to report. What a radio is, and how it is keyed, is
injected by the app. Everything runs on the event loop.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager

from .audio import CANONICAL_FORMAT, AudioFrame
from .services.cw import MESSAGE_MORSE, CwId, cw_timeline

logger = logging.getLogger(__name__)

#: How long a repeat waits for the channel before giving that turn up.
MAX_WAIT_S = 600.0
#: How long the channel must stay quiet first.
CLEAR_S = 2.0
_POLL_S = 0.25
#: Audio is handed over in steps of this, kept this far ahead of real time.
_STEP_S = 0.1


class MorseError(RuntimeError):
    """The message cannot be sent now; the text says why."""


def compose_message(
    text: str, callsign: str, *, wpm: float, tone_hz: float, limit_s: float
) -> tuple[str, AudioFrame]:
    """The text that will go out, callsign included, and its audio. ``ValueError`` if it cannot."""
    callsign = callsign.upper()
    text = " ".join(text.upper().split())
    if not text:
        raise ValueError("the message is empty")
    unknown = sorted({c for c in text if c != " " and c not in MESSAGE_MORSE})
    if unknown:
        raise ValueError(f"no Morse code for {' '.join(unknown)}")
    if not any(w == callsign or w.startswith(callsign + "/") for w in text.split(" ")):
        text = f"{text} DE {callsign}"
    seconds = sum(ms for _, ms in cw_timeline(text, wpm, MESSAGE_MORSE)) / 1000
    if seconds > limit_s:
        raise ValueError(f"the message takes {seconds:.0f} s to send; the limit is {limit_s:.0f} s")
    return text, CwId(wpm=wpm, tone_hz=tone_hz, table=MESSAGE_MORSE).encode(text)


class Beacon:
    """At most one message at a time: being sent, or waiting for its next turn."""

    def __init__(
        self,
        *,
        key: Callable[[AudioFrame], Awaitable[None]],
        channel: Callable[[], object],
        in_use: Callable[[], bool],
        scanning: Callable[[], bool],
        hearing: Callable[[], AbstractAsyncContextManager[Callable[[], bool]]],
        on_change: Callable[[dict], None],
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._key = key
        self._channel = channel
        self._in_use = in_use
        self._scanning = scanning
        self._hearing = hearing
        self._on_change = on_change
        self._sleep = sleep
        self._monotonic = monotonic
        self._clock = clock
        self._task: asyncio.Task | None = None
        self._state: dict = {
            "phase": "idle",
            "text": None,
            "every_hours": None,
            "wait_for_clear": True,
            "next_at": None,
            "last_sent_at": None,
            "problem": None,
        }

    def state(self) -> dict:
        return dict(self._state)

    def _set(self, **changes) -> None:
        self._state.update(changes)
        self._on_change(self.state())

    async def start(
        self, text: str, frame: AudioFrame, *, every_s: float | None, wait_for_clear: bool
    ) -> None:
        """Send now. Returns once sent (or stopped); a failure is raised and nothing will repeat."""
        if self._task is not None:
            raise MorseError("a message or beacon is already running; stop it first")
        if self._scanning():
            raise MorseError("stop the scan first")
        if self._in_use():
            raise MorseError("someone is transmitting; try again when they finish")
        channel = self._channel()
        started = self._monotonic()
        task = self._task = asyncio.create_task(self._send(text, frame))
        self._set(
            phase="sending", text=text, every_hours=every_s and every_s / 3600,
            wait_for_clear=wait_for_clear, next_at=None, problem=None,
        )
        try:
            # `wait`, so that Stop cancelling the message is not mistaken for this call being cancelled.
            await asyncio.wait({task})
        except asyncio.CancelledError:
            await self.stop()
            raise
        if task.cancelled() or self._task is not task:
            return
        self._task = None
        if task.exception() is not None:
            self._set(phase="failed", every_hours=None, problem=str(task.exception()))
            raise task.exception()
        if every_s is not None:
            self._task = asyncio.create_task(
                self._repeat(text, frame, every_s, started, channel, wait_for_clear)
            )

    async def stop(self) -> None:
        """End a message mid-air, or a beacon between turns. Harmless when nothing is running."""
        task, self._task = self._task, None
        if task is None:
            return
        task.cancel()
        # Before the wait, so that a `start` this wakes already reads as stopped.
        self._set(phase="stopped", every_hours=None, next_at=None, problem=None)
        await asyncio.wait({task})

    async def play(self, feed: Callable[[bytes], None], pcm: bytes) -> None:
        """Hand audio over at the speed it plays, so that it can be cut short."""
        step = int(CANONICAL_FORMAT.rate * _STEP_S) * CANONICAL_FORMAT.frame_bytes
        start = None
        for n, at in enumerate(range(0, len(pcm), step)):
            feed(pcm[at : at + step])
            # From after the first step: that one includes the key-up.
            start = self._monotonic() if start is None else start
            await self._sleep(max(0.0, start + n * _STEP_S - self._monotonic()))

    async def _send(self, text: str, frame: AudioFrame) -> None:
        await self._key(frame)
        self._set(phase="sent", text=text, last_sent_at=self._clock(), problem=None)

    async def _repeat(
        self, text: str, frame: AudioFrame, every_s: float, last: float, channel: object, wait: bool
    ) -> None:
        while True:
            last += every_s
            delay = max(0.0, last - self._monotonic())
            self._set(phase="scheduled", next_at=self._clock() + delay)
            await self._sleep(delay)
            try:
                problem = await self._turn(text, frame, channel, wait)
                phase = "skipped"
            except Exception as exc:
                logger.warning("beacon: could not send: %s", exc)
                problem, phase = str(exc) or type(exc).__name__, "failed"
            if problem:
                self._set(phase=phase, problem=problem)

    async def _turn(
        self, text: str, frame: AudioFrame, channel: object, wait: bool
    ) -> str | None:
        """One repeat. Returns why it was skipped, or ``None`` if it was sent."""
        self._set(phase="waiting", next_at=None)
        give_up = self._monotonic() + MAX_WAIT_S
        async with self._hearing() if wait else contextlib.nullcontext(lambda: False) as busy:
            quiet_since = None
            while True:
                if self._scanning():
                    return "the radio was scanning"
                if self._channel() != channel:
                    return "the radio is on another channel than the one the beacon was started on"
                now = self._monotonic()
                if self._in_use() or busy():
                    quiet_since = None
                elif quiet_since is None:
                    quiet_since = now
                if quiet_since is not None and (not wait or now - quiet_since >= CLEAR_S):
                    break
                if now >= give_up:
                    return "the channel stayed busy for ten minutes"
                await self._sleep(_POLL_S)
        self._set(phase="sending")
        await self._send(text, frame)
        return None
