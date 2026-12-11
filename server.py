from __future__ import annotations

import json
import math
import secrets
import threading
import time
import zlib
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from bots.sample_bots import create_default_bot_roster
from engine.models import ActionType, BotAction
from engine.simulation import GameSimulation, TICK_RATE

WEB_DIR = Path(__file__).resolve().parent / "web"
MAX_POST_BYTES = 65536


def _pack_frame(snap: dict[str, Any]) -> bytes:
    return zlib.compress(json.dumps(snap, ensure_ascii=False).encode("utf-8"), level=1)


def _unpack_frame(blob: bytes) -> dict[str, Any]:
    return json.loads(zlib.decompress(blob).decode("utf-8"))


def _finite_float(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


class SimulationController:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.phase = "DRAFT"  # "DRAFT" | "RUNNING"
        self.paused = True
        self.speed_mult = 1.0
        self.schedule_mode = "STANDARD"
        self.seed = secrets.randbits(31)
        self.match_id = 1
        self.draft_fighter_id = "f_1"
        self.replay_frames: list[bytes] = []
        self.sim = self._new_sim(enter_draft=True)
        self.replay_frames.append(_pack_frame(self.sim.get_render_snapshot()))

    def _new_sim(self, enter_draft: bool = True) -> GameSimulation:
        roster = create_default_bot_roster()
        return GameSimulation(
            num_fighters=len(roster),
            schedule_mode=self.schedule_mode,
            seed=self.seed,
            bot_factories=roster,
            skip_draft_ids={self.draft_fighter_id} if enter_draft else None,
        )

    def reset(self, schedule_mode: str = "STANDARD", seed: int | None = None, enter_draft: bool = True) -> None:
        with self.lock:
            self.schedule_mode = schedule_mode if schedule_mode in ("COMPACT", "STANDARD") else "STANDARD"
            self.seed = seed if seed is not None else secrets.randbits(31)
            self.match_id += 1
            self.draft_fighter_id = "f_1"
            self.sim = self._new_sim(enter_draft=enter_draft)
            self.phase = "DRAFT" if enter_draft else "RUNNING"
            self.paused = enter_draft
            self.replay_frames = [_pack_frame(self.sim.get_render_snapshot())]

    def start_from_draft(self, take_over_id: str | None = None) -> None:
        with self.lock:
            self.sim.set_human_control(take_over_id)
            self.phase = "RUNNING"
            self.paused = False
            self.replay_frames = [_pack_frame(self.sim.get_render_snapshot())]

    def select_and_start_draft(self, fid: str, pid: str, take_over: bool) -> bool:
        with self.lock:
            ok = self.sim.select_draft_power(fid, pid)
            if ok:
                self.sim.set_human_control(fid if take_over else None)
                self.phase = "RUNNING"
                self.paused = False
                self.replay_frames = [_pack_frame(self.sim.get_render_snapshot())]
            return ok

    def step_loop(self) -> None:
        next_deadline = time.perf_counter()
        while True:
            try:
                with self.lock:
                    spd = max(0.25, min(4.0, self.speed_mult))
                    interval = 1.0 / (TICK_RATE * spd)
                    if self.phase == "RUNNING" and not self.paused and not self.sim.is_finished():
                        self.sim.step()
                        if self.sim.tick % 5 == 0 or self.sim.is_finished():
                            if len(self.replay_frames) < 3600:
                                self.replay_frames.append(_pack_frame(self.sim.get_render_snapshot()))
                now = time.perf_counter()
                next_deadline = max(now, next_deadline + interval)
                sleep_for = next_deadline - now
                if sleep_for > 0.001:
                    time.sleep(min(0.1, sleep_for))
                else:
                    time.sleep(0.002)
            except Exception as exc:
                print(f"[step_loop] 捕獲異常並安全恢復: {exc}")
                time.sleep(0.05)


CTRL = SimulationController()


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class ArenaHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(WEB_DIR), **kwargs)

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, data: Any, status: int = HTTPStatus.OK) -> None:
        try:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        route = parsed.path

        if route == "/api/state":
            with CTRL.lock:
                human_f = next((f for f in CTRL.sim.fighters if f.is_human_controlled), None)
                human_id = human_f.id if human_f else None
                # 若接管角色已被淘汰，自動關閉戰爭迷霧讓玩家能自由全場觀戰
                viewer_id = (
                    human_id
                    if (CTRL.phase == "RUNNING" and human_f is not None and human_f.form.value != "ELIMINATED")
                    else None
                )
                snap = CTRL.sim.get_render_snapshot(viewer_id=viewer_id)
                snap["match_id"] = CTRL.match_id
                snap["phase"] = CTRL.phase
                snap["paused"] = CTRL.paused
                snap["speed"] = CTRL.speed_mult
                snap["schedule_mode"] = CTRL.schedule_mode
                snap["human_id"] = human_id
                snap["replay_count"] = len(CTRL.replay_frames)
                if CTRL.phase == "DRAFT":
                    snap["draft"] = CTRL.sim.get_draft_state(CTRL.draft_fighter_id)
            self._send_json(snap)
            return

        if route == "/api/replay":
            qs = parse_qs(parsed.query)
            try:
                idx = int(qs.get("index", ["0"])[0])
            except (TypeError, ValueError):
                idx = 0
            blob = None
            meta = {}
            with CTRL.lock:
                if CTRL.replay_frames:
                    idx = max(0, min(len(CTRL.replay_frames) - 1, idx))
                    blob = CTRL.replay_frames[idx]
                    meta = {
                        "match_id": CTRL.match_id,
                        "phase": "REPLAY",
                        "paused": True,
                        "speed": CTRL.speed_mult,
                        "schedule_mode": CTRL.schedule_mode,
                        "replay_index": idx,
                        "replay_count": len(CTRL.replay_frames),
                    }
            if blob is None:
                self._send_json({"error": "No replay"}, status=HTTPStatus.NOT_FOUND)
                return
            frame = _unpack_frame(blob)
            frame.update(meta)
            self._send_json(frame)
            return

        if route == "/" or route == "/index.html":
            self.path = "/index.html"
        super().do_GET()

    def end_headers(self) -> None:
        route = urlsplit(self.path).path
        if route.startswith("/vendor/"):
            self.send_header("Cache-Control", "public, max-age=86400")
        else:
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        super().end_headers()

    def do_POST(self) -> None:
        route = urlsplit(self.path).path
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except (TypeError, ValueError):
            self._send_json({"error": "Invalid Content-Length"}, status=HTTPStatus.BAD_REQUEST)
            return
        if length < 0 or length > MAX_POST_BYTES:
            self._send_json({"error": "Payload too large"}, status=HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            return

        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8"))
            if not isinstance(payload, dict):
                payload = {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json({"error": "Invalid JSON"}, status=HTTPStatus.BAD_REQUEST)
            return

        if route == "/api/control":
            with CTRL.lock:
                if "paused" in payload:
                    CTRL.paused = bool(payload["paused"])
                if "speed" in payload:
                    spd = _finite_float(payload["speed"], CTRL.speed_mult)
                    CTRL.speed_mult = max(0.25, min(4.0, spd))
                if "human_id" in payload:
                    hid = payload["human_id"]
                    CTRL.sim.set_human_control(str(hid) if hid else None)
            self._send_json({"ok": True})
            return

        if route == "/api/reset":
            mode = str(payload.get("schedule_mode", "COMPACT"))
            enter_draft = bool(payload.get("enter_draft", True))
            CTRL.reset(schedule_mode=mode, enter_draft=enter_draft)
            self._send_json({"ok": True})
            return

        if route == "/api/draft/reroll":
            fid = str(payload.get("fighter_id", CTRL.draft_fighter_id))
            with CTRL.lock:
                CTRL.draft_fighter_id = fid
                draft = CTRL.sim.reroll_power_draft(fid)
            self._send_json({"ok": True, "draft": draft})
            return

        if route == "/api/draft/select":
            fid = str(payload.get("fighter_id", CTRL.draft_fighter_id))
            pid = str(payload.get("power_id", ""))
            take_over = bool(payload.get("take_over", True))
            ok = CTRL.select_and_start_draft(fid, pid, take_over)
            self._send_json({"ok": ok})
            return

        if route == "/api/draft/start":
            tid = payload.get("take_over_id")
            CTRL.start_from_draft(str(tid) if tid else None)
            self._send_json({"ok": True})
            return

        if route == "/api/action":
            fid = payload.get("fighter_id")
            if fid:
                try:
                    atype = ActionType(payload.get("action", "NONE"))
                except ValueError:
                    atype = ActionType.NONE
                try:
                    slot_idx = int(payload.get("slot_index", 0))
                except (TypeError, ValueError):
                    slot_idx = 0
                act = BotAction(
                    move_x=_finite_float(payload.get("move_x", 0.0), 0.0),
                    move_y=_finite_float(payload.get("move_y", 0.0), 0.0),
                    aim_x=_finite_float(payload.get("aim_x", 1.0), 1.0),
                    aim_y=_finite_float(payload.get("aim_y", 0.0), 0.0),
                    action=atype,
                    slot_index=max(0, min(5, slot_idx)),
                    item_id=str(payload.get("item_id", ""))[:48],
                    interact_kind=str(payload.get("interact_kind", ""))[:32],
                )
                with CTRL.lock:
                    CTRL.sim.submit_human_action(str(fid), act)
            self._send_json({"ok": True})
            return

        self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)


def main(host: str = "127.0.0.1", port: int = 8765) -> None:
    t = threading.Thread(target=CTRL.step_loop, daemon=True)
    t.start()
    httpd = ReusableThreadingHTTPServer((host, port), ArenaHandler)
    print(f"《變身大亂鬥》2.5D 觀察窗伺服器已啟動：http://{host}:{port}")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
