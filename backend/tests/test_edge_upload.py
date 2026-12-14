"""Optional TCP 4370 site upload: queue punches, upload when the link accepts them."""

from __future__ import annotations

import json
import socket
import struct
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from queue import Queue

from edge_agent.buffer import PunchBuffer
from edge_agent.sync import sync_once
from edge_agent.upload import next_delay
from edge_agent.zk import (
    CMD_ACK_OK,
    CMD_ATTLOG_RRQ,
    CMD_DATA,
    CMD_PREPARE_DATA,
    attlog_lines,
    build_packet,
    decode_zk_time,
    encode_attlog_record,
    encode_zk_time,
    pull_attlog_lines,
)

_USERTEMP = 9


def test_device_clock_round_trip_and_attlog_line() -> None:
    moment = datetime(2026, 12, 14, 9, 15, 0)
    assert decode_zk_time(encode_zk_time(moment)) == moment
    line = attlog_lines(encode_attlog_record("E100", moment, 0))
    assert line == ["E100\t2026-12-14 09:15:00\t0"]


def test_sixteen_byte_record_uses_the_numeric_pin() -> None:
    moment = datetime(2026, 12, 14, 9, 15, 0)
    raw = struct.pack("<I4sBB2sI", 100, encode_zk_time(moment), 1, 0, b"\x00\x00", 0)
    assert attlog_lines(raw) == ["100\t2026-12-14 09:15:00\t1"]


def test_current_terminal_is_read_through_the_buffer() -> None:
    record = encode_attlog_record("E100", datetime(2026, 12, 14, 9, 15, 0), 0)
    seen: list[int] = []
    body = struct.pack("<I", len(record)) + record
    port = _serve_terminal_talk(seen, lambda conn, command, reply_id: _inline_buffer(conn, command, reply_id, seen, body))
    lines = pull_attlog_lines("127.0.0.1", port, timeout=2)
    assert lines == ["E100\t2026-12-14 09:15:00\t0"]
    assert 1503 in seen
    assert CMD_ATTLOG_RRQ not in seen
    assert _USERTEMP not in seen


def test_large_buffer_is_read_in_chunks() -> None:
    record = encode_attlog_record("E100", datetime(2026, 12, 14, 9, 15, 0), 0)
    blob = struct.pack("<I", len(record)) + record
    seen: list[int] = []
    port = _serve_terminal_talk(seen, lambda conn, command, reply_id: _chunked_buffer(conn, command, reply_id, seen, blob))
    lines = pull_attlog_lines("127.0.0.1", port, timeout=2)
    assert lines == ["E100\t2026-12-14 09:15:00\t0"]
    assert 1504 in seen
    assert 1502 in seen
    assert CMD_ATTLOG_RRQ not in seen


def test_pull_reads_attendance_and_never_asks_for_a_template() -> None:
    seen: list[int] = []
    port = _serve_terminal(seen, encode_attlog_record("E100", datetime(2026, 12, 14, 9, 15, 0), 0))
    lines = pull_attlog_lines("127.0.0.1", port, timeout=2)
    assert lines == ["E100\t2026-12-14 09:15:00\t0"]
    assert CMD_ATTLOG_RRQ in seen
    assert _USERTEMP not in seen


def test_sync_keeps_the_punch_until_ingest_accepts_it(tmp_path) -> None:
    record = encode_attlog_record("E100", datetime(2026, 12, 14, 9, 15, 0), 0)
    port = _serve_terminal([], record)
    buffer = PunchBuffer(tmp_path / "punches.sqlite")
    now = datetime(2026, 12, 14, 4, 0, tzinfo=UTC)
    bodies: list[bytes] = []
    refused = {"value": True}

    def pull() -> list[str]:
        return pull_attlog_lines("127.0.0.1", port, timeout=2)

    def post(payload: str) -> bool:
        bodies.append(payload.encode("utf-8"))
        return not refused["value"]

    assert sync_once(buffer, pull, post, now) is False
    assert len(buffer.pending()) == 1
    refused["value"] = False
    assert sync_once(buffer, pull, post, now) is True
    assert buffer.pending() == []
    assert bodies == [b"E100\t2026-12-14 09:15:00\t0", b"E100\t2026-12-14 09:15:00\t0"]
    buffer.close()


def test_ingest_post_sends_the_attlog_line_and_a_bearer_token() -> None:
    received: Queue[bytes] = Queue()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            received.put(self.rfile.read(length))
            assert self.headers.get("Authorization") == "Bearer site-token"
            self.send_response(201)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        from edge_agent.upload import post_ingest

        url = f"http://127.0.0.1:{server.server_address[1]}/api/v1/punches/ingest"
        assert post_ingest(url, "site-token", "E100\t2026-12-14 09:15:00\t0", "gate-1") is True
    finally:
        server.shutdown()
    body = json.loads(received.get())
    assert body["source"] == "ZKTECO"
    assert body["device_identifier"] == "gate-1"
    assert body["raw_payload"] == "E100\t2026-12-14 09:15:00\t0"
    assert "template" not in body


def test_backoff_doubles_until_the_link_works_again() -> None:
    assert next_delay(1, failed=True) == 2
    assert next_delay(160, failed=True, cap=300) == 300
    assert next_delay(300, failed=False) == 1


def _inline_buffer(conn: socket.socket, command: int, reply_id: int, seen: list[int], body: bytes) -> bool:
    seen.append(command)
    if command == 1503:
        _send(conn, CMD_DATA, body, reply_id)
        return False
    _send(conn, CMD_ACK_OK, b"", reply_id)
    return command == 1001


def _chunked_buffer(conn: socket.socket, command: int, reply_id: int, seen: list[int], blob: bytes) -> bool:
    seen.append(command)
    if command == 1503:
        _send(conn, CMD_ACK_OK, bytes([1]) + struct.pack("<I", len(blob)), reply_id)
        return False
    if command == 1504:
        _send(conn, CMD_DATA, blob, reply_id)
        return False
    _send(conn, CMD_ACK_OK, b"", reply_id)
    return command == 1001


def _serve_terminal_talk(seen: list[int], respond) -> int:
    ready: Queue[int] = Queue()

    def run() -> None:
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        ready.put(listener.getsockname()[1])
        conn, _addr = listener.accept()
        try:
            conn.settimeout(2)
            while True:
                command, _session, reply_id, _payload = _read_command(conn)
                if respond(conn, command, reply_id):
                    return
        finally:
            conn.close()
            listener.close()

    threading.Thread(target=run, daemon=True).start()
    return ready.get(timeout=2)


def _serve_terminal(seen: list[int], record: bytes) -> int:
    ready: Queue[int] = Queue()

    def run() -> None:
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        ready.put(listener.getsockname()[1])
        conn, _addr = listener.accept()
        try:
            _talk(conn, seen, record)
        finally:
            conn.close()
            listener.close()

    threading.Thread(target=run, daemon=True).start()
    return ready.get(timeout=2)


def _talk(conn: socket.socket, seen: list[int], record: bytes) -> None:
    conn.settimeout(2)
    while True:
        command, _session, reply_id, _payload = _read_command(conn)
        seen.append(command)
        if command == CMD_ATTLOG_RRQ:
            _send(conn, CMD_PREPARE_DATA, struct.pack("<I", len(record)), reply_id)
            _send(conn, CMD_DATA, record, reply_id)
            _send(conn, CMD_ACK_OK, b"", reply_id)
            continue
        _send(conn, CMD_ACK_OK, b"", reply_id)
        if command == 1001:
            return


def _send(conn: socket.socket, command: int, data: bytes, reply_id: int) -> None:
    frame, _reply = build_packet(command, 7, reply_id, data)
    conn.sendall(frame)


def _read_command(conn: socket.socket) -> tuple[int, int, int, bytes]:
    header = _exact(conn, 8)
    _magic1, _magic2, length = struct.unpack("<HHI", header)
    body = _exact(conn, length)
    command, _check, session_id, reply_id = struct.unpack("<4H", body[:8])
    return command, session_id, reply_id, body[8:]


def _exact(conn: socket.socket, size: int) -> bytes:
    chunks = b""
    while len(chunks) < size:
        part = conn.recv(size - len(chunks))
        if not part:
            raise OSError("closed")
        chunks += part
    return chunks
