"""
Stall alarm for the server's main thread (the asyncio event loop).

The backend is one process on Render's free plan (0.1 of a CPU). Every request is answered on
one thread, so anything that computes for a while without awaiting (building analytics for
every student, drawing a PDF) makes *every other* request wait until it finishes.

This task asks to be woken every second and measures how late it actually woke. Waking late by
more than WARN_MS means something blocked the thread for about that long, and it is logged with
a WARNING, so Render's logs show real stalls from production instead of guesses.
It reads nothing from the database and costs a few microseconds a second.
"""
from __future__ import annotations

import asyncio
import logging
import time

logger = logging.getLogger(__name__)

INTERVAL_S = 1.0
WARN_MS = 250  # small CPU slices on a shared host add jitter of their own; below this is noise

_stats = {"stalls": 0, "worst_ms": 0, "since": time.time()}


async def _watch() -> None:
    loop = asyncio.get_running_loop()
    while True:
        started = loop.time()
        await asyncio.sleep(INTERVAL_S)
        late_ms = (loop.time() - started - INTERVAL_S) * 1000
        if late_ms >= WARN_MS:
            _stats["stalls"] += 1
            _stats["worst_ms"] = max(_stats["worst_ms"], round(late_ms))
            logger.warning("Server was blocked for ~%d ms (stall #%d since start, worst %d ms)",
                           late_ms, _stats["stalls"], _stats["worst_ms"])


def start() -> asyncio.Task:
    return asyncio.get_running_loop().create_task(_watch(), name="loop_monitor")


async def stop(task: asyncio.Task | None) -> None:
    if task is None:
        return
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


def snapshot() -> dict:
    """Stalls seen since this process started."""
    return {**_stats, "uptime_s": round(time.time() - _stats["since"])}
