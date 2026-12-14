"""One pass: read the terminal if it answers, then upload whatever is still queued."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from edge_agent.buffer import PunchBuffer
from edge_agent.upload import upload_pending


def sync_once(
    buffer: PunchBuffer,
    pull: Callable[[], list[str]],
    post: Callable[[str], bool],
    now: datetime,
) -> bool:
    """Return True when every queued line was accepted.

    A terminal that does not answer is skipped. Punches already on this computer
    are still offered to the cloud. Unsent punches are never deleted.
    """
    try:
        for line in pull():
            buffer.remember(line)
    except OSError:
        pass
    buffer.sweep(now)
    return upload_pending(buffer, post, now)
