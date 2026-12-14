"""Pull attendance text from a terminal listening on TCP 4370.

CAP-02 / Q19. This speaks the ZKTeco pull protocol used by eSSL and other LAN
terminals. It never sends a template, user-photo, or fingerprint command.
The lines it returns are the same ATTLOG text the cloud ZKTeco adapter already
parses. Device clock text is left as the terminal stored it.
"""

from __future__ import annotations

import socket
import struct
from datetime import datetime

USHRT_MAX = 65535
TCP_MAGIC_1 = 20560
TCP_MAGIC_2 = 32130
MAX_PACKET = 1_048_576

CMD_ATTLOG_RRQ = 13
CMD_CONNECT = 1000
CMD_EXIT = 1001
CMD_ENABLEDEVICE = 1002
CMD_DISABLEDEVICE = 1003
CMD_AUTH = 1102
CMD_PREPARE_BUFFER = 1503
CMD_READ_BUFFER = 1504
CMD_FREE_DATA = 1502
CMD_PREPARE_DATA = 1500
CMD_DATA = 1501
CMD_ACK_OK = 2000
CMD_ACK_ERROR = 2001
CMD_ACK_UNAUTH = 2005

# Template, fingerprint image, and user-photo commands. The edge program must not send these.
_TEMPLATE_COMMANDS = frozenset({9, 10, 19, 88, 110, 134, 1009, 1012})


class TerminalError(OSError):
    """The terminal closed the conversation or answered with an unexpected packet."""


def checksum(payload: bytes) -> int:
    """Packet checksum used by the TCP 4370 command header."""
    total = 0
    remaining = payload
    while len(remaining) > 1:
        total += remaining[0] + (remaining[1] << 8)
        if total > USHRT_MAX:
            total -= USHRT_MAX
        remaining = remaining[2:]
    if remaining:
        total += remaining[0]
    while total > USHRT_MAX:
        total -= USHRT_MAX
    total = ~total
    while total < 0:
        total += USHRT_MAX
    return total


def build_packet(command: int, session_id: int, reply_id: int, data: bytes = b"") -> tuple[bytes, int]:
    """Return one TCP frame and the reply id stored in that frame."""
    if command in _TEMPLATE_COMMANDS:
        raise TerminalError("The edge program does not read biometric templates.")
    bare = struct.pack("<4H", command, 0, session_id, reply_id) + data
    check = checksum(bare)
    reply_id += 1
    if reply_id >= USHRT_MAX:
        reply_id -= USHRT_MAX
    body = struct.pack("<4H", command, check, session_id, reply_id) + data
    frame = struct.pack("<HHI", TCP_MAGIC_1, TCP_MAGIC_2, len(body)) + body
    return frame, reply_id


def parse_command(body: bytes) -> tuple[int, int, int, bytes]:
    if len(body) < 8:
        raise TerminalError("ZKTeco command header is short.")
    command, _check, session_id, reply_id = struct.unpack("<4H", body[:8])
    return command, session_id, reply_id, body[8:]


def make_commkey(key: int, session_id: int, ticks: int = 50) -> bytes:
    """Scramble a terminal password the way the 4370 auth command expects."""
    folded = 0
    for bit in range(32):
        folded = (folded << 1) | ((key >> bit) & 1)
    folded = (folded + session_id) & 0xFFFFFFFF
    raw = folded.to_bytes(4, "little")
    mixed = bytes(
        (
            raw[0] ^ ord("Z"),
            raw[1] ^ ord("K"),
            raw[2] ^ ord("S"),
            raw[3] ^ ord("O"),
        )
    )
    swapped = mixed[2:4] + mixed[0:2]
    mask = ticks & 0xFF
    return bytes((swapped[0] ^ mask, swapped[1] ^ mask, mask, swapped[3] ^ mask))


def encode_zk_time(moment: datetime) -> bytes:
    value = moment.second
    value += moment.minute * 60
    value += moment.hour * 60 * 60
    value += (moment.day - 1) * 24 * 60 * 60
    value += (moment.month - 1) * 31 * 24 * 60 * 60
    value += (moment.year - 2000) * 12 * 31 * 24 * 60 * 60
    return struct.pack("<I", value)


def decode_zk_time(raw: bytes) -> datetime:
    value = struct.unpack("<I", raw)[0]
    second = value % 60
    value //= 60
    minute = value % 60
    value //= 60
    hour = value % 24
    value //= 24
    day = value % 31 + 1
    value //= 31
    month = value % 12 + 1
    value //= 12
    year = value + 2000
    return datetime(year, month, day, hour, minute, second)


def encode_attlog_record(pin: str, moment: datetime, status: int) -> bytes:
    pin_bytes = pin.encode("ascii")[:24]
    return struct.pack("<H24sB4sB8s", 1, pin_bytes, status, encode_zk_time(moment), 0, b"")


def attlog_lines(records: bytes) -> list[str]:
    """Turn pulled attendance records into PIN, local time, and status lines."""
    if not records:
        return []
    size = _record_size(len(records))
    lines: list[str] = []
    for offset in range(0, len(records) - size + 1, size):
        line = _one_line(records[offset : offset + size], size)
        if line is not None:
            lines.append(line)
    return lines


def _record_size(length: int) -> int:
    if length % 40 == 0:
        return 40
    if length % 16 == 0:
        return 16
    if length % 8 == 0:
        return 8
    raise TerminalError("Attendance record size is not 8, 16, or 40 bytes.")


def _one_line(record: bytes, size: int) -> str | None:
    if size == 40:
        _uid, user_id, status, timestamp, _punch, _space = struct.unpack("<H24sB4sB8s", record)
        pin = user_id.split(b"\x00", 1)[0].decode("ascii", errors="ignore").strip()
    elif size == 16:
        user_id, timestamp, status, _punch, _reserved, _work = struct.unpack("<I4sBB2sI", record)
        pin = str(user_id)
    else:
        user_id, status, timestamp, _punch = struct.unpack("<HB4sB", record)
        pin = str(user_id)
    blank_clock = timestamp == b"\x00\x00\x00\x00" and pin.strip("0") == ""
    if not pin or blank_clock:
        return None
    moment = decode_zk_time(timestamp)
    return f"{pin}\t{moment.strftime('%Y-%m-%d %H:%M:%S')}\t{status}"


class _Link:
    def __init__(self, sock: socket.socket) -> None:
        self._sock = sock
        self._buffer = b""
        self.session_id = 0
        self.reply_id = USHRT_MAX - 1

    def request(self, command: int, data: bytes = b"") -> tuple[int, bytes]:
        frame, _sent_reply = build_packet(command, self.session_id, self.reply_id, data)
        self._sock.sendall(frame)
        return self.read_frame()

    def read_frame(self) -> tuple[int, bytes]:
        header = self._read_exact(8)
        magic1, magic2, length = struct.unpack("<HHI", header)
        if magic1 != TCP_MAGIC_1 or magic2 != TCP_MAGIC_2:
            raise TerminalError("The terminal did not answer with a TCP 4370 packet.")
        if length < 8 or length > MAX_PACKET:
            raise TerminalError("The terminal packet length is not usable.")
        command, session_id, reply_id, payload = parse_command(self._read_exact(length))
        self.session_id = session_id
        self.reply_id = reply_id
        return command, payload

    def _read_exact(self, size: int) -> bytes:
        while len(self._buffer) < size:
            chunk = self._sock.recv(max(size - len(self._buffer), 4096))
            if not chunk:
                raise TerminalError("The terminal closed the connection.")
            self._buffer += chunk
        taken = self._buffer[:size]
        self._buffer = self._buffer[size:]
        return taken


def pull_attlog_lines(
    host: str,
    port: int = 4370,
    comm_key: int = 0,
    timeout: float = 5.0,
) -> list[str]:
    """Connect, read attendance records, and leave the terminal unlocked.

    Logs stay on the terminal. A later poll of the same records is safe because
    the site queue and the cloud envelope hash both ignore a repeat.
    """
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        link = _Link(sock)
        _connect(link, comm_key)
        try:
            code, _payload = link.request(CMD_DISABLEDEVICE)
            if code != CMD_ACK_OK:
                raise TerminalError("The terminal did not pause for a log read.")
            return _read_attlog(link)
        finally:
            _finish(link)


def _connect(link: _Link, comm_key: int) -> None:
    code, _payload = link.request(CMD_CONNECT)
    if code == CMD_ACK_UNAUTH:
        if comm_key == 0:
            raise TerminalError("The terminal asked for a password and none was configured.")
        code, _payload = link.request(CMD_AUTH, make_commkey(comm_key, link.session_id))
    if code != CMD_ACK_OK:
        raise TerminalError("The terminal refused the connection.")


def _read_attlog(link: _Link) -> list[str]:
    buffered = _read_buffered_attlog(link)
    if buffered is not None:
        return buffered
    return _read_direct_attlog(link)


def _read_buffered_attlog(link: _Link) -> list[str] | None:
    """Current terminals prepare a buffer, then the site computer reads it in chunks."""
    code, payload = link.request(
        CMD_PREPARE_BUFFER,
        struct.pack("<bhii", 1, CMD_ATTLOG_RRQ, 0, 0),
    )
    if code == CMD_DATA and payload:
        return attlog_lines(_attendance_body(payload))
    if code != CMD_ACK_OK or len(payload) < 5:
        return None
    size = struct.unpack_from("<I", payload, 1)[0]
    if size <= 0 or size > MAX_PACKET:
        return None
    blob = bytearray()
    start = 0
    while start < size:
        want = min(0xFFC0, size - start)
        chunk_code, chunk = link.request(CMD_READ_BUFFER, struct.pack("<ii", start, want))
        piece = _chunk_payload(link, chunk_code, chunk, want)
        if not piece:
            raise TerminalError("The terminal stopped sending attendance records.")
        blob += piece
        start += len(piece)
    try:
        link.request(CMD_FREE_DATA)
    except OSError:
        pass
    return attlog_lines(_attendance_body(bytes(blob)))


def _chunk_payload(link: _Link, code: int, payload: bytes, want: int) -> bytes:
    if code == CMD_DATA:
        return payload[:want]
    if code == CMD_ACK_OK and payload:
        return payload[:want]
    if code != CMD_PREPARE_DATA or len(payload) < 4:
        return b""
    size = struct.unpack("<I", payload[:4])[0]
    blob = b""
    while len(blob) < size:
        data_code, data = link.read_frame()
        if data_code != CMD_DATA:
            return b""
        blob += data
    return blob[:size][:want]


def _attendance_body(blob: bytes) -> bytes:
    if len(blob) < 4:
        return blob
    declared = struct.unpack_from("<I", blob, 0)[0]
    rest = blob[4:]
    if declared == len(rest):
        return rest
    return blob


def _read_direct_attlog(link: _Link) -> list[str]:
    code, payload = link.request(CMD_ATTLOG_RRQ)
    if code == CMD_PREPARE_DATA:
        if len(payload) < 4:
            raise TerminalError("The terminal omitted the attendance size.")
        size = struct.unpack("<I", payload[:4])[0]
        if size > MAX_PACKET:
            raise TerminalError("The attendance download is larger than one read allows.")
        blob = b""
        while len(blob) < size:
            data_code, data = link.read_frame()
            if data_code != CMD_DATA:
                raise TerminalError("The terminal stopped sending attendance records.")
            blob += data
        ack, _rest = link.read_frame()
        if ack != CMD_ACK_OK:
            raise TerminalError("The terminal did not finish the attendance download.")
        return attlog_lines(blob[:size])
    if code == CMD_DATA:
        return attlog_lines(payload)
    if code == CMD_ACK_OK:
        return attlog_lines(payload)
    raise TerminalError("The terminal did not return attendance records.")


def _finish(link: _Link) -> None:
    try:
        link.request(CMD_ENABLEDEVICE)
    except OSError:
        pass
    try:
        link.request(CMD_EXIT)
    except OSError:
        pass
