"""最小 WebSocket 伺服器端（RFC 6455 + permessage-deflate），只用標準函式庫。"""
from __future__ import annotations

import base64
import hashlib
import struct
import threading
import time
import zlib
from typing import Any

_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_TAIL = b"\x00\x00\xff\xff"
OP_TEXT, OP_CLOSE, OP_PING, OP_PONG = 0x1, 0x8, 0x9, 0xA


class WebSocketClosed(Exception):
    """對方關閉、逾時或違反協定；呼叫端只需結束連線。"""


def handshake_headers(headers: Any) -> dict[str, str] | None:
    """驗證升級請求並回傳 101 要帶的標頭；不是合法請求時回傳 None。"""
    key = str(headers.get("Sec-WebSocket-Key", "")).strip()
    upgrade_ok = str(headers.get("Upgrade", "")).lower() == "websocket"
    if not key or not upgrade_ok or headers.get("Sec-WebSocket-Version") != "13":
        return None
    accept = base64.b64encode(hashlib.sha1((key + _GUID).encode("latin-1", "replace")).digest()).decode()
    out = {"Upgrade": "websocket", "Connection": "Upgrade", "Sec-WebSocket-Accept": accept}
    if "permessage-deflate" in str(headers.get("Sec-WebSocket-Extensions", "")):
        out["Sec-WebSocket-Extensions"] = "permessage-deflate; client_no_context_takeover"
    return out


class WebSocketConnection:
    """一個執行緒讀、另一個執行緒寫；寫入有鎖，所以回 pong 不會插進別的訊框。"""

    def __init__(self, rfile: Any, sock: Any, deflate: bool, max_frames_per_5s: int, max_message: int = 4096) -> None:
        self._rfile = rfile
        self._sock = sock
        self._max = max_message
        self._max_frames = max_frames_per_5s
        self._window_start, self._window_frames = time.monotonic(), 0
        self._send_lock = threading.Lock()
        # 伺服器端保留壓縮上下文：相鄰兩份狀態幾乎相同，只需送出差異
        self._deflate = zlib.compressobj(4, zlib.DEFLATED, -15) if deflate else None

    def _send_frame(self, opcode: int, payload: bytes, rsv1: bool = False) -> None:
        head = bytes([0x80 | (0x40 if rsv1 else 0) | opcode])
        n = len(payload)
        if n < 126:
            head += bytes([n])
        elif n < 65536:
            head += b"\x7e" + struct.pack("!H", n)
        else:
            head += b"\x7f" + struct.pack("!Q", n)
        try:
            self._sock.sendall(head + payload)
        except (OSError, ValueError) as exc:
            raise WebSocketClosed from exc

    def send_text(self, data: bytes) -> None:
        with self._send_lock:
            if self._deflate is None:
                self._send_frame(OP_TEXT, data)
                return
            body = self._deflate.compress(data) + self._deflate.flush(zlib.Z_SYNC_FLUSH)
            self._send_frame(OP_TEXT, body[:-4], rsv1=True)

    def close(self, code: int = 1000) -> None:
        try:
            with self._send_lock:
                self._send_frame(OP_CLOSE, struct.pack("!H", code))
        except WebSocketClosed:
            pass

    def _read(self, n: int) -> bytes:
        try:
            data = self._rfile.read(n) if n else b""
        except (OSError, ValueError) as exc:
            raise WebSocketClosed from exc
        if len(data) != n:
            raise WebSocketClosed
        return data

    def recv_text(self) -> bytes:
        """讀下一則文字訊息；ping/pong 就地處理。瀏覽器不會切割小訊息，所以不支援分段。"""
        while True:
            b0, b1 = self._read(2)
            now = time.monotonic()
            if now - self._window_start > 5.0:
                self._window_start, self._window_frames = now, 0
            self._window_frames += 1  # ping 也計入，否則可以用它繞過限制
            if self._window_frames > self._max_frames or b0 & 0x30:
                raise WebSocketClosed
            opcode, n = b0 & 0x0F, b1 & 0x7F
            if n == 126:
                n = struct.unpack("!H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack("!Q", self._read(8))[0]
            if not (b0 & 0x80) or not (b1 & 0x80) or n > (125 if opcode & 0x8 else self._max):
                raise WebSocketClosed
            mask = self._read(4)
            raw = self._read(n)
            data = bytes(c ^ mask[i & 3] for i, c in enumerate(raw))
            if opcode == OP_PING:
                with self._send_lock:
                    self._send_frame(OP_PONG, data)
                continue
            if opcode == OP_PONG:
                continue
            if opcode != OP_TEXT:
                raise WebSocketClosed
            if b0 & 0x40:
                if self._deflate is None:
                    raise WebSocketClosed
                try:
                    inflater = zlib.decompressobj(-15)
                    data = inflater.decompress(data + _TAIL, self._max)
                except zlib.error as exc:
                    raise WebSocketClosed from exc
                if inflater.unconsumed_tail:
                    raise WebSocketClosed
            return data
