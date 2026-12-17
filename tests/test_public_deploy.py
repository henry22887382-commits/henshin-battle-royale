"""公開上線防護：單一 IP 房間上限、代理 IP 判定、PUBLIC_MODE 端點封鎖與快取標頭。"""
from __future__ import annotations

import http.client
import json
import threading

import server


def test_resolve_client_ip() -> None:
    f = server.resolve_client_ip
    # 未信任代理時，偽造的標頭必須無效
    assert f("198.51.100.7", "1.1.1.1", False) == "198.51.100.7"
    # 信任代理時只採最後一段，前面的可能是客戶端自己塞的
    assert f("172.18.0.3", "1.1.1.1, 198.51.100.7", True) == "198.51.100.7"
    assert f("172.18.0.3", None, True) == "172.18.0.3"
    # IPv6 同一個 /64 視為同一人
    assert f("2001:db8:1:2::1", None, False) == f("2001:db8:1:2:ffff::9", None, False)
    assert f("::ffff:198.51.100.7", None, False) == "198.51.100.7"


def test_rooms_per_ip_limit() -> None:
    mgr = server.RoomManager(server.SHARED_REGISTRY)
    mgr.max_rooms_per_ip = 3
    ip = "198.51.100.7"
    try:
        for i in range(3):
            ctrl, reason = mgr.acquire(f"R{i}", ip)
            assert ctrl is not None and reason == ""
        assert mgr.acquire("R3", ip) == (None, "ip_limit")
        # 既有房間、別人的房間、預設房與其他 IP 都不受影響
        assert mgr.acquire("R0", ip)[0] is not None
        assert mgr.acquire("OTHER", "203.0.113.5")[0] is not None
        assert mgr.acquire("OTHER", ip)[0] is not None
        assert mgr.acquire("default", ip)[0] is not None
        # 關閉或閒置釋放後要歸還名額
        mgr.close_room("R0")
        assert mgr.acquire("R3", ip)[0] is not None
        mgr.rooms["R1"].last_access -= mgr.idle_ttl_s + 1
        assert mgr.acquire("R4", ip)[0] is not None
        assert set(mgr.room_owner) == {"R2", "R3", "R4", "OTHER"}
        # 0 代表不限制；總房數上限仍然有效
        mgr.max_rooms_per_ip = 0
        assert mgr.acquire("R5", ip)[0] is not None
        mgr.max_rooms = mgr.count()
        assert mgr.acquire("R6", ip) == (None, "full")
    finally:
        for rid in list(mgr.rooms):
            mgr.close_room(rid)


def test_public_mode_http() -> None:
    old = (server.PUBLIC_MODE, server.TRUST_PROXY_HEADERS, server.ROOMS.max_rooms_per_ip)
    httpd = server.ReusableThreadingHTTPServer(("127.0.0.1", 0), server.ArenaHandler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def call(method: str, path: str, room: str = "", ip: str = "198.51.100.9") -> tuple[int, dict, bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=30)
        hdrs = {"X-Forwarded-For": ip}
        if room:
            hdrs["X-Room-Id"] = room
        conn.request(method, path, body=b"{}" if method == "POST" else None, headers=hdrs)
        res = conn.getresponse()
        out = (res.status, dict(res.getheaders()), res.read())
        conn.close()
        return out

    try:
        server.PUBLIC_MODE = True
        server.TRUST_PROXY_HEADERS = True
        server.ROOMS.max_rooms_per_ip = 1

        for route in server.PUBLIC_BLOCKED_ROUTES:
            assert call("POST", route)[0] == 403, route

        assert call("POST", "/api/reset", "PUB_A")[0] == 200
        status, _, body = call("POST", "/api/reset", "PUB_B")
        assert status == 429 and "最多同時開 1 間房" in json.loads(body)["error"]
        assert call("POST", "/api/reset", "PUB_B", ip="203.0.113.6")[0] == 200

        assert "max-age=86400" in call("GET", "/p2p_room.js?v=1")[1]["Cache-Control"]
        assert "no-store" in call("GET", "/p2p_room.js")[1]["Cache-Control"]
        assert "no-store" in call("GET", "/")[1]["Cache-Control"]
        status, hdrs, _ = call("GET", "/missing.js?v=1")
        assert status == 404 and "no-store" in hdrs["Cache-Control"]

        server.PUBLIC_MODE = False
        assert "no-store" in call("GET", "/p2p_room.js?v=1")[1]["Cache-Control"]
    finally:
        server.PUBLIC_MODE, server.TRUST_PROXY_HEADERS, server.ROOMS.max_rooms_per_ip = old
        httpd.shutdown()
        httpd.server_close()
        for rid in ("PUB_A", "PUB_B"):
            server.ROOMS.close_room(rid)


class _Http:
    """行程內、隨機埠的測試伺服器；call() 可指定房號與來源 IP（經 X-Forwarded-For）。"""

    def __init__(self) -> None:
        self.old = (server.PUBLIC_MODE, server.TRUST_PROXY_HEADERS, server.ROOMS.max_rooms, server.ROOMS.max_rooms_per_ip)
        server.TRUST_PROXY_HEADERS = True
        self.httpd = server.ReusableThreadingHTTPServer(("127.0.0.1", 0), server.ArenaHandler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.rooms: set[str] = set()

    def call(self, method: str, path: str, room: str = "", ip: str = "198.51.100.9") -> tuple[int, dict]:
        if room:
            self.rooms.add(room)
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=30)
        hdrs = {"X-Forwarded-For": ip}
        if room:
            hdrs["X-Room-Id"] = room
        conn.request(method, path, body=b"{}" if method == "POST" else None, headers=hdrs)
        res = conn.getresponse()
        raw = res.read()
        conn.close()
        try:
            return res.status, json.loads(raw)
        except ValueError:
            return res.status, {}

    def close(self) -> None:
        (server.PUBLIC_MODE, server.TRUST_PROXY_HEADERS, server.ROOMS.max_rooms, server.ROOMS.max_rooms_per_ip) = self.old
        self.httpd.shutdown()
        self.httpd.server_close()
        for rid in self.rooms:
            server.ROOMS.close_room(rid)


def test_readonly_requests_create_no_room() -> None:
    h = _Http()
    try:
        before, owners = server.ROOMS.count(), dict(server.ROOMS.room_owner)
        for path in ("/api/state", "/api/state?obs_key=x", "/api/bots", "/api/replay", "/api/replays", "/healthz"):
            status, body = h.call("GET", path, "RO_NEW")
            assert status in (200, 404), (path, status)  # /api/replay 沒有重播時本來就是 404
            if path.startswith("/api/state"):
                assert body["phase"] == "DRAFT" and body["obstacles"] and "srv" in body and "rev" in body
        assert h.call("GET", "/healthz", "RO_NEW")[1]["rooms"] == before
        assert server.ROOMS.count() == before and "RO_NEW" not in server.ROOMS.rooms
        assert server.ROOMS.room_owner == owners
        # 操作送到不存在的房間：回成功但不建房（前端不會因此一直重試）
        assert h.call("POST", "/api/action", "RO_NEW")[0] == 200
        assert "RO_NEW" not in server.ROOMS.rooms and server.ROOMS.count() == before
    finally:
        h.close()


def test_first_match_post_creates_room() -> None:
    h = _Http()
    try:
        before = server.ROOMS.count()
        preview_srv = h.call("GET", "/api/state", "NEW_A")[1]["srv"]
        assert h.call("POST", "/api/reset", "NEW_A")[0] == 200
        assert "NEW_A" in server.ROOMS.rooms and server.ROOMS.count() == before + 1
        assert server.ROOMS.room_owner["NEW_A"] == "198.51.100.9"
        assert h.call("GET", "/healthz")[1]["rooms"] == before + 1
        assert h.call("GET", "/api/state", "NEW_A")[1]["srv"] != preview_srv
        # 第二次開局沿用同一間，不再增加
        assert h.call("POST", "/api/draft/start", "NEW_A")[0] == 200
        assert server.ROOMS.count() == before + 1
    finally:
        h.close()


def test_per_ip_limit_applies_only_to_creation() -> None:
    h = _Http()
    try:
        server.ROOMS.max_rooms_per_ip = 1
        assert h.call("POST", "/api/reset", "IPL_A")[0] == 200
        status, body = h.call("POST", "/api/reset", "IPL_B")
        assert status == 429 and "最多同時開 1 間房" in body["error"]
        assert "IPL_B" not in server.ROOMS.rooms
        # 同一個 IP 的只讀請求不受限；既有房間可繼續操作；別的 IP 不受影響
        assert h.call("GET", "/api/state", "IPL_B")[0] == 200
        assert h.call("POST", "/api/reset", "IPL_A")[0] == 200
        assert h.call("POST", "/api/reset", "IPL_B", ip="203.0.113.6")[0] == 200
    finally:
        h.close()


def test_total_room_limit_applies_only_to_creation() -> None:
    h = _Http()
    try:
        server.ROOMS.max_rooms_per_ip = 0
        server.ROOMS.max_rooms = server.ROOMS.count()
        status, body = h.call("POST", "/api/reset", "FULL_A")
        assert status == 503 and "房間數已達上限" in body["error"]
        assert "FULL_A" not in server.ROOMS.rooms
        assert h.call("GET", "/api/state", "FULL_A")[0] == 200 and h.call("GET", "/api/bots", "FULL_A")[0] == 200
        server.ROOMS.max_rooms += 1
        assert h.call("POST", "/api/reset", "FULL_A")[0] == 200
        assert h.call("POST", "/api/reset", "FULL_B")[0] == 503
    finally:
        h.close()


if __name__ == "__main__":
    test_resolve_client_ip()
    test_rooms_per_ip_limit()
    test_public_mode_http()
    test_readonly_requests_create_no_room()
    test_first_match_post_creates_room()
    test_per_ip_limit_applies_only_to_creation()
    test_total_room_limit_applies_only_to_creation()
    server.ROOMS.close_room("default")
    server.SHARED_REGISTRY.stop_background_sync()
    print("ALL PUBLIC DEPLOY TESTS PASSED!")
