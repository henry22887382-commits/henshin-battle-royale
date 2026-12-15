"""/api/ws：握手、推送、障礙物省略、操作、慢速連線保護與濫用防護。"""
from __future__ import annotations

import json
import os
import socket
import struct
import threading
import time
import zlib

import server

ROOM = "WSTEST"


class Client:
    def __init__(self, port: int, deflate: bool = True, query: str = "", origin: str = "") -> None:
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=10)
        self.f = self.sock.makefile("rb")
        lines = [
            f"GET /api/ws?room={ROOM}{query} HTTP/1.1", f"Host: 127.0.0.1:{port}", "Connection: Upgrade",
            "Upgrade: websocket", "Sec-WebSocket-Version: 13", "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==",
        ]
        if deflate:
            lines.append("Sec-WebSocket-Extensions: permessage-deflate; client_max_window_bits")
        if origin:
            lines.append(f"Origin: {origin}")
        self.sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
        self.status = int(self.f.readline().split()[1])
        self.headers = {}
        while (line := self.f.readline().strip()):
            k, v = line.decode().split(": ", 1)
            self.headers[k.lower()] = v
        self.inflate = zlib.decompressobj(-15) if deflate else None

    def recv(self) -> dict | None:
        """下一則文字訊息；連線關閉時回傳 None。"""
        try:
            head = self.f.read(2)
            if len(head) < 2 or head[0] & 0x0F == 0x8:
                return None
            n = head[1] & 0x7F
            if n == 126:
                n = struct.unpack("!H", self.f.read(2))[0]
            elif n == 127:
                n = struct.unpack("!Q", self.f.read(8))[0]
            data = self.f.read(n)
        except (ConnectionError, socket.timeout):
            return None
        if head[0] & 0x40:
            data = self.inflate.decompress(data + b"\x00\x00\xff\xff")
        return json.loads(data)

    def send(self, text: str, deflate: bool = False) -> None:
        data, b0 = text.encode(), 0x81
        if deflate:
            c = zlib.compressobj(wbits=-15)
            data, b0 = (c.compress(data) + c.flush(zlib.Z_SYNC_FLUSH))[:-4], 0xC1
        mask = os.urandom(4)
        n = len(data)
        head = bytes([b0, 0x80 | n]) if n < 126 else bytes([b0, 0xFE]) + struct.pack("!H", n)
        self.sock.sendall(head + mask + bytes(c ^ mask[i & 3] for i, c in enumerate(data)))

    def state(self) -> dict:
        """下一份狀態（略過心跳）並確認收到。"""
        while True:
            msg = self.recv()
            assert msg is not None, "連線意外關閉"
            if "tick" in msg:
                self.send("ack", deflate=self.inflate is not None)
                return msg

    def close(self) -> None:
        self.f.close()
        self.sock.close()


def test_websocket() -> None:
    httpd = server.ReusableThreadingHTTPServer(("127.0.0.1", 0), server.ArenaHandler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    clients: list[Client] = []

    def connect(**kw) -> Client:
        c = Client(port, **kw)
        clients.append(c)
        return c

    try:
        a = connect()
        assert a.status == 101
        assert a.headers["sec-websocket-accept"] == "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="  # RFC 6455 範例值
        first = a.state()
        assert first["phase"] == "DRAFT" and first["obstacles"]

        # 選秀重抽不會推進 tick，但仍必須推送
        ctrl = server.ROOMS.get_or_create(ROOM)
        with ctrl.lock:
            ctrl.sim.reroll_power_draft("f_1")
            ctrl.invalidate_state_cache()
        assert "draft" in a.state()

        # 開打後持續推送、tick 遞增、障礙物沒變就省略
        ctrl.start_from_draft("f_1")
        seen = [a.state() for _ in range(12)]
        ticks = [s["tick"] for s in seen]
        assert ticks == sorted(ticks) and ticks[-1] > ticks[0]
        assert sum("obstacles" in s for s in seen) <= 1

        # 未壓縮的客戶端與指定視角也能用
        b = connect(deflate=False, query="&viewer_id=f_2")
        assert "sec-websocket-extensions" not in b.headers
        sb = b.state()
        assert sb["obstacles"] and sb["human_id"] == "f_2"

        # 操作送達模擬
        for use_deflate in (True, False):
            mx = 1.0 if use_deflate else -1.0
            a.send(json.dumps({"fighter_id": "f_1", "move_x": mx, "action": "NONE"}), deflate=use_deflate)
            deadline = time.time() + 3
            while time.time() < deadline and ctrl.sim.human_move_state.get("f_1", (0,))[0] != mx:
                a.state()
            assert ctrl.sim.human_move_state["f_1"][0] == mx

        # 不確認收到時，伺服器停止推送而不是一直堆積；其他連線不受影響
        slow = connect()
        got = 0
        slow.sock.settimeout(1.0)
        while (m := slow.recv()) is not None:
            got += "tick" in m
            a.state()
            assert got <= server.WS_MAX_IN_FLIGHT
        assert got == server.WS_MAX_IN_FLIGHT

        # 版本號跨局遞增，前端靠它判斷輪詢與推送誰比較新
        before = a.state()
        ctrl.reset(seed=1)
        after = a.state()
        while after["match_id"] == before["match_id"]:
            after = a.state()
        assert after["srv"] == before["srv"] and after["rev"] > before["rev"]
        assert after["obstacles"]

        # ping 洪水同樣受頻率限制
        flood = connect()
        flood.state()
        try:
            flood.sock.sendall(b"\x89\x80\x00\x00\x00\x00" * (server.WS_MAX_FRAMES_PER_5S + 50))
        except ConnectionError:
            pass
        while (op := flood.f.read(2)) and op[0] & 0x0F == 0xA:
            pass

        # 跨站來源、非升級請求、超大訊息、壞 JSON 都要拒絕
        assert connect(origin="https://evil.example").status == 403
        assert connect(origin=f"http://127.0.0.1:{port}").status == 101
        for bad in ("x" * 5000, "not json"):
            c = connect()
            c.state()
            c.send(bad)
            while c.recv() is not None:
                pass
        bomb = connect()
        bomb.state()
        bomb.send(" " * 200000, deflate=True)
        while bomb.recv() is not None:
            pass

        # 房間關閉時連線要結束，名額要歸還
        server.ROOMS.close_room(ROOM)
        while a.recv() is not None:
            pass
        for c in clients:
            c.close()
        deadline = time.time() + 5
        while server._WS_BY_IP and time.time() < deadline:
            time.sleep(0.05)
        assert server._WS_BY_IP == {}
    finally:
        for c in clients:
            c.close()
        httpd.shutdown()
        httpd.server_close()
        server.ROOMS.close_room(ROOM)


if __name__ == "__main__":
    test_websocket()
    server.ROOMS.close_room("default")
    server.SHARED_REGISTRY.stop_background_sync()
    print("ALL WEBSOCKET TESTS PASSED!")
