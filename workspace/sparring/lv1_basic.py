"""Lv1 官方陪練：基礎縮圈、肉身變身、撿裝與普攻。"""
from __future__ import annotations

import math
from typing import Any

from arena_sdk import ActionType, BaseArenaBot, BotAction, run_bot


def _safe_target(obs: dict[str, Any]) -> tuple[float, float]:
    me = obs["self"]
    cell = obs.get("cell_size", 100.0)
    gs = obs.get("grid_status", [])
    best, best_d = (250.0, 250.0), 1e18
    for r, row in enumerate(gs):
        for c, st in enumerate(row):
            if st == "SAFE":
                cx, cy = (c + 0.5) * cell, (r + 0.5) * cell
                d = (cx - me["x"]) ** 2 + (cy - me["y"]) ** 2
                if d < best_d:
                    best_d = d
                    best = (cx, cy)
    return best


class Lv1BasicBot(BaseArenaBot):
    name = "Lv1_Basic"

    def decide(self, obs: dict[str, Any]) -> BotAction:
        me = obs["self"]
        mx, my = me["x"], me["y"]
        cell = obs.get("cell_size", 100.0)
        gs = obs.get("grid_status", [])
        r = max(0, min(4, int(my // cell)))
        c = max(0, min(4, int(mx // cell)))
        in_danger = gs and gs[r][c] != "SAFE"

        # 1. 縮圈優先撤回安全區
        if in_danger:
            sx, sy = _safe_target(obs)
            dx, dy = sx - mx, sy - my
            if me["form"] == "HUMAN" and me["energy"] >= 60.0:
                return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, action=ActionType.TRANSFORM, reason="safe_transform")
            return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, action=ActionType.NONE, reason="escape_zone")

        # 2. 肉身回滿 60% 立刻變身
        if me["form"] == "HUMAN":
            sx, sy = _safe_target(obs)
            dx, dy = sx - mx, sy - my
            if me["energy"] >= 60.0:
                return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, action=ActionType.TRANSFORM, reason="retransform")
            return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, action=ActionType.NONE, reason="human_regen")

        # 3. 裝備背包空槽
        if me.get("bag_armors") and len(me["armors"]) < me["armor_slots"]:
            return BotAction(action=ActionType.SWAP_ARMOR, slot_index=len(me["armors"]), item_id=me["bag_armors"][0], reason="equip_armor")
        if me.get("bag_finishers") and len(me["finishers"]) < me["finisher_slots"]:
            return BotAction(action=ActionType.SWAP_FINISHER, slot_index=len(me["finishers"]), item_id=me["bag_finishers"][0], reason="equip_fin")

        # 4. 拾取附近掉落物
        drops = obs.get("visible_drops", [])
        if drops:
            nd = min(drops, key=lambda d: (d["x"] - mx) ** 2 + (d["y"] - my) ** 2)
            dx, dy = nd["x"] - mx, nd["y"] - my
            dist = math.hypot(dx, dy)
            if dist <= 2.4:
                return BotAction(aim_x=dx or 1.0, aim_y=dy, action=ActionType.INTERACT, interact_kind="PICKUP", reason="pickup")
            if dist <= 18.0:
                return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, reason="to_drop")

        # 5. 攻擊視野內敵人或小怪
        enemies = obs.get("visible_fighters", [])
        if enemies:
            t = min(enemies, key=lambda e: (e["x"] - mx) ** 2 + (e["y"] - my) ** 2)
            dx, dy = t["x"] - mx, t["y"] - my
            dist = math.hypot(dx, dy)
            act = ActionType.ATTACK if dist <= 12.0 and me["cooldowns"]["attack"] == 0 else ActionType.NONE
            return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, action=act, reason="fight_enemy")

        monsters = [m for m in obs.get("visible_monsters", []) if not m.get("is_boss")]
        if monsters:
            m = min(monsters, key=lambda e: (e["x"] - mx) ** 2 + (e["y"] - my) ** 2)
            dx, dy = m["x"] - mx, m["y"] - my
            dist = math.hypot(dx, dy)
            act = ActionType.ATTACK if dist <= 10.0 and me["cooldowns"]["attack"] == 0 else ActionType.NONE
            return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, action=act, reason="farm_mob")

        # 6. 朝安全區中心巡邏
        dx, dy = 250.0 - mx, 250.0 - my
        return BotAction(move_x=dx, move_y=dy, aim_x=dx or 1.0, aim_y=dy, reason="patrol_center")


if __name__ == "__main__":
    run_bot(Lv1BasicBot)
