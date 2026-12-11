"""Lv3 官方陪練：高階戰術流（彈道/預警閃避、偷襲讀條、空投爭奪、Z軸機動、預判射擊與經濟投資）。"""
from __future__ import annotations

import math
from typing import Any

from arena_sdk import ActionType, ARMOR_DATA, BaseArenaBot, BotAction, FINISHER_DATA, run_bot


class Lv3TacticalBot(BaseArenaBot):
    name = "Lv3_Tactical"

    def draft_decide(self, draft_state: dict[str, Any]) -> dict[str, Any]:
        cards = draft_state.get("cards", [])
        if not cards:
            return {"decision": "SELECT", "power_id": ""}
        def score(c: dict[str, Any]) -> float:
            return (
                c.get("tier", 1) * 3.0
                + c.get("atk_mult", 1.0) * 1.4
                + c.get("speed_mult", 1.0) * 1.2
                + (1.2 if c.get("grants_z_mobility") else 0.0)
                + (0.8 if c.get("has_special_attack") else 0.0)
            )
        best = max(cards, key=score)
        if score(best) < 7.2 and draft_state.get("coins", 0) >= 20 and draft_state.get("reroll_count", 0) < 2:
            return {"decision": "REROLL", "power_id": ""}
        return {"decision": "SELECT", "power_id": best["id"]}

    def _safe_cell_center(self, obs: dict[str, Any]) -> tuple[float, float]:
        me = obs["self"]
        cell = obs.get("cell_size", 100.0)
        gs = obs.get("grid_status", [])
        best, bd = (250.0, 250.0), 1e18
        for r, row in enumerate(gs):
            for c, st in enumerate(row):
                if st == "SAFE":
                    cx, cy = (c + 0.5) * cell, (r + 0.5) * cell
                    d = (cx - me["x"]) ** 2 + (cy - me["y"]) ** 2
                    if d < bd:
                        bd, best = d, (cx, cy)
        return best

    def decide(self, obs: dict[str, Any]) -> BotAction:
        me = obs["self"]
        mx, my = me["x"], me["y"]
        cell = obs.get("cell_size", 100.0)
        gs = obs.get("grid_status", [])
        r = max(0, min(4, int(my // cell)))
        c = max(0, min(4, int(mx // cell)))

        # 1. 閃避延遲預警圈（聖裁落雷 / BOSS / 菁英重砸 / 汽車引信）
        for w in obs.get("visible_warnings", []):
            dx, dy = mx - w["x"], my - w["y"]
            dist = math.hypot(dx, dy)
            if dist <= w["r"] + 1.2:
                ex, ey = (dx / dist, dy / dist) if dist > 0.05 else (1.0, 0.0)
                act = ActionType.DODGE if me["form"] == "TRANSFORMED" and me["cooldowns"]["dodge"] == 0 and w["eta_ticks"] <= 10 else ActionType.NONE
                return BotAction(move_x=ex, move_y=ey, aim_x=ex, aim_y=ey, action=act, reason="dodge_warn")

        # 2. 閃避逼近的敵方飛行道具
        if me["form"] == "TRANSFORMED":
            for p in obs.get("visible_projectiles", []):
                if p["owner_id"] == me["id"]:
                    continue
                rx, ry = mx - p["x"], my - p["y"]
                dist = math.hypot(rx, ry)
                if dist <= 8.0:
                    dot = rx * p["vx"] + ry * p["vy"]
                    if dot > 0.0:
                        # 垂直彈道橫移躲避
                        pv = math.hypot(p["vx"], p["vy"]) or 1.0
                        sx, sy = -p["vy"] / pv, p["vx"] / pv
                        act = ActionType.DODGE if dist <= 4.0 and me["cooldowns"]["dodge"] == 0 else ActionType.NONE
                        return BotAction(move_x=sx, move_y=sy, aim_x=-rx, aim_y=-ry, action=act, reason="dodge_proj")

        # 3. 縮圈保命
        if gs and gs[r][c] != "SAFE":
            sx, sy = self._safe_cell_center(obs)
            dx, dy = sx - mx, sy - my
            if me["form"] == "TRANSFORMED" and me["has_z_mobility"] and me["z_layer"] == 0 and gs[r][c] == "WARNING":
                return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, action=ActionType.Z_MOBILITY, reason="air_escape")
            return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, reason="zone_escape")

        # 4. 雙層變身循環
        enemies = obs.get("visible_fighters", [])
        near_enemy = min(enemies, key=lambda e: (e["x"] - mx) ** 2 + (e["y"] - my) ** 2) if enemies else None
        enemy_dist = math.hypot(near_enemy["x"] - mx, near_enemy["y"] - my) if near_enemy else 999.0

        if me["form"] == "HUMAN":
            if me["energy"] >= 60.0:
                return BotAction(action=ActionType.TRANSFORM, reason="invuln_retransform")
            if near_enemy:
                dx, dy = mx - near_enemy["x"], my - near_enemy["y"]
                return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, reason="human_kite")
            sx, sy = self._safe_cell_center(obs)
            return BotAction(move_x=sx - mx, move_y=sy - my, reason="human_hide")

        # 低能安全時主動退肉身回能
        if me["energy"] <= 20.0 and enemy_dist > 28.0 and not obs.get("visible_monsters"):
            return BotAction(action=ActionType.DETRANSFORM, reason="safe_regen")

        if me.get("special_form_unlocked") and not me.get("special_form_active") and me["energy"] >= 45.0:
            return BotAction(action=ActionType.SPECIAL_FORM, reason="special_awake")

        # 5. 安全裝備空槽
        if enemy_dist > 14.0:
            if me.get("bag_armors") and len(me["armors"]) < me["armor_slots"]:
                return BotAction(action=ActionType.SWAP_ARMOR, slot_index=len(me["armors"]), item_id=me["bag_armors"][0], reason="equip_armor")
            if me.get("bag_finishers") and len(me["finishers"]) < me["finisher_slots"]:
                return BotAction(action=ActionType.SWAP_FINISHER, slot_index=len(me["finishers"]), item_id=me["bag_finishers"][0], reason="equip_fin")

        # 6. 高優先交戰：偷襲讀條／肉身／低血量敵人，附帶速度預判瞄準
        if near_enemy:
            lead_t = min(8.0, enemy_dist * 0.25)
            aim_x = (near_enemy["x"] + near_enemy.get("vx", 0.0) * lead_t) - mx
            aim_y = (near_enemy["y"] + near_enemy.get("vy", 0.0) * lead_t) - my
            # 計算武器最佳射程
            best_rng = 5.0
            for aid in me["armors"]:
                best_rng = max(best_rng, ARMOR_DATA.get(aid, {}).get("attack_range", 5.0))
            if enemy_dist <= 11.0 and me["finishers"] and me["cooldowns"]["finisher"] == 0:
                for si, fid in enumerate(me["finishers"]):
                    sc = FINISHER_DATA.get(fid, {}).get("slot_cost", 1.0)
                    if me["finisher_slots_energy"] >= sc:
                        return BotAction(move_x=aim_x, move_y=aim_y, aim_x=aim_x, aim_y=aim_y, action=ActionType.FINISHER, slot_index=si, reason="finisher_burst")
            if me["has_z_mobility"] and me["z_layer"] == 0 and enemy_dist <= 10.0 and near_enemy["z_layer"] == 0:
                return BotAction(move_x=aim_x, move_y=aim_y, aim_x=aim_x, aim_y=aim_y, action=ActionType.Z_MOBILITY, reason="z_advantage")
            if enemy_dist <= 12.0 and me["cooldowns"]["power_active"] == 0:
                return BotAction(move_x=aim_x, move_y=aim_y, aim_x=aim_x, aim_y=aim_y, action=ActionType.POWER_ACTIVE, reason="power_active")
            # 保持武器理想射程風箏或貼臉
            if best_rng >= 10.0 and enemy_dist < best_rng * 0.6:
                mvx, mvy = -aim_x, -aim_y
            else:
                mvx, mvy = aim_x, aim_y
            act = ActionType.ATTACK if enemy_dist <= best_rng + 2.5 and me["cooldowns"]["attack"] == 0 else ActionType.NONE
            return BotAction(move_x=mvx, move_y=mvy, aim_x=aim_x, aim_y=aim_y, action=act, reason="tactical_fight")

        # 7. 搶奪已落地空投或拾取掉落物
        drops = obs.get("visible_drops", [])
        if drops:
            d0 = min(drops, key=lambda d: (d["x"] - mx) ** 2 + (d["y"] - my) ** 2)
            dx, dy = d0["x"] - mx, d0["y"] - my
            if math.hypot(dx, dy) <= 2.4:
                return BotAction(action=ActionType.INTERACT, interact_kind="PICKUP", reason="pickup")
            return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, reason="to_drop")

        for a in obs.get("airdrops", []):
            if a["landed"] or a["eta_ticks"] <= 100:
                dx, dy = a["x"] - mx, a["y"] - my
                if math.hypot(dx, dy) <= 120.0:
                    return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, reason="contest_airdrop")

        # 8. 經濟投資（販賣機）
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

        if want_shop:
            vms = obs.get("known_vending_machines", [])
            safe_vms = [v for v in vms if not gs or gs[max(0, min(4, int(v["y"] // cell)))][max(0, min(4, int(v["x"] // cell)))] == "SAFE"]
            if safe_vms:
                vm = min(safe_vms, key=lambda v: (v["x"] - mx) ** 2 + (v["y"] - my) ** 2)
                dx, dy = vm["x"] - mx, vm["y"] - my
                if math.hypot(dx, dy) <= 4.2:
                    return BotAction(action=ActionType.INTERACT, interact_kind=want_shop, reason=f"vm_{want_shop}")
                return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, reason="to_vm")

        # 9. 刷怪發育
        mobs = [m for m in obs.get("visible_monsters", []) if not m.get("is_boss") or me["power_level"] >= 2]
        if mobs:
            m = min(mobs, key=lambda x: (x["x"] - mx) ** 2 + (x["y"] - my) ** 2)
            dx, dy = m["x"] - mx, m["y"] - my
            act = ActionType.ATTACK if math.hypot(dx, dy) <= 10.0 and me["cooldowns"]["attack"] == 0 else ActionType.NONE
            return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, action=act, reason="farm_pve")

        sx, sy = self._safe_cell_center(obs)
        return BotAction(move_x=sx - mx, move_y=sy - my, aim_x=sx - mx or 1.0, aim_y=sy - my, reason="patrol")


if __name__ == "__main__":
    run_bot(Lv3TacticalBot)
