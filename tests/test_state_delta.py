"""/api/state 的障礙物省流量：版本相同才省略，換局、受損或沒帶版本鍵時回完整資料。"""
from __future__ import annotations

import http.client
import json
import threading

import server

ROOM = "DELTA"


def test_obstacles_sent_only_when_changed() -> None:
    httpd = server.ReusableThreadingHTTPServer(("127.0.0.1", 0), server.ArenaHandler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def get(**params: str) -> dict:
        conn = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=30)
        qs = "&".join(f"{k}={v}" for k, v in params.items())
        conn.request("GET", f"/api/state?{qs}", headers={"X-Room-Id": ROOM})
        res = conn.getresponse()
        assert res.status == 200
        out = json.loads(res.read())
        conn.close()
        return out

    try:
        # 一般觀戰與指定視角是兩條不同的程式路徑，都要成立
        for extra in ({}, {"viewer_id": "f_2"}):
            full = get(**extra)
            key = full["obs_key"]
            assert full["obstacles"]

            slim = get(obs_key=key, **extra)
            assert "obstacles" not in slim and slim["obs_key"] == key
            # 除了障礙物，其他欄位必須一個不少
            assert set(full) - set(slim) == {"obstacles"}

            # 省略版的快取不能外流給沒帶鍵或鍵過期的人
            assert get(**extra)["obstacles"] == full["obstacles"]
            assert get(obs_key="stale.0", **extra)["obstacles"] == full["obstacles"]

        ctrl = server.ROOMS.get_or_create(ROOM)
        key = get()["obs_key"]
        with ctrl.lock:
            target = next(o for o in ctrl.sim.arena.obstacles if o.destructible)
            ctrl.sim._damage_obstacles_in_area(target.x, target.y, 0.5, 0.0, force_destroy=True)
            ctrl.invalidate_state_cache()
        after = get(obs_key=key)
        assert after["obs_key"] != key
        assert target.id not in {o["id"] for o in after["obstacles"]}

        # 換局後障礙物版本號會歸零，舊鍵仍不得被當成同一份
        fresh_key = ctrl.obs_key()
        ctrl.reset(seed=1)
        ctrl.sim._obs_version = int(fresh_key.split(".")[1])
        assert get(obs_key=fresh_key)["obstacles"]
    finally:
        httpd.shutdown()
        httpd.server_close()
        server.ROOMS.close_room(ROOM)


if __name__ == "__main__":
    test_obstacles_sent_only_when_changed()
    server.ROOMS.close_room("default")
    server.SHARED_REGISTRY.stop_background_sync()
    print("ALL STATE DELTA TESTS PASSED!")
