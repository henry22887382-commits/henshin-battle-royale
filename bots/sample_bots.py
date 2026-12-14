from __future__ import annotations

import math
import random
from typing import Any

from bots.base_bot import BaseBot
from engine.models import ActionType, BotAction, Element, FormState
from engine.pools import ARMOR_POOL, FINISHER_POOL, POWER_POOL


def _norm(dx: float, dy: float) -> tuple[float, float]:
    d = math.hypot(dx, dy)
    if d < 1e-4:
        return 0.0, 0.0
    return dx / d, dy / d


def _move_toward(sx: float, sy: float, tx: float, ty: float) -> tuple[float, float]:
    return _norm(tx - sx, ty - sy)


class SmartBaseBot(BaseBot):
    """具備完整生存優先級、主動避障、拉距打怪、延遲防抖與全技能調用的戰術 Bot 基底。"""

    def __init__(self, name: str, seed: int = 1) -> None:
        super().__init__(name)
        self.rng = random.Random(seed)
        self.patrol_target: tuple[float, float] | None = None
        self.last_pos: tuple[float, float] | None = None
        self.stuck_ticks = 0
        self.detour_ticks = 0
        self.detour_dir: tuple[float, float] = (0.0, 0.0)
        # 針對 3-Tick 人腦延遲的狀態切換與技能防抖計時器
        self.last_swapped_tick = -100
        self.last_mode_switch_tick = -100
        self.last_special_tick = -100
        self.last_transform_tick = -100
        self.last_interact_tick = -100
        self.last_dodge_tick = -100
        self.last_finisher_tick = -100
        self.last_power_active_tick = -100
        self.last_z_tick = -100

    def draft_decide(self, draft_state: dict[str, Any]) -> tuple[str, str]:
        """開局海克斯 Power 3 選 1 評估：優先選擇高階、高攻速或具 Z 軸機動的 Power。"""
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

    # ------------------------------------------------------------------
    # 裝備與射程評估
    # ------------------------------------------------------------------
    def _primary_weapon(self, me: dict[str, Any]):
        for aid in me["armors"]:
            a = ARMOR_POOL.get(aid)
            if a and a.changes_basic_attack:
                return a
        return None

    def _effective_attack_range(self, me: dict[str, Any]) -> float:
        mode = me["attack_mode"]
        if mode == "POWER":
            p = POWER_POOL.get(me["power"])
            if p and p.has_special_attack:
                return max(2.4, p.special_attack_range * 0.88)
        if mode == "ARMOR":
            w = self._primary_weapon(me)
            if w:
                return max(2.4, w.attack_range * 0.88)
        p = POWER_POOL.get(me["power"])
        bonus = p.melee_range_bonus if p else 0.0
        return 2.4 + bonus * 0.85

    def _armor_score(self, armor_id: str) -> int:
        a = ARMOR_POOL.get(armor_id)
        if not a:
            return 0
        # 催眠笛偏控場，若作為主武打怪效率低，略降分以便拿到輸出裝時優先替換
        dmg_bonus = -5 if a.id == "hypnosis_flute" else int(a.attack_damage * 0.4)
        return (
            a.tier * 14
            + (4 if a.changes_basic_attack else 0)
            + (7 if a.has_armor_finisher else 0)
            + (4 if a.is_3d_ranged else 0)
            + (5 if a.projectile_immune else 0)
            + (3 if a.grants_z_mobility else 0)
            + dmg_bonus
        )

    def _finisher_score(self, fin_id: str) -> int:
        f = FINISHER_POOL.get(fin_id)
        if not f:
            return 0
        return (24 if f.is_high_tier else 10) + int(f.damage * 0.35)

    def _better_bag_armor(self, me: dict[str, Any]) -> tuple[str, int] | None:
        if not me["bag_armors"]:
            return None
        if len(me["armors"]) < me["armor_slots"]:
            best_bag = max(me["bag_armors"], key=self._armor_score)
            return best_bag, len(me["armors"])
        worst_slot = min(range(len(me["armors"])), key=lambda i: self._armor_score(me["armors"][i]))
        worst_score = self._armor_score(me["armors"][worst_slot])
        best_bag = max(me["bag_armors"], key=self._armor_score)
        if self._armor_score(best_bag) > worst_score + 1:
            return best_bag, worst_slot
        return None

    def _better_bag_finisher(self, me: dict[str, Any]) -> tuple[str, int] | None:
        if not me["bag_finishers"]:
            return None
        if len(me["finishers"]) < me["finisher_slots"]:
            best_bag = max(me["bag_finishers"], key=self._finisher_score)
            return best_bag, len(me["finishers"])
        worst_slot = min(range(len(me["finishers"])), key=lambda i: self._finisher_score(me["finishers"][i]))
        worst_score = self._finisher_score(me["finishers"][worst_slot])
        best_bag = max(me["bag_finishers"], key=self._finisher_score)
        if self._finisher_score(best_bag) > worst_score + 1:
            return best_bag, worst_slot
        return None

    def _usable_finisher_slot(self, me: dict[str, Any], dist: float, target: dict[str, Any] | None = None) -> int | None:
        """從已裝備的 Finisher 槽位（1~3 槽）中挑選最適合當前距離與目標狀態的槽位。"""
        if me["cooldowns"]["finisher"] > 0:
            return None
        best_idx = None
        best_val = -1
        t_defending = bool(target and target.get("defending"))
        for idx, fid in enumerate(me["finishers"]):
            f = FINISHER_POOL.get(fid)
            if not f or me["finisher_slots_energy"] < f.slot_cost:
                continue
            in_range = False
            if f.freeze_time_ticks > 0 and dist <= 16.0:
                in_range = True
            elif f.id == "assassin_art" and dist <= 16.0:
                in_range = True
            elif f.id == "divine_judgment" and dist <= 20.0:
                in_range = True
            elif f.id == "ki_fist" and dist <= 12.0:
                in_range = True
            else:
                eff_r = f.range_radius + f.dash_distance * 0.7
                if dist <= max(4.5, eff_r):
                    in_range = True
            if not in_range:
                continue
            val = self._finisher_score(fid)
            if f.ignores_defense and t_defending:
                val += 25
            if f.freeze_time_ticks > 0:
                val += 20
            if val > best_val:
                best_val = val
                best_idx = idx
        return best_idx

    def _has_usable_armor_special(self, me: dict[str, Any], dist: float) -> bool:
        if me["cooldowns"]["armor_special"] > 0:
            return False
        for aid in me["armors"]:
            a = ARMOR_POOL.get(aid)
            if not a:
                continue
            if aid == "immortal_rock_shield" and me["energy"] <= 45.0 and dist <= 6.0 and me["finisher_slots_energy"] >= 0.5:
                return True
            if aid == "blink_boots" and me["energy"] <= 35.0 and dist <= 5.0 and me["finisher_slots_energy"] >= 0.5:
                return True
            if a.has_armor_finisher and me["finisher_slots_energy"] >= a.armor_finisher_cost:
                if aid == "triple_cannon" and dist <= 14.0:
                    return True
                if dist <= 5.2:
                    return True
        return False

    # ------------------------------------------------------------------
    # 地形安全、避障與巡邏
    # ------------------------------------------------------------------
    def _cell_status_at(self, obs: dict[str, Any], px: float, py: float) -> str:
        cell_size = obs["cell_size"]
        r = max(0, min(4, int(py // cell_size)))
        c = max(0, min(4, int(px // cell_size)))
        return obs["grid_status"][r][c]

    def _safe_grid_target(self, obs: dict[str, Any]) -> tuple[float, float] | None:
        me = obs["self"]
        cell_size = obs["cell_size"]
        r = max(0, min(4, int(me["y"] // cell_size)))
        c = max(0, min(4, int(me["x"] // cell_size)))
        grid = obs["grid_status"]
        if grid[r][c] == "SAFE":
            return None
        # 優先往最接近自己且偏向中央 (2,2) 的 SAFE 格內緣移動，避免繞進外圈死角
        best = None
        best_score = 1e9
        for rr in range(5):
            for cc in range(5):
                if grid[rr][cc] == "SAFE":
                    # 取該格內縮 15m 的最近點（安全又不用多跑 50m）
                    min_x = cc * cell_size + 15.0
                    max_x = (cc + 1) * cell_size - 15.0
                    min_y = rr * cell_size + 15.0
                    max_y = (rr + 1) * cell_size - 15.0
                    tx = max(min_x, min(max_x, me["x"]))
                    ty = max(min_y, min(max_y, me["y"]))
                    d = math.hypot(tx - me["x"], ty - me["y"])
                    center_bias = (abs(rr - 2) + abs(cc - 2)) * 18.0
                    score = d + center_bias
                    if score < best_score:
                        best_score = score
                        best = (tx, ty)
        if best is None:
            half = obs["map_size"] * 0.5
            return (half, half)
        return best

    def _point_blocked(self, obs: dict[str, Any], px: float, py: float, z_layer: int) -> bool:
        ms = obs["map_size"]
        if px < 3.0 or px > ms - 3.0 or py < 3.0 or py > ms - 3.0:
            return True
        # 地面單位嚴禁踏入已崩落 (DROPPED) 宮格（呼叫端已前瞻 2.5m，無需重複疊加邊距）
        if z_layer == 0 and self._cell_status_at(obs, px, py) == "DROPPED":
            return True
        for o in obs.get("visible_obstacles", ()):
            if z_layer == 1 and not o["is_high"]:
                continue
            if abs(px - o["x"]) <= o["w"] * 0.5 + 1.1 and abs(py - o["y"]) <= o["h"] * 0.5 + 1.1:
                return True
        if z_layer == 0:
            for t in obs.get("visible_terrains", ()):
                if t["kind"] in ("FIRE", "POISON_CLOUD"):
                    if (px - t["x"]) ** 2 + (py - t["y"]) ** 2 <= (t["r"] + 0.6) ** 2:
                        return True
        return False

    def _can_dodge_dir(self, obs: dict[str, Any], dx: float, dy: float) -> bool:
        me = obs["self"]
        if me["cooldowns"]["dodge"] > 0 or (obs["tick"] - self.last_dodge_tick) <= 6:
            return False
        nx, ny = _norm(dx, dy)
        if nx == 0.0 and ny == 0.0:
            return False
        return not self._point_blocked(obs, me["x"] + nx * 3.8, me["y"] + ny * 3.8, me["z_layer"])

    def _steer(self, obs: dict[str, Any], dx: float, dy: float) -> tuple[float, float]:
        me = obs["self"]
        pos = (me["x"], me["y"])
        if self.detour_ticks > 0:
            self.detour_ticks -= 1
            return self.detour_dir

        if self.last_pos and math.hypot(pos[0] - self.last_pos[0], pos[1] - self.last_pos[1]) < 0.06:
            self.stuck_ticks += 1
        else:
            self.stuck_ticks = 0
        self.last_pos = pos

        if self.stuck_ticks >= 4:
            self.stuck_ticks = 0
            self.detour_ticks = 8
            nx0, ny0 = _norm(dx, dy)
            if nx0 == 0.0 and ny0 == 0.0:
                nx0, ny0 = 1.0, 0.0
            chosen = (-ny0, nx0)
            for angle in (1.57, -1.57, 2.35, -2.35, 3.14):
                ca, sa = math.cos(angle), math.sin(angle)
                rx = nx0 * ca - ny0 * sa
                ry = nx0 * sa + ny0 * ca
                if not self._point_blocked(obs, me["x"] + rx * 2.5, me["y"] + ry * 2.5, me["z_layer"]):
                    chosen = (rx, ry)
                    break
            self.detour_dir = chosen
            self.patrol_target = None
            return self.detour_dir

        nx, ny = _norm(dx, dy)
        if nx != 0.0 or ny != 0.0:
            if self._point_blocked(obs, me["x"] + nx * 2.5, me["y"] + ny * 2.5, me["z_layer"]):
                for angle in (0.55, -0.55, 1.1, -1.1, 1.65, -1.65, 2.25, -2.25):
                    ca, sa = math.cos(angle), math.sin(angle)
                    rx = nx * ca - ny * sa
                    ry = nx * sa + ny * ca
                    if not self._point_blocked(obs, me["x"] + rx * 2.5, me["y"] + ry * 2.5, me["z_layer"]):
                        return rx, ry
        return nx, ny

    def _flee_vector(self, obs: dict[str, Any], include_monsters: bool = True) -> tuple[float, float] | None:
        """計算遠離附近所有敵人與怪物（以及危險火海）的合成逃生向量。"""
        me = obs["self"]
        fx, fy = 0.0, 0.0
        for e in obs["visible_fighters"]:
            dx, dy = me["x"] - e["x"], me["y"] - e["y"]
            d = math.hypot(dx, dy)
            if 1e-4 < d < 22.0:
                w = (22.0 - d) / d
                fx += dx * w
                fy += dy * w
        if include_monsters:
            for m in obs["visible_monsters"]:
                dx, dy = me["x"] - m["x"], me["y"] - m["y"]
                d = math.hypot(dx, dy)
                danger_r = 10.0 if m["is_boss"] else 7.5
                if 1e-4 < d < danger_r:
                    w = (danger_r - d) * 1.6 / d
                    fx += dx * w
                    fy += dy * w
        if math.hypot(fx, fy) < 1e-3:
            return None
        return _norm(fx, fy)

    def _pick_patrol(self, obs: dict[str, Any], bias_center: bool = True) -> tuple[float, float]:
        me = obs["self"]
        cell_size = obs["cell_size"]
        if self.patrol_target:
            pr = max(0, min(4, int(self.patrol_target[1] // cell_size)))
            pc = max(0, min(4, int(self.patrol_target[0] // cell_size)))
            if obs["grid_status"][pr][pc] == "SAFE" and math.hypot(self.patrol_target[0] - me["x"], self.patrol_target[1] - me["y"]) > 12.0:
                return self.patrol_target

        safe_cells = [(r, c) for r in range(5) for c in range(5) if obs["grid_status"][r][c] == "SAFE"]
        if safe_cells:
            if bias_center:
                # 優先往中圈與中央推進，避免 500m 大地圖各自散落不接戰
                inner = [(r, c) for (r, c) in safe_cells if 1 <= r <= 3 and 1 <= c <= 3]
                pool = inner if (inner and self.rng.random() < 0.78) else safe_cells
            else:
                pool = safe_cells
            rr, cc = self.rng.choice(pool)
            self.patrol_target = (
                (cc + 0.25 + self.rng.random() * 0.5) * cell_size,
                (rr + 0.25 + self.rng.random() * 0.5) * cell_size,
            )
        else:
            half = obs["map_size"] * 0.5
            self.patrol_target = (half, half)
        return self.patrol_target

    # ------------------------------------------------------------------
    # 共通核心生存與輔助動作
    # ------------------------------------------------------------------
    def _handle_survival_first(self, obs: dict[str, Any]) -> BotAction | None:
        """所有 Bot 共通的最高優先級：1. 縮圈逃生  2. 肉身保命與再變身（絕不落入下方進攻）。"""
        me = obs["self"]
        tick = obs["tick"]
        escape = self._safe_grid_target(obs)

        # 肉身狀態：嚴格回傳，絕不拿肉身去砍怪或對打
        if me["form"] == FormState.HUMAN.value:
            # 同時移動逃生
            flee = self._flee_vector(obs, include_monsters=True)
            if escape:
                tx, ty = _move_toward(me["x"], me["y"], escape[0], escape[1])
                if flee:
                    tx, ty = _norm(tx * 1.3 + flee[0], ty * 1.3 + flee[1])
                mx, my = self._steer(obs, tx, ty)
            elif flee:
                mx, my = self._steer(obs, flee[0], flee[1])
            else:
                px, py = self._pick_patrol(obs, bias_center=True)
                mx, my = self._steer(obs, *_move_toward(me["x"], me["y"], px, py))

            if me["energy"] >= 60.0 and (tick - self.last_transform_tick) > 6:
                self.last_transform_tick = tick
                return BotAction(move_x=mx, move_y=my, action=ActionType.TRANSFORM, reason="能量達標再變身")
            return BotAction(move_x=mx, move_y=my, reason="肉身撤退回能")

        # 變身態但站在 WARNING / DROPPED 格：優先逃往 SAFE 格
        if escape:
            tx, ty = _move_toward(me["x"], me["y"], escape[0], escape[1])
            mx, my = self._steer(obs, tx, ty)
            r = max(0, min(4, int(me["y"] // obs["cell_size"])))
            c = max(0, min(4, int(me["x"] // obs["cell_size"])))
            cd = obs["grid_countdown"][r][c]
            if me["z_layer"] == 0 and me.get("has_z_mobility") and 0 < cd <= 70 and (tick - self.last_z_tick) > 10:
                self.last_z_tick = tick
                return BotAction(move_x=mx, move_y=my, aim_x=mx, aim_y=my, action=ActionType.Z_MOBILITY, reason="升空逃離縮圈")
            if 0 < cd <= 140 and self._can_dodge_dir(obs, mx, my):
                self.last_dodge_tick = tick
                return BotAction(move_x=mx, move_y=my, aim_x=mx, aim_y=my, action=ActionType.DODGE, reason="閃避衝刺進安全區")
            return BotAction(move_x=mx, move_y=my, aim_x=mx, aim_y=my, reason="逃離縮圈預告格")

        # 正在讀條（販賣機/切換裝備）時不重複送出指令
        if me.get("casting") or me.get("switching"):
            return BotAction(reason="讀條中保持不動")

        # 變身態低能量預先脫戰（若周遭安全且在安全格則主動解除變身快速回能）
        if me["energy"] <= 24.0 and not obs["visible_fighters"] and not obs["visible_monsters"]:
            if (tick - self.last_transform_tick) > 20:
                self.last_transform_tick = tick
                return BotAction(action=ActionType.DETRANSFORM, reason="安全區主動解除變身回能")

        if me["energy"] <= 16.0:
            flee = self._flee_vector(obs, include_monsters=True)
            if flee:
                mx, my = self._steer(obs, flee[0], flee[1])
                if me["z_layer"] == 0 and me.get("has_z_mobility") and (tick - self.last_z_tick) > 10:
                    self.last_z_tick = tick
                    return BotAction(move_x=mx, move_y=my, aim_x=mx, aim_y=my, action=ActionType.Z_MOBILITY, reason="低能量升空脫戰")
                if self._can_dodge_dir(obs, mx, my):
                    self.last_dodge_tick = tick
                    return BotAction(move_x=mx, move_y=my, aim_x=mx, aim_y=my, action=ActionType.DODGE, reason="低能量閃避脫戰")
                return BotAction(move_x=mx, move_y=my, aim_x=mx, aim_y=my, reason="低能量拉開撤退")

        return None

    def _try_upgrade_gear_out_of_combat(self, obs: dict[str, Any]) -> BotAction | None:
        me = obs["self"]
        if obs["visible_fighters"] or (obs["tick"] - self.last_swapped_tick) <= 40:
            return None
        cur_p = POWER_POOL.get(me["power"])
        if me.get("bag_powers") and not obs["visible_monsters"] and cur_p and cur_p.tier < 3:
            best_bp = max(me["bag_powers"], key=lambda pid: POWER_POOL[pid].tier if pid in POWER_POOL else 0)
            if best_bp in POWER_POOL and POWER_POOL[best_bp].tier > cur_p.tier:
                self.last_swapped_tick = obs["tick"]
                return BotAction(action=ActionType.SWAP_POWER, item_id=best_bp, reason=f"安全區換高階Power:{best_bp}")
        swap_a = self._better_bag_armor(me)
        if swap_a:
            self.last_swapped_tick = obs["tick"]
            return BotAction(action=ActionType.SWAP_ARMOR, item_id=swap_a[0], slot_index=swap_a[1], reason=f"換裝高階武裝:{swap_a[0]}")
        swap_f = self._better_bag_finisher(me)
        if swap_f:
            self.last_swapped_tick = obs["tick"]
            return BotAction(action=ActionType.SWAP_FINISHER, item_id=swap_f[0], slot_index=swap_f[1], reason=f"換裝高階必殺:{swap_f[0]}")
        return None

    def _try_pickup_drops(self, obs: dict[str, Any], max_chase: float = 18.0) -> BotAction | None:
        me = obs["self"]
        if not obs["visible_drops"]:
            return None
        d0 = min(obs["visible_drops"], key=lambda d: math.hypot(d["x"] - me["x"], d["y"] - me["y"]))
        dist = math.hypot(d0["x"] - me["x"], d0["y"] - me["y"])
        if dist <= 2.9:
            if (obs["tick"] - self.last_interact_tick) > 4:
                self.last_interact_tick = obs["tick"]
                return BotAction(action=ActionType.INTERACT, interact_kind="PICKUP", reason=f"撿取掉落物:{d0['item_id']}")
            return BotAction(reason="等待撿取")
        if dist <= max_chase:
            mx, my = self._steer(obs, *_move_toward(me["x"], me["y"], d0["x"], d0["y"]))
            return BotAction(move_x=mx, move_y=my, reason=f"前往撿取:{d0['item_id']}")
        return None

    def _engage_monster(self, obs: dict[str, Any]) -> BotAction | None:
        """安全拉距打怪：避免低能量送頭、避免催眠笛打怪、遠程保持距離防反傷。"""
        me = obs["self"]
        if not obs["visible_monsters"] or me["energy"] <= 30.0:
            return None
        # 若手中是催眠笛且處於 ARMOR 模式，切模式再打怪（怪物不吃睡眠）
        w = self._primary_weapon(me)
        if w and w.id == "hypnosis_flute" and me["attack_mode"] == "ARMOR" and (obs["tick"] - self.last_mode_switch_tick) > 10:
            self.last_mode_switch_tick = obs["tick"]
            return BotAction(action=ActionType.SWITCH_ATTACK_MODE)

        # 優先狩獵區域菁英怪（能量充裕時，報酬高）；不單挑中央 Boss 除非能量 >= 65%
        candidates = [
            m for m in obs["visible_monsters"]
            if (not m["is_boss"] or me["energy"] >= 65.0) and (not m.get("is_elite") or me["energy"] >= 45.0)
        ]
        if not candidates:
            return None
        m = min(
            candidates,
            key=lambda x: (0 if x.get("is_elite") else 1, math.hypot(x["x"] - me["x"], x["y"] - me["y"])),
        )
        dist = math.hypot(m["x"] - me["x"], m["y"] - me["y"])
        ax, ay = _move_toward(me["x"], me["y"], m["x"], m["y"])
        atk_rng = self._effective_attack_range(me)
        safe_dist = max(2.6, atk_rng * 0.72) if atk_rng >= 3.2 else 2.25

        if dist < safe_dist - 0.3:
            mx, my = self._steer(obs, -ax, -ay)
        elif dist > atk_rng:
            mx, my = self._steer(obs, ax, ay)
        else:
            # 橫向繞行避免停在怪物 2.2m 近戰圈
            mx, my = self._steer(obs, -ay * 0.5, ax * 0.5)

        if dist <= atk_rng and me["cooldowns"]["attack"] == 0:
            tag = "中央Boss" if m["is_boss"] else ("區域菁英怪" if m.get("is_elite") else "野怪")
            return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, action=ActionType.ATTACK, reason=f"狩獵{tag}")
        return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, reason="拉距接近野怪")


class AggressiveHunterBot(SmartBaseBot):
    """激進獵殺型：主動往中心與空投推進，優先追殺肉身／低血敵人，善用 Finisher、Power 主動與武器必殺收割。"""

    def decide(self, obs: dict[str, Any]) -> BotAction:
        surv = self._handle_survival_first(obs)
        if surv is not None:
            return surv

        me = obs["self"]
        if me["special_form_unlocked"] and not me["special_form_active"] and me["energy"] >= 45.0 and (obs["tick"] - self.last_special_tick) > 10:
            self.last_special_tick = obs["tick"]
            return BotAction(action=ActionType.ACTIVATE_SPECIAL_FORM)

        # 戰鬥優先（若看到敵人立即接戰）
        if obs["visible_fighters"]:
            targets = sorted(
                obs["visible_fighters"],
                key=lambda t: (
                    0 if t["form"] == "HUMAN" else (
                        1 if (t.get("casting") or t.get("switching") or t["low_energy_fx"] or "SLEEP" in t["statuses"]) else 2
                    ),
                    math.hypot(t["x"] - me["x"], t["y"] - me["y"]),
                ),
            )
            t = targets[0]
            dist = math.hypot(t["x"] - me["x"], t["y"] - me["y"])
            ax, ay = _move_toward(me["x"], me["y"], t["x"], t["y"])
            atk_rng = self._effective_attack_range(me)

            # 貼身太近且有遠程武器時微幅拉開；否則主動逼近
            if atk_rng >= 6.0 and dist < atk_rng * 0.55:
                mx, my = self._steer(obs, -ax * 0.6 - ay * 0.4, -ay * 0.6 + ax * 0.4)
            else:
                mx, my = self._steer(obs, ax, ay)

            if self._has_usable_armor_special(me, dist):
                return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, action=ActionType.ARMOR_SPECIAL, reason=f"施放武裝必殺追擊:{t['name']}")
            fslot = self._usable_finisher_slot(me, dist, t)
            if fslot is not None and t["form"] == "TRANSFORMED" and (obs["tick"] - self.last_finisher_tick) > 6:
                self.last_finisher_tick = obs["tick"]
                return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, action=ActionType.FINISHER, slot_index=fslot, reason=f"施放必殺槽{fslot + 1}收割:{t['name']}")
            if 3.0 <= dist <= 12.0 and me["cooldowns"]["power_active"] == 0 and (obs["tick"] - self.last_power_active_tick) > 6:
                self.last_power_active_tick = obs["tick"]
                return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, action=ActionType.POWER_ACTIVE, reason=f"啟動Power主動技:{t['name']}")
            if dist <= 3.2 and me["energy"] <= 35.0 and self._can_dodge_dir(obs, -ax, -ay):
                self.last_dodge_tick = obs["tick"]
                return BotAction(move_x=-ax, move_y=-ay, aim_x=ax, aim_y=ay, action=ActionType.DODGE, reason="殘血閃避拉開")
            if dist <= atk_rng and me["cooldowns"]["attack"] == 0:
                return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, action=ActionType.ATTACK, reason=f"普攻追擊:{t['name']}")
            return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, reason=f"追擊敵人:{t['name']}")

        pick = self._try_pickup_drops(obs, max_chase=18.0)
        if pick is not None:
            return pick

        gear = self._try_upgrade_gear_out_of_combat(obs)
        if gear is not None:
            return gear

        mob = self._engage_monster(obs)
        if mob is not None:
            return mob

        # 爭奪空投
        for ad in obs["airdrops"]:
            if not ad["landed"] and math.hypot(ad["x"] - me["x"], ad["y"] - me["y"]) <= 120.0:
                mx, my = self._steer(obs, *_move_toward(me["x"], me["y"], ad["x"], ad["y"]))
                return BotAction(move_x=mx, move_y=my, aim_x=mx, aim_y=my, reason="搶奪空投物資")

        px, py = self._pick_patrol(obs, bias_center=True)
        mx, my = self._steer(obs, *_move_toward(me["x"], me["y"], px, py))
        return BotAction(move_x=mx, move_y=my, aim_x=mx, aim_y=my, reason="向中心巡邏索敵")


class VendingUpgraderBot(SmartBaseBot):
    """經濟構築型：安全打怪賺金幣、去販賣機升級 Power／擴槽／抽裝，並以滿級特殊形態與格擋反打。"""

    def decide(self, obs: dict[str, Any]) -> BotAction:
        surv = self._handle_survival_first(obs)
        if surv is not None:
            return surv

        me = obs["self"]
        if me["special_form_unlocked"] and not me["special_form_active"] and me["energy"] >= 50.0 and (obs["tick"] - self.last_special_tick) > 10:
            self.last_special_tick = obs["tick"]
            return BotAction(action=ActionType.ACTIVATE_SPECIAL_FORM)

        pick = self._try_pickup_drops(obs, max_chase=22.0)
        if pick is not None:
            return pick

        gear = self._try_upgrade_gear_out_of_combat(obs)
        if gear is not None:
            return gear

        # 經濟運作（無近身敵人時優先去販賣機升級/擴槽/抽裝；注意 18 Tick 讀條風險）
        enemy_close = any(math.hypot(e["x"] - me["x"], e["y"] - me["y"]) < 16.0 for e in obs["visible_fighters"])
        costs = me.get("shop_costs", {"draw": 20, "upgrade_power": 30, "upgrade_driver": 40})
        if not enemy_close and obs["visible_vending_machines"] and (me["coins"] >= costs["draw"] or len(me["bag_armors"]) >= 2):
            vm = min(obs["visible_vending_machines"], key=lambda v: math.hypot(v["x"] - me["x"], v["y"] - me["y"]))
            d = math.hypot(vm["x"] - me["x"], vm["y"] - me["y"])
            if d <= 4.0:
                if (obs["tick"] - self.last_interact_tick) > 22:
                    self.last_interact_tick = obs["tick"]
                    if len(me["bag_armors"]) >= 2 or len(me["bag_finishers"]) >= 2:
                        return BotAction(action=ActionType.INTERACT, interact_kind="SELL_EXTRA", reason="販賣機變現多餘裝備")
                    if me["coins"] >= costs["upgrade_power"] and me["power_level"] < 3:
                        return BotAction(action=ActionType.INTERACT, interact_kind="UPGRADE_POWER", reason="販賣機強化Power")
                    if me["coins"] >= costs["upgrade_driver"] and (me["armor_slots"] < 2 or me["finisher_slots"] < 2):
                        return BotAction(action=ActionType.INTERACT, interact_kind="UPGRADE_DRIVER", reason="販賣機擴充變身器槽位")
                    if me["coins"] >= costs["draw"]:
                        return BotAction(action=ActionType.INTERACT, interact_kind="DRAW_ITEM", reason="販賣機抽獎賭裝")
                return BotAction(reason="販賣機操作讀條中")
            mx, my = self._steer(obs, *_move_toward(me["x"], me["y"], vm["x"], vm["y"]))
            return BotAction(move_x=mx, move_y=my, aim_x=mx, aim_y=my, reason="前往販賣機投資")

        # 面對敵人：善用格擋、Power 主動、武器必殺與 Finisher
        if obs["visible_fighters"]:
            t = min(obs["visible_fighters"], key=lambda e: math.hypot(e["x"] - me["x"], e["y"] - me["y"]))
            dist = math.hypot(t["x"] - me["x"], t["y"] - me["y"])
            ax, ay = _move_toward(me["x"], me["y"], t["x"], t["y"])
            atk_rng = self._effective_attack_range(me)
            mx, my = self._steer(obs, ax, ay) if dist > atk_rng * 0.85 else self._steer(obs, -ay * 0.6, ax * 0.6)

            if me["energy"] <= 35.0 and dist <= 4.5 and not me["defending"]:
                return BotAction(move_x=-ax * 0.5, move_y=-ay * 0.5, aim_x=ax, aim_y=ay, action=ActionType.DEFEND, reason="殘血格擋反制")
            if self._has_usable_armor_special(me, dist):
                return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, action=ActionType.ARMOR_SPECIAL, reason=f"武裝必殺反打:{t['name']}")
            fslot = self._usable_finisher_slot(me, dist, t)
            if fslot is not None and (obs["tick"] - self.last_finisher_tick) > 6:
                self.last_finisher_tick = obs["tick"]
                return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, action=ActionType.FINISHER, slot_index=fslot, reason=f"必殺槽{fslot + 1}反擊:{t['name']}")
            if dist <= 10.0 and me["cooldowns"]["power_active"] == 0 and (obs["tick"] - self.last_power_active_tick) > 6:
                self.last_power_active_tick = obs["tick"]
                return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, action=ActionType.POWER_ACTIVE, reason=f"Power主動反制:{t['name']}")
            if dist <= atk_rng and me["cooldowns"]["attack"] == 0:
                return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, action=ActionType.ATTACK, reason=f"反擊:{t['name']}")
            return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, reason=f"拉扯對峙:{t['name']}")

        mob = self._engage_monster(obs)
        if mob is not None:
            return mob

        px, py = self._pick_patrol(obs, bias_center=True)
        mx, my = self._steer(obs, *_move_toward(me["x"], me["y"], px, py))
        return BotAction(move_x=mx, move_y=my, aim_x=mx, aim_y=my)


class TacticalZBot(SmartBaseBot):
    """Z 軸與風箏型：主動切換遠程/Power 普攻型態，善用 Z 軸高空機動、閃避與邊退邊打風箏。"""

    def decide(self, obs: dict[str, Any]) -> BotAction:
        surv = self._handle_survival_first(obs)
        if surv is not None:
            return surv

        me = obs["self"]
        if me["special_form_unlocked"] and not me["special_form_active"] and me["energy"] >= 50.0 and (obs["tick"] - self.last_special_tick) > 10:
            self.last_special_tick = obs["tick"]
            return BotAction(action=ActionType.ACTIVATE_SPECIAL_FORM)

        # 若自身 Power 有遠程特殊普攻且目前武器不是遠程，切到 POWER 模式
        p = POWER_POOL.get(me["power"])
        w = self._primary_weapon(me)
        w_rng = w.attack_range if w else 2.4
        if p and p.has_special_attack and p.special_attack_range > w_rng + 1.0 and me["attack_mode"] != "POWER":
            if (obs["tick"] - self.last_mode_switch_tick) > 10:
                self.last_mode_switch_tick = obs["tick"]
                return BotAction(action=ActionType.SWITCH_ATTACK_MODE)

        pick = self._try_pickup_drops(obs, max_chase=18.0)
        if pick is not None:
            return pick

        gear = self._try_upgrade_gear_out_of_combat(obs)
        if gear is not None:
            return gear

        atk_rng = self._effective_attack_range(me)

        if obs["visible_fighters"]:
            t = min(obs["visible_fighters"], key=lambda e: math.hypot(e["x"] - me["x"], e["y"] - me["y"]))
            d = math.hypot(t["x"] - me["x"], t["y"] - me["y"])
            ax, ay = _move_toward(me["x"], me["y"], t["x"], t["y"])

            if d < 5.5 and me["z_layer"] == 0 and me.get("has_z_mobility") and (obs["tick"] - self.last_z_tick) > 10:
                self.last_z_tick = obs["tick"]
                return BotAction(move_x=-ax, move_y=-ay, aim_x=ax, aim_y=ay, action=ActionType.Z_MOBILITY, reason="Z軸升空規避近戰")
            if d < 3.8 and self._can_dodge_dir(obs, -ax, -ay):
                self.last_dodge_tick = obs["tick"]
                mx, my = self._steer(obs, -ax, -ay)
                return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, action=ActionType.DODGE, reason="後撤閃避拉距")
            if self._has_usable_armor_special(me, d):
                return BotAction(move_x=0.0, move_y=0.0, aim_x=ax, aim_y=ay, action=ActionType.ARMOR_SPECIAL, reason=f"遠距武裝必殺:{t['name']}")
            fslot = self._usable_finisher_slot(me, d)
            if fslot is not None and (obs["tick"] - self.last_finisher_tick) > 6:
                self.last_finisher_tick = obs["tick"]
                return BotAction(move_x=0.0, move_y=0.0, aim_x=ax, aim_y=ay, action=ActionType.FINISHER, slot_index=fslot, reason=f"必殺槽{fslot + 1}狙擊:{t['name']}")
            if d <= 11.0 and me["cooldowns"]["power_active"] == 0 and (obs["tick"] - self.last_power_active_tick) > 6:
                self.last_power_active_tick = obs["tick"]
                return BotAction(move_x=-ax * 0.4, move_y=-ay * 0.4, aim_x=ax, aim_y=ay, action=ActionType.POWER_ACTIVE, reason=f"Power主動控場:{t['name']}")
            if d <= atk_rng and me["cooldowns"]["attack"] == 0:
                if d < atk_rng * 0.65:
                    kx, ky = self._steer(obs, -ax, -ay)
                else:
                    kx, ky = self._steer(obs, -ay * 0.7, ax * 0.7)
                return BotAction(move_x=kx * 0.8, move_y=ky * 0.8, aim_x=ax, aim_y=ay, action=ActionType.ATTACK, reason=f"風箏射擊:{t['name']}")
            mx, my = self._steer(obs, ax, ay)
            return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, reason=f"拉距追蹤:{t['name']}")

        mob = self._engage_monster(obs)
        if mob is not None:
            return mob

        px, py = self._pick_patrol(obs, bias_center=True)
        mx, my = self._steer(obs, *_move_toward(me["x"], me["y"], px, py))
        return BotAction(move_x=mx, move_y=my, aim_x=mx, aim_y=my)


class SimpleTacticalBot(SmartBaseBot):
    """精簡戰術 Simple Bot：結構簡潔、100% 對齊雙向同步規則的標準示範機器人。

    核心決策鏈（依優先級）：
    1. 開局海克斯選卡（draft_decide）
    2. 生存底線（肉身撤退再變身、縮圈逃離、安全區主動 DETRANSFORM 回能）
    3. 遇敵作戰（優先偷襲肉身/讀條目標、火系武器敵靠汽車時主動引爆、多槽必殺擇優）
    4. 脫戰構築（撿物、裝備空槽湊多槽 Armor 組合、安全換高階 Power）
    5. 經濟與發育（無敵人時安全使用販賣機 18-Tick 讀條投資、狩獵菁英怪與小怪）
    """

    def _has_fire_attack(self, me: dict[str, Any]) -> bool:
        w = self._primary_weapon(me)
        if w and w.attack_element == Element.FIRE:
            return True
        p = POWER_POOL.get(me["power"])
        return bool(p and p.special_attack_element == Element.FIRE)

    def decide(self, obs: dict[str, Any]) -> BotAction:
        me = obs["self"]
        tick = obs["tick"]

        surv = self._handle_survival_first(obs)
        if surv is not None:
            return surv

        # 滿強化解鎖特殊形態且周遭有戰事時開啟
        if me["special_form_unlocked"] and not me["special_form_active"] and me["energy"] >= 45.0:
            if obs["visible_fighters"] and (tick - self.last_special_tick) > 20:
                self.last_special_tick = tick
                return BotAction(action=ActionType.ACTIVATE_SPECIAL_FORM, reason="開啟特殊形態決戰")

        # 1. 遇敵作戰：優先打肉身與讀條中的敵人
        if obs["visible_fighters"]:
            t = min(
                obs["visible_fighters"],
                key=lambda e: (
                    0 if e["form"] == "HUMAN" else (1 if e.get("casting") or e.get("switching") else 2),
                    math.hypot(e["x"] - me["x"], e["y"] - me["y"]),
                ),
            )
            d = math.hypot(t["x"] - me["x"], t["y"] - me["y"])
            ax, ay = _move_toward(me["x"], me["y"], t["x"], t["y"])
            atk_rng = self._effective_attack_range(me)

            # 場地裝置連招：若敵人靠近未引爆汽車且我方有火系普攻，瞄準汽車引爆
            if self._has_fire_attack(me) and me["cooldowns"]["attack"] == 0:
                for dev in obs["visible_devices"]:
                    if dev["kind"] == "CAR" and not dev["triggered"]:
                        if math.hypot(dev["x"] - t["x"], dev["y"] - t["y"]) <= 5.5:
                            dc = math.hypot(dev["x"] - me["x"], dev["y"] - me["y"])
                            if dc <= atk_rng:
                                cx, cy = _move_toward(me["x"], me["y"], dev["x"], dev["y"])
                                return BotAction(
                                    move_x=-cx * 0.4, move_y=-cy * 0.4, aim_x=cx, aim_y=cy,
                                    action=ActionType.ATTACK, reason="火系引爆汽車炸敵",
                                )

            # 多槽必殺擇優施放（破防/時停優先）
            fslot = self._usable_finisher_slot(me, d, target=t)
            if fslot is not None and (tick - self.last_finisher_tick) > 8:
                self.last_finisher_tick = tick
                return BotAction(
                    move_x=ax, move_y=ay, aim_x=ax, aim_y=ay,
                    action=ActionType.FINISHER, slot_index=fslot,
                    reason=f"槽{fslot + 1}必殺:{t['name']}",
                )
            if self._has_usable_armor_special(me, d):
                return BotAction(move_x=ax, move_y=ay, aim_x=ax, aim_y=ay, action=ActionType.ARMOR_SPECIAL, reason="武裝必殺")
            if d <= 9.0 and me["cooldowns"]["power_active"] == 0 and (tick - self.last_power_active_tick) > 8:
                self.last_power_active_tick = tick
                return BotAction(move_x=ax, move_y=ay, aim_x=ax, aim_y=ay, action=ActionType.POWER_ACTIVE, reason="Power主動技")
            if d <= atk_rng and me["cooldowns"]["attack"] == 0:
                mx, my = self._steer(obs, -ay * 0.6 if d < atk_rng * 0.7 else ax, ax * 0.6 if d < atk_rng * 0.7 else ay)
                return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, action=ActionType.ATTACK, reason=f"射程內攻擊:{t['name']}")
            mx, my = self._steer(obs, ax, ay)
            return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, reason=f"追擊:{t['name']}")

        # 2. 脫戰撿物與換裝（空槽顯式裝備 / 湊組合 / 高階 Power）
        pick = self._try_pickup_drops(obs, max_chase=18.0)
        if pick is not None:
            return pick
        gear = self._try_upgrade_gear_out_of_combat(obs)
        if gear is not None:
            return gear

        # 3. 安全販賣機投資（無敵人且金幣充足才冒 0.9s 讀條風險）
        costs = me.get("shop_costs", {"draw": 20, "upgrade_power": 30, "upgrade_driver": 40})
        if obs["visible_vending_machines"] and me["coins"] >= costs["draw"] and me["energy"] >= 35.0:
            vm = min(obs["visible_vending_machines"], key=lambda v: math.hypot(v["x"] - me["x"], v["y"] - me["y"]))
            dv = math.hypot(vm["x"] - me["x"], vm["y"] - me["y"])
            if dv <= 3.8 and (tick - self.last_interact_tick) > 22:
                self.last_interact_tick = tick
                if me["coins"] >= costs["upgrade_driver"] and (me["armor_slots"] < 3 or me["finisher_slots"] < 3):
                    return BotAction(action=ActionType.INTERACT, interact_kind="UPGRADE_DRIVER", reason="販賣機擴充槽位")
                if me["coins"] >= costs["upgrade_power"] and me["power_level"] < 3:
                    return BotAction(action=ActionType.INTERACT, interact_kind="UPGRADE_POWER", reason="販賣機升級Power")
                return BotAction(action=ActionType.INTERACT, interact_kind="DRAW_ITEM", reason="販賣機抽取道具")
            if dv <= 24.0:
                mx, my = self._steer(obs, *_move_toward(me["x"], me["y"], vm["x"], vm["y"]))
                return BotAction(move_x=mx, move_y=my, reason="前往販賣機投資")

        # 4. 狩獵怪物（菁英怪優先）與巡邏
        mob = self._engage_monster(obs)
        if mob is not None:
            return mob

        px, py = self._pick_patrol(obs, bias_center=True)
        mx, my = self._steer(obs, *_move_toward(me["x"], me["y"], px, py))
        return BotAction(move_x=mx, move_y=my, aim_x=mx, aim_y=my, reason="巡邏進圈")


class CasualBot(SmartBaseBot):
    """休閒練習 Bot：反應較慢、瞄準帶輕微抖動、極少閃避與高頻開必殺，適合新手與教學體驗。"""

    def __init__(self, name: str = "休閒練習 (CasualBot)", seed: int = 1) -> None:
        super().__init__(name, seed=seed)
        self._last_mv: tuple[float, float] = (0.0, 0.0)
        self._last_aim: tuple[float, float] = (1.0, 0.0)

    def draft_decide(self, draft_state: dict[str, Any]) -> tuple[str, str]:
        cards = draft_state.get("cards", [])
        if not cards:
            return ("SELECT", draft_state.get("equipped_power", ""))
        return ("SELECT", self.rng.choice(cards)["id"])

    def _jitter_aim(self, ax: float, ay: float) -> tuple[float, float]:
        ang = math.atan2(ay, ax) + self.rng.uniform(-0.22, 0.22)
        return (math.cos(ang), math.sin(ang))

    def decide(self, obs: dict[str, Any]) -> BotAction:
        me = obs["self"]
        tick = obs["tick"]

        # 肉身時簡單變身，不做高難度切裝與極限控能
        if me["form"] == FormState.HUMAN.value:
            if me["energy"] >= 35.0 and (tick - self.last_transform_tick) > 15:
                self.last_transform_tick = tick
                return BotAction(action=ActionType.TRANSFORM, reason="休閒變身")
            if obs["visible_fighters"]:
                t = min(obs["visible_fighters"], key=lambda e: math.hypot(e["x"] - me["x"], e["y"] - me["y"]))
                ax, ay = _move_toward(t["x"], t["y"], me["x"], me["y"])
                mx, my = self._steer(obs, ax, ay)
                self._last_mv, self._last_aim = (mx * 0.85, my * 0.85), (ax, ay)
                return BotAction(move_x=mx * 0.85, move_y=my * 0.85, aim_x=ax, aim_y=ay, reason="休閒拉距回能")

        # 縮圈進安全區優先
        safe_pt = self._safe_grid_target(obs)
        if safe_pt is not None:
            mx, my = self._steer(obs, *_move_toward(me["x"], me["y"], safe_pt[0], safe_pt[1]))
            self._last_mv, self._last_aim = (mx, my), (mx, my)
            return BotAction(move_x=mx, move_y=my, aim_x=mx, aim_y=my, reason="休閒進安全圈")

        # 慢節奏決策：每 4 tick 才重新評估出手與轉向，中間平滑維持慣性移動
        if tick % 4 != 0:
            return BotAction(
                move_x=self._last_mv[0],
                move_y=self._last_mv[1],
                aim_x=self._last_aim[0],
                aim_y=self._last_aim[1],
                reason="休閒節奏移動",
            )

        if obs["visible_fighters"]:
            t = min(obs["visible_fighters"], key=lambda e: math.hypot(e["x"] - me["x"], e["y"] - me["y"]))
            d = math.hypot(t["x"] - me["x"], t["y"] - me["y"])
            raw_ax, raw_ay = _move_toward(me["x"], me["y"], t["x"], t["y"])
            ax, ay = self._jitter_aim(raw_ax, raw_ay)
            atk_rng = self._effective_attack_range(me)
            mx, my = self._steer(obs, raw_ax * 0.78, raw_ay * 0.78)
            self._last_mv, self._last_aim = (mx, my), (ax, ay)

            # 偶爾（低頻）放一次必殺，其餘以緩和普攻為主，極少閃避
            if me["finishers"] and me["finisher_slots_energy"] >= 1.0 and me["cooldowns"]["finisher"] == 0:
                if d <= 6.5 and (tick - self.last_finisher_tick) > 90 and self.rng.random() < 0.25:
                    self.last_finisher_tick = tick
                    return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, action=ActionType.FINISHER, slot_index=0, reason="休閒偶發必殺")

            if d <= atk_rng and me["cooldowns"]["attack"] == 0:
                return BotAction(move_x=mx * 0.5, move_y=my * 0.5, aim_x=ax, aim_y=ay, action=ActionType.ATTACK, reason=f"休閒攻擊:{t['name']}")
            return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, reason=f"休閒靠近:{t['name']}")

        pick = self._try_pickup_drops(obs, max_chase=12.0)
        if pick is not None:
            self._last_mv = (pick.move_x, pick.move_y)
            return pick

        px, py = self._pick_patrol(obs, bias_center=True)
        mx, my = self._steer(obs, *_move_toward(me["x"], me["y"], px, py))
        self._last_mv, self._last_aim = (mx * 0.75, my * 0.75), (mx, my)
        return BotAction(move_x=mx * 0.75, move_y=my * 0.75, aim_x=mx, aim_y=my, reason="休閒巡邏")


def create_default_bot_roster() -> list[tuple[str, Any]]:
    bots: list[BaseBot] = [
        SimpleTacticalBot("精簡戰術 SimpleBot", seed=77),
        AggressiveHunterBot("激進獵殺 Bot-A", seed=11),
        VendingUpgraderBot("經濟投資 Bot-B", seed=22),
        TacticalZBot("Z軸風箏 Bot-C", seed=33),
        AggressiveHunterBot("激進獵殺 Bot-D", seed=44),
        VendingUpgraderBot("經濟投資 Bot-E", seed=55),
    ]
    return [(b.name, b.decide) for b in bots]
