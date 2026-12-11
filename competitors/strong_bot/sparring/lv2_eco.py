"""Lv2 官方陪練：經濟投資流（找販賣機抽獎、擴槽、升級 Lv.3 解鎖特殊形態、多槽必殺）。"""
from __future__ import annotations

import math
from typing import Any

from arena_sdk import ActionType, BaseArenaBot, BotAction, FINISHER_DATA, run_bot


class Lv2EcoBot(BaseArenaBot):
    name = "Lv2_Eco"

    def draft_decide(self, draft_state: dict[str, Any]) -> dict[str, Any]:
        cards = draft_state.get("cards", [])
        if not cards:
            return {"decision": "SELECT", "power_id": ""}
        best = max(cards, key=lambda c: (c.get("tier", 1) * 2.0 + c.get("atk_mult", 1.0) + c.get("def_mult", 1.0)))
        if best.get("tier", 1) < 2 and draft_state.get("coins", 0) >= 20 and draft_state.get("reroll_count", 0) == 0:
            return {"decision": "REROLL", "power_id": ""}
        return {"decision": "SELECT", "power_id": best["id"]}

    def decide(self, obs: dict[str, Any]) -> BotAction:
        me = obs["self"]
        mx, my = me["x"], me["y"]
        cell = obs.get("cell_size", 100.0)
        gs = obs.get("grid_status", [])
        r = max(0, min(4, int(my // cell)))
        c = max(0, min(4, int(mx // cell)))

        # 1. 縮圈優先撤離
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
            return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, reason="safe_move")

        if me["form"] == "HUMAN":
            if me["energy"] >= 60.0:
                return BotAction(action=ActionType.TRANSFORM, reason="retransform")
            enemies = obs.get("visible_fighters", [])
            if enemies:
                e = min(enemies, key=lambda x: (x["x"] - mx) ** 2 + (x["y"] - my) ** 2)
                return BotAction(move_x=mx - e["x"], move_y=my - e["y"], aim_x=mx - e["x"], aim_y=my - e["y"], reason="human_flee")
            return BotAction(move_x=250.0 - mx, move_y=250.0 - my, reason="human_safe")

        # 2. 解鎖並開啟特殊形態
        if me.get("special_form_unlocked") and not me.get("special_form_active") and me["energy"] >= 45.0:
            return BotAction(action=ActionType.SPECIAL_FORM, reason="special_form")

        # 3. 裝備空槽
        if me.get("bag_armors") and len(me["armors"]) < me["armor_slots"]:
            return BotAction(action=ActionType.SWAP_ARMOR, slot_index=len(me["armors"]), item_id=me["bag_armors"][0], reason="equip_armor")
        if me.get("bag_finishers") and len(me["finishers"]) < me["finisher_slots"]:
            return BotAction(action=ActionType.SWAP_FINISHER, slot_index=len(me["finishers"]), item_id=me["bag_finishers"][0], reason="equip_fin")

        # 4. 沒有敵人逼近時，主動前往最近安全販賣機投資（抽裝備 / 擴槽 / 升 Lv.3）
        enemies = obs.get("visible_fighters", [])
        near_enemy = min(enemies, key=lambda x: (x["x"] - mx) ** 2 + (x["y"] - my) ** 2) if enemies else None
        enemy_dist = math.hypot(near_enemy["x"] - mx, near_enemy["y"] - my) if near_enemy else 999.0
        costs = me.get("shop_costs") or {"draw": 25, "upgrade_power": 50, "upgrade_driver": 55}
        coins = me.get("coins", 0)

        want_shop = None
        if len(me["armors"]) == 0 and coins >= costs.get("draw", 25):
            want_shop = "DRAW_ITEM"
        elif me["power_level"] < 3 and coins >= costs.get("upgrade_power", 50):
            want_shop = "UPGRADE_POWER"
        elif (me["armor_slots"] < 2 or me["finisher_slots"] < 2) and coins >= costs.get("upgrade_driver", 55):
            want_shop = "UPGRADE_DRIVER"
        elif coins >= costs.get("draw", 25) and (len(me["armors"]) < me["armor_slots"] or len(me["finishers"]) < me["finisher_slots"]):
            want_shop = "DRAW_ITEM"
        elif (len(me.get("bag_armors", [])) >= 2 or len(me.get("bag_finishers", [])) >= 2):
            want_shop = "SELL_EXTRA"

        if want_shop and enemy_dist > 16.0:
            vms = obs.get("known_vending_machines", []) or obs.get("visible_vending_machines", [])
            safe_vms = [v for v in vms if not gs or gs[max(0, min(4, int(v["y"] // cell)))][max(0, min(4, int(v["x"] // cell)))] == "SAFE"]
            if safe_vms:
                vm = min(safe_vms, key=lambda v: (v["x"] - mx) ** 2 + (v["y"] - my) ** 2)
                dx, dy = vm["x"] - mx, vm["y"] - my
                if math.hypot(dx, dy) <= 4.2:
                    return BotAction(action=ActionType.INTERACT, interact_kind=want_shop, reason=f"vm_{want_shop}")
                return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, reason="to_vm")

        # 5. 交戰：主動技 + 必殺 + 普攻
        if near_enemy:
            dx, dy = near_enemy["x"] - mx, near_enemy["y"] - my
            if enemy_dist <= 9.0 and me["finishers"] and me["cooldowns"]["finisher"] == 0:
                for si, fid in enumerate(me["finishers"]):
                    sc = FINISHER_DATA.get(fid, {}).get("slot_cost", 1.0)
                    if me["finisher_slots_energy"] >= sc:
                        return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, action=ActionType.FINISHER, slot_index=si, reason="cast_fin")
            if enemy_dist <= 10.0 and me["cooldowns"]["power_active"] == 0:
                return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, action=ActionType.POWER_ACTIVE, reason="power_q")
            act = ActionType.ATTACK if enemy_dist <= 14.0 and me["cooldowns"]["attack"] == 0 else ActionType.NONE
            return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, action=act, reason="engage")

        # 6. 刷野怪存金幣
        mobs = [m for m in obs.get("visible_monsters", []) if not m.get("is_boss")]
        if mobs:
            m = min(mobs, key=lambda x: (x["x"] - mx) ** 2 + (x["y"] - my) ** 2)
            dx, dy = m["x"] - mx, m["y"] - my
            act = ActionType.ATTACK if math.hypot(dx, dy) <= 11.0 and me["cooldowns"]["attack"] == 0 else ActionType.NONE
            return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, action=act, reason="farm_coins")

        # 7. 撿掉落物或去中央
        drops = obs.get("visible_drops", [])
        if drops:
            d0 = min(drops, key=lambda d: (d["x"] - mx) ** 2 + (d["y"] - my) ** 2)
            dx, dy = d0["x"] - mx, d0["y"] - my
            if math.hypot(dx, dy) <= 2.4:
                return BotAction(action=ActionType.INTERACT, interact_kind="PICKUP", reason="pickup")
            return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, reason="to_drop")

        dx, dy = 250.0 - mx, 250.0 - my
        return BotAction(move_x=dx, move_y=dy, aim_x=dx or 1.0, aim_y=dy, reason="roam")


if __name__ == "__main__":
    run_bot(Lv2EcoBot)
