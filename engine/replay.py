"""動作紀錄（Action Log）重播系統。

取代舊版逐幀狀態快照（數十 MB），改為只紀錄：
  - seed、schedule_mode、num_fighters、fighters 名單、skip_draft_ids
  - 開局海克斯操作（reroll / select）與選用的特殊競技場 setup
  - 每 tick 各存活角色實際執行的精簡 BotAction

特點：
  - 錄製時零快照、零 JSON、零壓縮開銷
  - 存檔體積縮小 50–100 倍（整場僅數百 KB）
  - 重播天然滿幀（20 TPS 逐 tick），並以稀疏 pickle checkpoint 支援毫秒級任意拖拉進度條
"""
from __future__ import annotations

import json
import pickle
from pathlib import Path
from typing import TYPE_CHECKING, Any

from engine.models import ActionType, BotAction, FormState

if TYPE_CHECKING:
    from engine.simulation import GameSimulation

REPLAY_FORMAT = "action_log_v1"
KEYFRAME_INTERVAL = 200


def _encode_action(act: BotAction | None) -> list[Any] | None:
    """將 BotAction 編碼成精簡 list，省略尾端預設值以縮減體積。"""
    if act is None:
        return None
    a_val = act.action.value if isinstance(act.action, ActionType) else str(act.action or "NONE")
    arr: list[Any] = [
        float(act.move_x),
        float(act.move_y),
        float(act.aim_x),
        float(act.aim_y),
        a_val,
        int(act.slot_index),
        str(act.item_id or ""),
        str(act.interact_kind or ""),
        None if act.target_x is None else float(act.target_x),
        None if act.target_y is None else float(act.target_y),
        str(act.reason or ""),
    ]
    defaults: list[Any] = [0.0, 0.0, 1.0, 0.0, "NONE", 0, "", "", None, None, ""]
    end = len(arr)
    while end > 0 and arr[end - 1] == defaults[end - 1]:
        end -= 1
    if end == 0:
        return []
    return arr[:end]


def _decode_action(raw: list[Any] | None) -> BotAction:
    if not raw:
        return BotAction()
    n = len(raw)
    mx = float(raw[0]) if n > 0 else 0.0
    my = float(raw[1]) if n > 1 else 0.0
    ax = float(raw[2]) if n > 2 else 1.0
    ay = float(raw[3]) if n > 3 else 0.0
    a_str = raw[4] if n > 4 else "NONE"
    try:
        atype = ActionType(a_str)
    except Exception:
        atype = ActionType.NONE
    slot = int(raw[5]) if n > 5 else 0
    item_id = str(raw[6]) if n > 6 else ""
    interact = str(raw[7]) if n > 7 else ""
    tx = None if (n <= 8 or raw[8] is None) else float(raw[8])
    ty = None if (n <= 9 or raw[9] is None) else float(raw[9])
    reason = str(raw[10]) if n > 10 else ""
    return BotAction(
        move_x=mx,
        move_y=my,
        aim_x=ax,
        aim_y=ay,
        action=atype,
        slot_index=slot,
        item_id=item_id,
        interact_kind=interact,
        target_x=tx,
        target_y=ty,
        reason=reason,
    )


def apply_replay_setup(sim: GameSimulation, setup: dict[str, Any] | None) -> None:
    """套用非標準對局的開局客製狀態（例如 showcase 1v1 競技場）。"""
    if not setup:
        return
    kind = setup.get("kind")
    if kind == "duel_arena":
        loadout = setup.get("loadout", {})
        dist = float(setup.get("dist", 18.0))
        sim.arena.monsters.clear()
        sim.airdrops.clear()
        sim.loot_drops.clear()
        sim.boss_spawned = True
        sim.next_airdrop_tick = 999999
        sim.next_collapse_tick = 999999
        for r in range(5):
            for c in range(5):
                if (r, c) != (2, 2):
                    sim.arena.grid_status[r][c] = "DROPPED"
                    sim.arena.grid_countdown[r][c] = 0
                else:
                    sim.arena.grid_status[r][c] = "SAFE"
                    sim.arena.grid_countdown[r][c] = 0
        half = dist * 0.5
        cx, cy = 250.0, 250.0
        obs = getattr(sim.arena, "obstacles", [])

        def _clear(x: float, y: float) -> bool:
            for o in obs:
                hw = getattr(o, "w", 3.0) * 0.5 + 1.5
                hh = getattr(o, "d", getattr(o, "h", 3.0)) * 0.5 + 1.5
                if abs(x - o.x) < hw and abs(y - o.y) < hh:
                    return False
            return True

        for dy in (0.0, 12.0, -12.0, 24.0, -24.0, 32.0, -32.0):
            if _clear(cx - half, cy + dy) and _clear(cx + half, cy + dy):
                cy = cy + dy
                break
        positions = [(cx - half, cy, 1.0, 0.0), (cx + half, cy, -1.0, 0.0)]
        for idx, f in enumerate(sim.fighters):
            px, py, fx, fy = positions[idx % 2]
            f.x, f.y = px, py
            f.facing_x, f.facing_y = fx, fy
            f.vx, f.vy = 0.0, 0.0
            f.form = FormState.TRANSFORMED
            f.energy = float(loadout.get("energy", 100.0))
            f.finisher_slots_energy = float(loadout.get("slots", 2.0))
            f.invuln_ticks = 0
            f.driver.equipped_power = loadout["power"]
            lvl = int(loadout.get("level", 2))
            f.driver.power_level = lvl
            f.driver.special_form_unlocked = bool(loadout.get("special_unlocked", lvl >= 3))
            f.driver.special_form_active = False
            armors = list(loadout.get("armors", []))
            finishers = list(loadout.get("finishers", []))
            f.driver.armor_slots = max(1, len(armors))
            f.driver.finisher_slots = max(1, len(finishers))
            f.driver.equipped_armors = armors
            f.driver.equipped_finishers = finishers
            f.driver.bag_armors = []
            f.driver.bag_finishers = []
            f.driver.bag_powers = []


class ActionReplayRecorder:
    """輕量動作紀錄器：附加在 GameSimulation 上，每 tick 只記錄純指令。"""

    def __init__(
        self,
        *,
        seed: int,
        schedule_mode: str,
        fighters: list[str],
        human_delay_ticks: int = 3,
        skip_draft_ids: list[str] | None = None,
        setup: dict[str, Any] | None = None,
    ) -> None:
        self.seed = int(seed)
        self.schedule_mode = str(schedule_mode)
        self.fighters = list(fighters)
        self.fighter_ids = [f"f_{i + 1}" for i in range(len(self.fighters))]
        self.human_delay_ticks = int(human_delay_ticks)
        self.skip_draft_ids = sorted(skip_draft_ids or [])
        self.setup = setup
        self.draft_ops: list[dict[str, Any]] = []
        self.initial_fighters: list[dict[str, Any]] | None = None
        self.initial_rng_state: list[Any] | None = None
        self.actions: list[list[list[Any] | None]] = []

    @classmethod
    def attach(cls, sim: GameSimulation, setup: dict[str, Any] | None = None) -> "ActionReplayRecorder":
        rec = cls(
            seed=sim.seed,
            schedule_mode=sim.schedule_mode,
            fighters=[f.name for f in sim.fighters],
            human_delay_ticks=sim.human_delay_ticks,
            skip_draft_ids=sorted(sim.skip_draft_ids),
            setup=setup,
        )
        sim.action_recorder = rec
        rec.capture_pre_match(sim)
        return rec

    def capture_pre_match(self, sim: GameSimulation) -> None:
        """鎖定開戰瞬間（tick 0 完成所有 draft / setup 後）的初始能力、金幣與 RNG 狀態。"""
        self.initial_fighters = [
            {"id": f.id, "power": f.driver.equipped_power, "coins": int(f.coins)}
            for f in sim.fighters
        ]
        ver, mt_state, gauss = sim.rng.getstate()
        self.initial_rng_state = [int(ver), list(mt_state), gauss]

    def record_draft_op(self, op: str, fighter_id: str, power_id: str = "") -> None:
        entry: dict[str, Any] = {"op": op, "fid": fighter_id}
        if power_id:
            entry["power_id"] = power_id
        self.draft_ops.append(entry)

    def record_tick(self, actions: dict[str, BotAction]) -> None:
        row: list[list[Any] | None] = []
        for fid in self.fighter_ids:
            row.append(_encode_action(actions.get(fid)))
        self.actions.append(row)

    @property
    def frame_count(self) -> int:
        return len(self.actions) + 1

    def sync_actions(self, actions: list[list[list[Any] | None]]) -> None:
        """從進行中的 ActionReplayRecorder 增量同步新錄製的 ticks。"""
        if len(actions) > len(self.actions):
            self.actions.extend(actions[len(self.actions):])

    def to_payload(self, meta: dict[str, Any] | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "format": REPLAY_FORMAT,
            "seed": self.seed,
            "schedule_mode": self.schedule_mode,
            "num_fighters": len(self.fighters),
            "human_delay_ticks": self.human_delay_ticks,
            "fighters": list(self.fighters),
            "skip_draft_ids": list(self.skip_draft_ids),
            "draft_ops": list(self.draft_ops),
            "initial_fighters": self.initial_fighters,
            "initial_rng_state": self.initial_rng_state,
            "setup": self.setup,
            "actions": list(self.actions),
        }
        if meta is not None:
            payload["meta"] = dict(meta)
        return payload

    def save(self, path: Path, meta: dict[str, Any] | None = None) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self.to_payload(meta=meta), ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )


class ActionReplayPlayer:
    """從動作紀錄確定性重播整場對局，支援滿幀 20 TPS 播放與快速隨機跳轉。"""

    def __init__(self, payload: dict[str, Any]) -> None:
        if payload.get("format") != REPLAY_FORMAT:
            raise ValueError(f"Unsupported replay format: {payload.get('format')!r}")
        self.payload = payload
        self.seed = int(payload["seed"])
        self.schedule_mode = str(payload.get("schedule_mode", "COMPACT"))
        self.fighters = list(payload.get("fighters", []))
        self.num_fighters = int(payload.get("num_fighters", len(self.fighters) or 6))
        self.human_delay_ticks = int(payload.get("human_delay_ticks", 3))
        self.skip_draft_ids = set(payload.get("skip_draft_ids", []))
        self.draft_ops = list(payload.get("draft_ops", []))
        self.initial_fighters = payload.get("initial_fighters")
        self.initial_rng_state = payload.get("initial_rng_state")
        self.setup = payload.get("setup")
        self.actions: list[list[list[Any] | None]] = payload.get("actions", [])
        self.fighter_ids = [f"f_{i + 1}" for i in range(self.num_fighters)]
        self.meta: dict[str, Any] = dict(payload.get("meta", {}))

        self.sim = self._build_initial_sim()
        self.current_index = 0
        self.checkpoints: dict[int, bytes] = {0: pickle.dumps(self.sim, protocol=pickle.HIGHEST_PROTOCOL)}
        self._last_snap: dict[str, Any] = self.sim.get_render_snapshot()

    def _build_initial_sim(self) -> GameSimulation:
        from engine.simulation import GameSimulation

        factories = [(name, _noop_bot) for name in self.fighters] if self.fighters else None
        all_fids = {f"f_{i + 1}" for i in range(self.num_fighters)}
        sim = GameSimulation(
            num_fighters=self.num_fighters,
            schedule_mode=self.schedule_mode,
            seed=self.seed,
            human_delay_ticks=self.human_delay_ticks,
            bot_factories=factories,
            skip_draft_ids=all_fids if self.initial_fighters is not None else self.skip_draft_ids,
        )
        if self.initial_fighters is not None:
            for item in self.initial_fighters:
                f = sim.fighter_by_id.get(str(item.get("id", "")))
                if f is not None:
                    f.driver.equipped_power = str(item["power"])
                    f.coins = int(item["coins"])
        else:
            for op in self.draft_ops:
                kind = op.get("op")
                fid = str(op.get("fid", ""))
                if kind == "reroll":
                    sim.reroll_power_draft(fid)
                elif kind == "select":
                    sim.select_draft_power(fid, str(op.get("power_id", "")))
        apply_replay_setup(sim, self.setup)
        if self.initial_rng_state is not None:
            ver, mt_state, gauss = self.initial_rng_state
            sim.rng.setstate((int(ver), tuple(mt_state), gauss))
        return sim

    @property
    def frame_count(self) -> int:
        return len(self.actions) + 1

    def sync_actions(self, actions: list[list[list[Any] | None]]) -> None:
        """從進行中的 ActionReplayRecorder 增量同步新錄製的 ticks。"""
        if len(actions) > len(self.actions):
            self.actions.extend(actions[len(self.actions):])

    def _step_once(self, tick_idx: int) -> None:
        """執行第 tick_idx 個動作（對應 actions[tick_idx - 1]，從 tick_idx-1 推進到 tick_idx）。"""
        row = self.actions[tick_idx - 1]
        override: dict[str, BotAction] = {}
        for i, fid in enumerate(self.fighter_ids):
            raw = row[i] if i < len(row) else None
            if raw is not None:
                override[fid] = _decode_action(raw)
        self.sim.step(override_actions=override)
        self.current_index = tick_idx
        if tick_idx % KEYFRAME_INTERVAL == 0 and tick_idx not in self.checkpoints:
            self.checkpoints[tick_idx] = pickle.dumps(self.sim, protocol=pickle.HIGHEST_PROTOCOL)

    def get_frame(self, idx: int) -> dict[str, Any]:
        total = self.frame_count
        idx = max(0, min(total - 1, int(idx)))
        if idx == self.current_index:
            return dict(self._last_snap)

        if idx < self.current_index:
            # 找 <= idx 最近的 checkpoint
            cp_idx = max(k for k in self.checkpoints if k <= idx)
            self.sim = pickle.loads(self.checkpoints[cp_idx])
            self.current_index = cp_idx
        else:
            # 若存在比目前更近且 <= idx 的 checkpoint，直接跳過去
            better = [k for k in self.checkpoints if self.current_index < k <= idx]
            if better:
                cp_idx = max(better)
                self.sim = pickle.loads(self.checkpoints[cp_idx])
                self.current_index = cp_idx

        while self.current_index < idx:
            self._step_once(self.current_index + 1)

        self._last_snap = self.sim.get_render_snapshot()
        return dict(self._last_snap)


def _noop_bot(_obs: dict[str, Any]) -> BotAction:
    return BotAction()


def load_replay_file(path: Path) -> ActionReplayPlayer:
    data = json.loads(path.read_text(encoding="utf-8"))
    return ActionReplayPlayer(data)
