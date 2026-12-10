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
        self.paused = False
        self.speed_mult = 1.0
        self.schedule_mode = "COMPACT"
        self.seed = 42
        self.sim = self._new_sim()

    def _new_sim(self) -> GameSimulation:
        roster = create_default_bot_roster()
        return GameSimulation(
            num_fighters=len(roster),
            schedule_mode=self.schedule_mode,
            seed=self.seed,
            bot_factories=roster,
        )

    def reset(self, schedule_mode: str = "COMPACT", seed: int | None = None) -> None:
        with self.lock:
            self.schedule_mode = schedule_mode
            self.seed = seed if seed is not None else self.seed + 1
            self.sim = self._new_sim()
            self.paused = False

    def step_loop(self) -> None:
        while True:
            time.sleep(1.0 / (TICK_RATE * max(0.25, self.speed_mult)))
            with self.lock:
                if not self.paused and not self.sim.is_finished():
                    self.sim.step()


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
                snap["paused"] = CTRL.paused
                snap["speed"] = CTRL.speed_mult
                snap["schedule_mode"] = CTRL.schedule_mode
            self._send_json(snap)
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
            CTRL.reset(schedule_mode=mode)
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
