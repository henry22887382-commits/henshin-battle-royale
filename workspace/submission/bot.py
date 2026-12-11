"""《變身大亂鬥》參賽選手唯一提交檔 (submission/bot.py)

規則提醒：
1. 只能從 `arena_sdk` 與 Python 標準函式庫匯入（嚴禁聯網、子進程、或直接引用引擎內部）。
2. `decide(obs)` 每 Tick 限時 20ms；單局累計超時達 30 次將判失格。
3. 使用 `python local_bench.py --bot submission/bot.py --matches 10 --telemetry` 進行本地跑分與遙測。
"""
from __future__ import annotations

import math
from typing import Any

from arena_sdk import ActionType, ARMOR_DATA, BaseArenaBot, BotAction, FINISHER_DATA, POWER_DATA, run_bot


class MySubmissionBot(BaseArenaBot):
    name = "MySubmissionBot"

    def on_init(self, fighter_id: str, static_map: dict[str, Any]) -> None:
        super().on_init(fighter_id, static_map)
        self.vending_machines = static_map.get("vending_machines", [])

    def draft_decide(self, draft_state: dict[str, Any]) -> dict[str, Any]:
        cards = draft_state.get("cards", [])
        if not cards:
            return {"decision": "SELECT", "power_id": ""}
        best = max(cards, key=lambda c: (c.get("tier", 1), c.get("atk_mult", 1.0) + c.get("speed_mult", 1.0)))
        return {"decision": "SELECT", "power_id": best["id"]}

    def decide(self, obs: dict[str, Any]) -> BotAction:
        me = obs["self"]
        mx, my = me["x"], me["y"]
        cell = obs.get("cell_size", 100.0)
        gs = obs.get("grid_status", [])
        r = max(0, min(4, int(my // cell)))
        c = max(0, min(4, int(mx // cell)))

        # 1. 若所在宮格即將崩塌，往最近安全格撤離
        if gs and gs[r][c] != "SAFE":
            best, bd = (250.0, 250.0), 1e18
            for rr, row in enumerate(gs):
                for cc, st in enumerate(row):
                    if st == "SAFE":
                        cx, cy = (cc + 0.5) * cell, (rr + 0.5) * cell
                        d = (cx - mx) ** 2 + (cy - my) ** 2
                        if d < bd:
                            bd, best = d, (cx, cy)
            dx, dy = best[0] - mx, best[1] - my
            return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, reason="escape_collapse")

        # 2. 肉身狀態能量達 60% 立刻變身
        if me["form"] == "HUMAN":
            if me["energy"] >= 60.0:
                return BotAction(action=ActionType.TRANSFORM, reason="transform")
            return BotAction(move_x=250.0 - mx, move_y=250.0 - my, reason="human_regen")

        # 3. 裝備空槽
        if me.get("bag_armors") and len(me["armors"]) < me["armor_slots"]:
            return BotAction(action=ActionType.SWAP_ARMOR, slot_index=len(me["armors"]), item_id=me["bag_armors"][0], reason="equip_armor")
        if me.get("bag_finishers") and len(me["finishers"]) < me["finisher_slots"]:
            return BotAction(action=ActionType.SWAP_FINISHER, slot_index=len(me["finishers"]), item_id=me["bag_finishers"][0], reason="equip_fin")

        # 4. 追擊並攻擊視野內最近敵人
        enemies = obs.get("visible_fighters", [])
        if enemies:
            t = min(enemies, key=lambda e: (e["x"] - mx) ** 2 + (e["y"] - my) ** 2)
            dx, dy = t["x"] - mx, t["y"] - my
            dist = math.hypot(dx, dy)
            if dist <= 9.0 and me["finishers"] and me["cooldowns"]["finisher"] == 0:
                for si, fid in enumerate(me["finishers"]):
                    if me["finisher_slots_energy"] >= FINISHER_DATA.get(fid, {}).get("slot_cost", 1.0):
                        return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, action=ActionType.FINISHER, slot_index=si, reason="finisher")
            if dist <= 10.0 and me["cooldowns"]["power_active"] == 0:
                return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, action=ActionType.POWER_ACTIVE, reason="power_active")
            act = ActionType.ATTACK if dist <= 12.0 and me["cooldowns"]["attack"] == 0 else ActionType.NONE
            return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, action=act, reason="attack_enemy")

        # 5. 刷怪與拾取掉落物
        drops = obs.get("visible_drops", [])
        if drops:
            d0 = min(drops, key=lambda d: (d["x"] - mx) ** 2 + (d["y"] - my) ** 2)
            dx, dy = d0["x"] - mx, d0["y"] - my
            if math.hypot(dx, dy) <= 2.4:
                return BotAction(action=ActionType.INTERACT, interact_kind="PICKUP", reason="pickup")
            return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, reason="to_drop")

        mobs = [m for m in obs.get("visible_monsters", []) if not m.get("is_boss")]
        if mobs:
            m = min(mobs, key=lambda x: (x["x"] - mx) ** 2 + (x["y"] - my) ** 2)
            dx, dy = m["x"] - mx, m["y"] - my
            act = ActionType.ATTACK if math.hypot(dx, dy) <= 10.0 and me["cooldowns"]["attack"] == 0 else ActionType.NONE
            return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, action=act, reason="farm_mob")

        dx, dy = 250.0 - mx, 250.0 - my
        return BotAction(move_x=dx, move_y=dy, aim_x=dx or 1.0, aim_y=dy, reason="to_center")


if __name__ == "__main__":
    run_bot(MySubmissionBot)
