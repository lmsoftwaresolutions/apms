"""Upload queued ATTLOG lines to cloud ingest. Failures stay in the local queue."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from edge_agent.buffer import PunchBuffer

_SUCCESS = frozenset({200, 201})


def next_delay(previous: float, *, failed: bool, base: float = 1.0, cap: float = 300.0) -> float:
    """Q19: retry with exponential backoff after the upload link fails, then return to the base delay."""
    if not failed:
        return base
    grown = max(base, previous) * 2
    return cap if grown > cap else grown


def heartbeat_url(ingest_url: str) -> str:
    """The fleet heartbeat lives next to punch ingest."""
    marker = "/punches/ingest"
    if ingest_url.rstrip("/").endswith(marker):
        return ingest_url.rstrip("/")[: -len(marker)] + "/devices/heartbeat"
    return ingest_url.rstrip("/") + "/../devices/heartbeat"


def post_heartbeat(
    url: str,
    token: str,
    device_identifier: str,
    timeout: float = 10.0,
) -> bool:
    """Tell APMS this computer can still reach the terminal. A refusal does not drop punches."""
    body = json.dumps(
        {
            "device_identifier": device_identifier,
            "source": "EDGE",
            "device_time": datetime.now(UTC).isoformat(),
        }
    ).encode("utf-8")
    request = Request(
        url,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.status in _SUCCESS or response.status == 204
    except HTTPError as exc:
        return exc.code in _SUCCESS or exc.code == 204
    except URLError:
        return False


def post_ingest(
    ingest_url: str,
    token: str,
    payload: str,
    device_identifier: str | None,
    timeout: float = 10.0,
) -> bool:
    """POST one line to `/api/v1/punches/ingest`. True only when the cloud accepts it."""
    body = json.dumps(
        {
            "source": "ZKTECO",
            "device_identifier": device_identifier,
            "raw_payload": payload,
        }
    ).encode("utf-8")
    request = Request(
        ingest_url,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.status in _SUCCESS
    except HTTPError as exc:
        return exc.code in _SUCCESS
    except URLError:
        return False


def upload_pending(
    buffer: PunchBuffer,
    post: Callable[[str], bool],
    now: datetime,
) -> bool:
    """Mark each accepted row. Stop at the first refusal and leave that row queued."""
    for punch_id, payload in buffer.pending():
        if not post(payload):
            return False
        buffer.mark_uploaded(punch_id, now)
    return True
