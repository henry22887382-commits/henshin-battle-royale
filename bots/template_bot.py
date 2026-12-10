from __future__ import annotations

import math
from typing import Any

from bots.base_bot import BaseBot
from engine.models import ActionType, BotAction, Element, FormState
from engine.pools import ARMOR_POOL, FINISHER_POOL, POWER_POOL


class MyCustomBot(BaseBot):
    """對應完整雙向同步新規則的外部 AI 參賽範本 Bot（v3）。

    涵蓋所有新規則要點：
    1. 開局實作 draft_decide() 參與 3 選 1 海克斯 Power 抽卡與重抽策略。
    2. 遵守每秒最多 6 次主動指令的 APM 上限，對所有切換與技能加上節流。
    3. 肉身移速顯著低於變身態（8.4 vs 12.2+ m/s），僅在完全安全時主動 DETRANSFORM 回能。
    4. 販賣機操作有 0.9s（18 Tick）站樁讀條與受擊打斷暈眩風險，周遭無敵才前往投資。
    5. 撿取或抽到的 Armor / Finisher 先進背包，必須透過 SWAP_ARMOR / SWAP_FINISHER 顯式裝備；多槽 Armor 優先湊組合協同。
    6. 安全區且背包有奪取的高階 T3 Power 時，主動 SWAP_POWER 升級核心能力。
    7. 優先偷襲正在讀條（casting/switching）或退回肉身的敵人，並狩獵區域菁英怪（is_elite）。
    8. 輸出 BotAction.reason 供賽後重播（Replay）決策檢視器呈現。
    """

    def __init__(self, name: str = "MyCustomBot") -> None:
        super().__init__(name)
        self.last_transform_tick = -100
        self.last_interact_tick = -100
        self.last_swap_tick = -100
        self.last_finisher_tick = -100

    def draft_decide(self, draft_state: dict[str, Any]) -> tuple[str, str]:
        cards = draft_state.get("cards", [])
        if not cards:
            return ("SELECT", draft_state.get("equipped_power", ""))

        def _score(c: dict[str, Any]) -> float:
            return (
                c["tier"] * 2.0
                + c["atk_mult"] * 3.0
                + c["speed_mult"] * 2.0
                + (1.2 if c.get("grants_z_mobility") else 0.0)
                + (1.0 if c.get("has_special_attack") else 0.0)
            )

        best = max(cards, key=_score)
        if _score(best) < 8.5 and draft_state.get("coins", 0) >= draft_state.get("reroll_cost", 10):
            return ("REROLL", "")
        return ("SELECT", best["id"])

    def _safe_target(self, obs: dict[str, Any]) -> tuple[float, float] | None:
        me = obs["self"]
        cell = obs["cell_size"]
        r = max(0, min(4, int(me["y"] // cell)))
        c = max(0, min(4, int(me["x"] // cell)))
        if obs["grid_status"][r][c] == "SAFE":
            return None
        best = None
        best_d = 1e9
        for rr in range(5):
            for cc in range(5):
                if obs["grid_status"][rr][cc] == "SAFE":
                    cx, cy = (cc + 0.5) * cell, (rr + 0.5) * cell
                    d = math.hypot(cx - me["x"], cy - me["y"])
                    if d < best_d:
                        best_d = d
                        best = (cx, cy)
        return best or (obs["map_size"] * 0.5, obs["map_size"] * 0.5)

    def _weapon_range(self, me: dict[str, Any]) -> float:
        for aid in me["armors"]:
            a = ARMOR_POOL.get(aid)
            if a and a.changes_basic_attack:
                return max(2.4, a.attack_range * 0.88)
        return 2.5

    def decide(self, obs: dict[str, Any]) -> BotAction:
        me = obs["self"]
        tick = obs["tick"]
        escape = self._safe_target(obs)

        if me.get("casting") or me.get("switching"):
            return BotAction(reason="讀條中保持不動")

        # 1. 肉身狀態（移速較慢且一擊淘汰）：全力撤退避開敵人/怪物/崩落，達 60% 立刻再變身
        if me["form"] == FormState.HUMAN.value:
            mx, my = 0.0, 0.0
            if escape:
                mx, my = escape[0] - me["x"], escape[1] - me["y"]
            elif obs["visible_fighters"]:
                e = obs["visible_fighters"][0]
                mx, my = me["x"] - e["x"], me["y"] - e["y"]
            elif obs["visible_monsters"]:
                m = obs["visible_monsters"][0]
                mx, my = me["x"] - m["x"], me["y"] - m["y"]
            if me["energy"] >= 60.0 and (tick - self.last_transform_tick) > 6:
                self.last_transform_tick = tick
                return BotAction(move_x=mx, move_y=my, action=ActionType.TRANSFORM, reason="能量達標再變身")
            return BotAction(move_x=mx, move_y=my, reason="肉身撤退回能")

        # 2. 逃離 WARNING / DROPPED 宮格
        if escape:
            return BotAction(move_x=escape[0] - me["x"], move_y=escape[1] - me["y"], reason="逃離縮圈預告格")

        # 3. 安全區低能量：主動解除變身以 +20/s 快速回能
        if me["energy"] <= 24.0 and not obs["visible_fighters"] and not obs["visible_monsters"]:
            if (tick - self.last_transform_tick) > 20:
                self.last_transform_tick = tick
                return BotAction(action=ActionType.DETRANSFORM, reason="安全區主動解除回能")

        # 4. 發現敵人：優先追殺肉身或正在販賣機/換裝讀條的目標，多槽必殺擇優施放
        if obs["visible_fighters"]:
            targets = sorted(
                obs["visible_fighters"],
                key=lambda e: (
                    0 if e["form"] == "HUMAN" else (1 if e.get("casting") or e.get("switching") else 2),
                    math.hypot(e["x"] - me["x"], e["y"] - me["y"]),
                ),
            )
            t = targets[0]
            dx, dy = t["x"] - me["x"], t["y"] - me["y"]
            dist = math.hypot(dx, dy)
            atk_rng = self._weapon_range(me)

            # 檢查所有已裝備的 Finisher 槽位
            if me["cooldowns"]["finisher"] == 0 and (tick - self.last_finisher_tick) > 6:
                for slot_idx, fid in enumerate(me["finishers"]):
                    fin = FINISHER_POOL.get(fid)
                    if fin and me["finisher_slots_energy"] >= fin.slot_cost and dist <= max(5.0, fin.range_radius + fin.dash_distance):
                        self.last_finisher_tick = tick
                        return BotAction(
                            move_x=dx, move_y=dy, aim_x=dx, aim_y=dy,
                            action=ActionType.FINISHER, slot_index=slot_idx,
                            reason=f"施放槽{slot_idx + 1}必殺:{fin.name}",
                        )
            if dist <= 10.0 and me["cooldowns"]["power_active"] == 0:
                return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, action=ActionType.POWER_ACTIVE, reason="啟動Power主動技")
            if dist <= atk_rng and me["cooldowns"]["attack"] == 0:
                return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, action=ActionType.ATTACK, reason=f"依射程普攻:{t['name']}")
            return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, reason=f"追擊:{t['name']}")

        # 5. 非戰鬥時：優先將背包中的新必殺/武裝裝備進空槽（6 Tick 切換讀條），或安全更換高階 Power
        if (tick - self.last_swap_tick) > 20:
            cur_p = POWER_POOL.get(me["power"])
            if me["bag_powers"] and not obs["visible_monsters"] and cur_p and cur_p.tier < 3:
                best_bp = max(me["bag_powers"], key=lambda pid: POWER_POOL[pid].tier if pid in POWER_POOL else 0)
                if best_bp in POWER_POOL and POWER_POOL[best_bp].tier > cur_p.tier:
                    self.last_swap_tick = tick
                    return BotAction(
                        action=ActionType.SWAP_POWER,
                        item_id=best_bp,
                        reason=f"安全區更換高階Power:{best_bp}",
                    )
            if me["bag_finishers"] and len(me["finishers"]) < me["finisher_slots"]:
                self.last_swap_tick = tick
                return BotAction(
                    action=ActionType.SWAP_FINISHER,
                    item_id=me["bag_finishers"][0],
                    slot_index=len(me["finishers"]),
                    reason="裝備背包必殺至空槽",
                )
            if me["bag_armors"] and len(me["armors"]) < me["armor_slots"]:
                # 優先挑選不同分類的武裝以觸發多槽組合協同（攻守一體/空戰突襲）
                equipped_cats = {ARMOR_POOL[a].category for a in me["armors"] if a in ARMOR_POOL}
                cand = sorted(
                    me["bag_armors"],
                    key=lambda aid: (
                        0 if (aid in ARMOR_POOL and ARMOR_POOL[aid].category not in equipped_cats) else 1,
                        -(ARMOR_POOL[aid].tier if aid in ARMOR_POOL else 0),
                    ),
                )[0]
                self.last_swap_tick = tick
                return BotAction(
                    action=ActionType.SWAP_ARMOR,
                    item_id=cand,
                    slot_index=len(me["armors"]),
                    reason=f"裝備背包武裝湊組合:{cand}",
                )

        # 6. 撿取附近掉落物
        if obs["visible_drops"]:
            d0 = min(obs["visible_drops"], key=lambda d: math.hypot(d["x"] - me["x"], d["y"] - me["y"]))
            dist = math.hypot(d0["x"] - me["x"], d0["y"] - me["y"])
            if dist <= 2.9 and (tick - self.last_interact_tick) > 4:
                self.last_interact_tick = tick
                return BotAction(action=ActionType.INTERACT, interact_kind="PICKUP", reason=f"撿取:{d0['item_id']}")
            if dist <= 16.0:
                return BotAction(move_x=d0["x"] - me["x"], move_y=d0["y"] - me["y"], reason="前往撿裝")

        # 7. 周遭無敵且有金幣：安全操作販賣機（擴槽 > 強化 Power > 抽獎）
        if obs["visible_vending_machines"] and me["coins"] >= 20:
            vm = min(obs["visible_vending_machines"], key=lambda v: math.hypot(v["x"] - me["x"], v["y"] - me["y"]))
            dist = math.hypot(vm["x"] - me["x"], vm["y"] - me["y"])
            if dist <= 4.0 and (tick - self.last_interact_tick) > 22:
                self.last_interact_tick = tick
                if me["coins"] >= 40 and (me["finisher_slots"] < 2 or me["armor_slots"] < 2):
                    return BotAction(action=ActionType.INTERACT, interact_kind="UPGRADE_DRIVER", reason="販賣機擴充槽位")
                if me["coins"] >= 30 and me["power_level"] < 3:
                    return BotAction(action=ActionType.INTERACT, interact_kind="UPGRADE_POWER", reason="販賣機強化Power")
                return BotAction(action=ActionType.INTERACT, interact_kind="DRAW_ITEM", reason="販賣機抽獎")
            if dist <= 20.0:
                return BotAction(move_x=vm["x"] - me["x"], move_y=vm["y"] - me["y"], reason="前往販賣機")

        # 8. 能量充裕時打附近怪（優先區域菁英怪）
        if obs["visible_monsters"] and me["energy"] > 40.0:
            cands = [m for m in obs["visible_monsters"] if not m["is_boss"] or me["energy"] >= 65.0]
            if cands:
                m = min(cands, key=lambda x: (0 if x.get("is_elite") else 1, math.hypot(x["x"] - me["x"], x["y"] - me["y"])))
                dx, dy = m["x"] - me["x"], m["y"] - me["y"]
                dist = math.hypot(dx, dy)
                atk_rng = self._weapon_range(me)
                if dist <= atk_rng and me["cooldowns"]["attack"] == 0:
                    return BotAction(move_x=-dy, move_y=dx, aim_x=dx, aim_y=dy, action=ActionType.ATTACK, reason="狩獵菁英/野怪")
                return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, reason="接近野怪")

        # 9. 預設往地圖中央推進
        half = obs["map_size"] * 0.5
        return BotAction(move_x=half - me["x"], move_y=half - me["y"], reason="向中心巡邏")
