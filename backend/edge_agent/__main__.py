"""Run the optional site upload program.

Start this only for a TCP 4370 terminal that cannot reach APMS, or at a site
whose internet drops. Push terminals (ZKTeco ADMS, eTimeOffice) are unchanged
and do not need this process.
"""

from __future__ import annotations

import argparse
import time
from datetime import UTC, datetime
from pathlib import Path

from edge_agent.buffer import PunchBuffer
from edge_agent.sync import sync_once
from edge_agent.upload import next_delay, post_ingest
from edge_agent.zk import pull_attlog_lines


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Optional. Poll one TCP 4370 terminal that has no internet path, "
            "keep its punches locally, and upload them when this computer can reach APMS."
        )
    )
    parser.add_argument("--terminal-host", required=True)
    parser.add_argument("--terminal-port", type=int, default=4370)
    parser.add_argument("--comm-key", type=int, default=0)
    parser.add_argument("--ingest-url", required=True)
    parser.add_argument("--token", required=True)
    parser.add_argument("--device-id", default=None)
    parser.add_argument("--buffer", type=Path, default=Path("edge-punches.sqlite"))
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args(argv)

    buffer = PunchBuffer(args.buffer)

    def pull() -> list[str]:
        return pull_attlog_lines(args.terminal_host, args.terminal_port, args.comm_key)

    def post(payload: str) -> bool:
        return post_ingest(args.ingest_url, args.token, payload, args.device_id)

    delay = 1.0
    while True:
        uploaded = sync_once(buffer, pull, post, datetime.now(UTC))
        if args.once:
            return
        delay = next_delay(delay, failed=not uploaded)
        time.sleep(delay)


if __name__ == "__main__":
    main()
