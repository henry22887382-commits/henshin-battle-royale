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

        assert call("GET", "/api/state", "PUB_A")[0] == 200
        status, _, body = call("GET", "/api/state", "PUB_B")
        assert status == 429 and "最多同時開 1 間房" in json.loads(body)["error"]
        assert call("GET", "/api/state", "PUB_B", ip="203.0.113.6")[0] == 200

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


if __name__ == "__main__":
    test_resolve_client_ip()
    test_rooms_per_ip_limit()
    test_public_mode_http()
    server.ROOMS.close_room("default")
    server.SHARED_REGISTRY.stop_background_sync()
    print("ALL PUBLIC DEPLOY TESTS PASSED!")
