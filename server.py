from __future__ import annotations

import json
import threading
import time
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from bots.sample_bots import create_default_bot_roster
from engine.models import ActionType, BotAction
from engine.simulation import GameSimulation, TICK_RATE

WEB_DIR = Path(__file__).resolve().parent / "web"


class SimulationController:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.phase = "DRAFT"  # "DRAFT" | "RUNNING"
        self.paused = True
        self.speed_mult = 1.0
        self.schedule_mode = "COMPACT"
        self.seed = 42
        self.draft_fighter_id = "f_1"
        self.replay_frames: list[dict[str, Any]] = []
        self.sim = self._new_sim()
        self.replay_frames.append(self.sim.get_render_snapshot())

    def _new_sim(self) -> GameSimulation:
        roster = create_default_bot_roster()
        return GameSimulation(
            num_fighters=len(roster),
            schedule_mode=self.schedule_mode,
            seed=self.seed,
            bot_factories=roster,
        )

    def reset(self, schedule_mode: str = "COMPACT", seed: int | None = None, enter_draft: bool = True) -> None:
        with self.lock:
            self.schedule_mode = schedule_mode
            self.seed = seed if seed is not None else self.seed + 1
            self.sim = self._new_sim()
            self.draft_fighter_id = "f_1"
            self.phase = "DRAFT" if enter_draft else "RUNNING"
            self.paused = enter_draft
            self.replay_frames = [self.sim.get_render_snapshot()]

    def start_from_draft(self, take_over_id: str | None = None) -> None:
        with self.lock:
            self.sim.set_human_control(take_over_id)
            self.phase = "RUNNING"
            self.paused = False
            self.replay_frames = [self.sim.get_render_snapshot()]

    def step_loop(self) -> None:
        while True:
            time.sleep(1.0 / (TICK_RATE * max(0.25, self.speed_mult)))
            with self.lock:
                if self.phase == "RUNNING" and not self.paused and not self.sim.is_finished():
                    self.sim.step()
                    if self.sim.tick % 5 == 0 or self.sim.is_finished():
                        if len(self.replay_frames) < 3600:
                            self.replay_frames.append(self.sim.get_render_snapshot())


CTRL = SimulationController()


class ArenaHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(WEB_DIR), **kwargs)

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, data: Any, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/api/state":
            with CTRL.lock:
                snap = CTRL.sim.get_render_snapshot()
                snap["phase"] = CTRL.phase
                snap["paused"] = CTRL.paused
                snap["speed"] = CTRL.speed_mult
                snap["schedule_mode"] = CTRL.schedule_mode
                snap["replay_count"] = len(CTRL.replay_frames)
                if CTRL.phase == "DRAFT":
                    snap["draft"] = CTRL.sim.get_draft_state(CTRL.draft_fighter_id)
            self._send_json(snap)
            return
        if self.path.startswith("/api/replay"):
            idx = 0
            if "index=" in self.path:
                try:
                    idx = int(self.path.split("index=")[1].split("&")[0])
                except ValueError:
                    idx = 0
            with CTRL.lock:
                if not CTRL.replay_frames:
                    self._send_json({"error": "No replay"}, status=HTTPStatus.NOT_FOUND)
                    return
                idx = max(0, min(len(CTRL.replay_frames) - 1, idx))
                frame = dict(CTRL.replay_frames[idx])
                frame["phase"] = "REPLAY"
                frame["paused"] = True
                frame["speed"] = CTRL.speed_mult
                frame["schedule_mode"] = CTRL.schedule_mode
                frame["replay_index"] = idx
                frame["replay_count"] = len(CTRL.replay_frames)
            self._send_json(frame)
            return
        if self.path == "/" or self.path == "/index.html":
            self.path = "/index.html"
        super().do_GET()

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        super().end_headers()

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            payload = {}

        if self.path == "/api/control":
            with CTRL.lock:
                if "paused" in payload:
                    CTRL.paused = bool(payload["paused"])
                if "speed" in payload:
                    CTRL.speed_mult = float(payload["speed"])
                if "human_id" in payload:
                    CTRL.sim.set_human_control(payload["human_id"])
            self._send_json({"ok": True})
            return

        if self.path == "/api/reset":
            mode = payload.get("schedule_mode", "COMPACT")
            enter_draft = bool(payload.get("enter_draft", True))
            CTRL.reset(schedule_mode=mode, enter_draft=enter_draft)
            self._send_json({"ok": True})
            return

        if self.path == "/api/draft/reroll":
            fid = str(payload.get("fighter_id", CTRL.draft_fighter_id))
            with CTRL.lock:
                CTRL.draft_fighter_id = fid
                draft = CTRL.sim.reroll_power_draft(fid)
            self._send_json({"ok": True, "draft": draft})
            return

        if self.path == "/api/draft/select":
            fid = str(payload.get("fighter_id", CTRL.draft_fighter_id))
            pid = str(payload.get("power_id", ""))
            take_over = bool(payload.get("take_over", True))
            with CTRL.lock:
                ok = CTRL.sim.select_draft_power(fid, pid)
            if ok:
                CTRL.start_from_draft(fid if take_over else None)
            self._send_json({"ok": ok})
            return

        if self.path == "/api/draft/start":
            take_over_id = payload.get("take_over_id")
            CTRL.start_from_draft(take_over_id)
            self._send_json({"ok": True})
            return

        if self.path == "/api/action":
            fid = payload.get("fighter_id")
            if fid:
                try:
                    atype = ActionType(payload.get("action", "NONE"))
                except ValueError:
                    atype = ActionType.NONE
                act = BotAction(
                    move_x=float(payload.get("move_x", 0.0)),
                    move_y=float(payload.get("move_y", 0.0)),
                    aim_x=float(payload.get("aim_x", 1.0)),
                    aim_y=float(payload.get("aim_y", 0.0)),
                    action=atype,
                    slot_index=int(payload.get("slot_index", 0)),
                    item_id=str(payload.get("item_id", "")),
                    interact_kind=str(payload.get("interact_kind", "")),
                )
                with CTRL.lock:
                    CTRL.sim.submit_human_action(fid, act)
            self._send_json({"ok": True})
            return

        self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)


def main(host: str = "127.0.0.1", port: int = 8765) -> None:
    t = threading.Thread(target=CTRL.step_loop, daemon=True)
    t.start()
    httpd = ThreadingHTTPServer((host, port), ArenaHandler)
    print(f"《變身大亂鬥》2.5D 觀察窗伺服器已啟動：http://{host}:{port}")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
