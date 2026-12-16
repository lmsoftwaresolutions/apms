"""Write a systemd unit for the site computer that polls one offline terminal.

The token stays in /etc/apms-edge.env (APMS_EDGE_TOKEN). The unit does not contain it.
A trial on a physical eSSL or ZKTeco terminal is still a site task: this only installs the program.
"""

from __future__ import annotations


def systemd_unit(
    *,
    terminal_host: str,
    terminal_port: int,
    comm_key: int,
    ingest_url: str,
    device_id: str,
    buffer_path: str,
    python_bin: str,
) -> str:
    command = " ".join(
        [
            python_bin,
            "-m",
            "edge_agent",
            "run",
            "--terminal-host",
            terminal_host,
            "--terminal-port",
            str(terminal_port),
            "--comm-key",
            str(comm_key),
            "--ingest-url",
            ingest_url,
            "--device-id",
            device_id,
            "--buffer",
            buffer_path,
        ]
    )
    return "\n".join(
        [
            "[Unit]",
            "Description=APMS upload for a TCP 4370 terminal with no internet path",
            "After=network-online.target",
            "",
            "[Service]",
            "EnvironmentFile=/etc/apms-edge.env",
            f"ExecStart={command}",
            "Restart=always",
            "RestartSec=5",
            "",
            "[Install]",
            "WantedBy=multi-user.target",
            "",
        ]
    )
