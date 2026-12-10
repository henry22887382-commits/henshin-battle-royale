from __future__ import annotations

import math
import random
from typing import Any

from bots.base_bot import BaseBot
from engine.models import ActionType, BotAction, FormState
from engine.pools import ARMOR_POOL, FINISHER_POOL, POWER_POOL


def _move_toward(sx: float, sy: float, tx: float, ty: float) -> tuple[float, float]:
    dx = tx - sx
    dy = ty - sy
    d = math.hypot(dx, dy)
    if d < 1e-4:
        return 0.0, 0.0
    return dx / d, dy / d


class SmartBaseBot(BaseBot):
    """具備主動避障、地形閃避、裝備評估與防延遲連發的標準戰術 Bot 基底。"""

    def __init__(self, name: str, seed: int = 1) -> None:
        super().__init__(name)
        self.rng = random.Random(seed)
        self.patrol_target: tuple[float, float] | None = None
        self.last_pos: tuple[float, float] | None = None
        self.stuck_ticks = 0
        self.detour_ticks = 0
        self.detour_dir: tuple[float, float] = (0.0, 0.0)
        self.last_swapped_tick = -100
        self.last_mode_switch_tick = -100
        self.last_special_tick = -100

    def _effective_attack_range(self, me: dict[str, Any]) -> float:
        mode = me["attack_mode"]
        if mode == "POWER":
            p = POWER_POOL.get(me["power"])
            if p and p.has_special_attack:
                return max(2.4, p.special_attack_range * 0.85)
        if mode == "ARMOR":
            for aid in me["armors"]:
                a = ARMOR_POOL.get(aid)
                if a and a.changes_basic_attack:
                    return max(2.4, a.attack_range * 0.85)
        return 2.4

    def _armor_score(self, armor_id: str) -> int:
        a = ARMOR_POOL.get(armor_id)
        if not a:
            return 0
        return (
            a.tier * 12
            + (4 if a.changes_basic_attack else 0)
            + (6 if a.has_armor_finisher else 0)
            + (3 if a.is_3d_ranged else 0)
            + (3 if a.projectile_immune else 0)
        )

    def _finisher_score(self, fin_id: str) -> int:
        f = FINISHER_POOL.get(fin_id)
        if not f:
            return 0
        return (20 if f.is_high_tier else 10) + int(f.damage * 0.3)

    def _better_bag_armor(self, me: dict[str, Any]) -> tuple[str, int] | None:
        if not me["bag_armors"]:
            return None
        if len(me["armors"]) < me["armor_slots"]:
            best_bag = max(me["bag_armors"], key=self._armor_score)
            return best_bag, len(me["armors"])
        worst_slot = min(range(len(me["armors"])), key=lambda i: self._armor_score(me["armors"][i]))
        worst_score = self._armor_score(me["armors"][worst_slot])
        best_bag = max(me["bag_armors"], key=self._armor_score)
        if self._armor_score(best_bag) > worst_score:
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
        if self._finisher_score(best_bag) > worst_score:
            return best_bag, worst_slot
        return None

    def _has_usable_armor_special(self, me: dict[str, Any]) -> bool:
        if me["cooldowns"]["armor_special"] > 0:
            return False
        for aid in me["armors"]:
            a = ARMOR_POOL.get(aid)
            if not a:
                continue
            if a.special_slot_cost > 0 and me["finisher_slots_energy"] >= a.special_slot_cost:
                return True
            if a.has_armor_finisher and me["finisher_slots_energy"] >= a.armor_finisher_cost:
                return True
        return False

    def _safe_grid_target(self, obs: dict[str, Any]) -> tuple[float, float] | None:
        me = obs["self"]
        cell_size = obs["cell_size"]
        r = max(0, min(4, int(me["y"] // cell_size)))
        c = max(0, min(4, int(me["x"] // cell_size)))
        grid = obs["grid_status"]
        if grid[r][c] == "SAFE":
            return None
        best = None
        best_d = 1e9
        for rr in range(5):
            for cc in range(5):
                if grid[rr][cc] == "SAFE":
                    cx = (cc + 0.5) * cell_size
                    cy = (rr + 0.5) * cell_size
                    d = math.hypot(cx - me["x"], cy - me["y"])
                    if d < best_d:
                        best_d = d
                        best = (cx, cy)
        return best

    def _point_blocked(self, obs: dict[str, Any], px: float, py: float, z_layer: int) -> bool:
        for o in obs.get("visible_obstacles", ()):
            if z_layer == 1 and not o["is_high"]:
                continue
            if abs(px - o["x"]) <= o["w"] * 0.5 + 1.1 and abs(py - o["y"]) <= o["h"] * 0.5 + 1.1:
                return True
        if z_layer == 0:
            for t in obs.get("visible_terrains", ()):
                if t["kind"] in ("FIRE", "POISON_CLOUD"):
                    if (px - t["x"]) ** 2 + (py - t["y"]) ** 2 <= (t["r"] + 0.5) ** 2:
                        return True
        return False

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
            self.detour_ticks = 10
            side = 1.0 if self.rng.random() < 0.5 else -1.0
            self.detour_dir = (-dy * side, dx * side)
            self.patrol_target = None
            return self.detour_dir

        # 利用受限視野內的掩體與危險地形進行主動避障
        mag = math.hypot(dx, dy)
        if mag > 1e-4:
            nx, ny = dx / mag, dy / mag
            if self._point_blocked(obs, me["x"] + nx * 2.4, me["y"] + ny * 2.4, me["z_layer"]):
                for angle in (0.65, -0.65, 1.25, -1.25, 1.8, -1.8):
                    ca, sa = math.cos(angle), math.sin(angle)
                    rx = nx * ca - ny * sa
                    ry = nx * sa + ny * ca
                    if not self._point_blocked(obs, me["x"] + rx * 2.4, me["y"] + ry * 2.4, me["z_layer"]):
                        return rx, ry
        return dx, dy

    def _pick_patrol(self, obs: dict[str, Any]) -> tuple[float, float]:
        me = obs["self"]
        cell_size = obs["cell_size"]
        if self.patrol_target and math.hypot(self.patrol_target[0] - me["x"], self.patrol_target[1] - me["y"]) > 10.0:
            return self.patrol_target
        safe_cells = [(r, c) for r in range(5) for c in range(5) if obs["grid_status"][r][c] == "SAFE"]
        if safe_cells:
            rr, cc = self.rng.choice(safe_cells)
            self.patrol_target = (
                (cc + 0.2 + self.rng.random() * 0.6) * cell_size,
                (rr + 0.2 + self.rng.random() * 0.6) * cell_size,
            )
        else:
            half = obs["map_size"] * 0.5
            self.patrol_target = (half, half)
        return self.patrol_target

    def _try_upgrade_gear_out_of_combat(self, obs: dict[str, Any]) -> BotAction | None:
        me = obs["self"]
        if obs["visible_fighters"] or (obs["tick"] - self.last_swapped_tick) <= 40:
            return None
        swap_a = self._better_bag_armor(me)
        if swap_a:
            self.last_swapped_tick = obs["tick"]
            return BotAction(action=ActionType.SWAP_ARMOR, item_id=swap_a[0], slot_index=swap_a[1])
        swap_f = self._better_bag_finisher(me)
        if swap_f:
            self.last_swapped_tick = obs["tick"]
            return BotAction(action=ActionType.SWAP_FINISHER, item_id=swap_f[0], slot_index=swap_f[1])
        return None


class AggressiveHunterBot(SmartBaseBot):
    """激進獵殺型：主動追擊敵人與搶空投，貼進有效射程才出招，善用 Finisher 與武器必殺收割。"""

    def decide(self, obs: dict[str, Any]) -> BotAction:
        me = obs["self"]
        if me["form"] == FormState.HUMAN.value:
            if me["energy"] >= 60.0:
                return BotAction(action=ActionType.TRANSFORM)
            if obs["visible_fighters"]:
                e = obs["visible_fighters"][0]
                mx, my = self._steer(obs, *_move_toward(e["x"], e["y"], me["x"], me["y"]))
                return BotAction(move_x=mx, move_y=my)
            px, py = self._pick_patrol(obs)
            mx, my = self._steer(obs, *_move_toward(me["x"], me["y"], px, py))
            return BotAction(move_x=mx, move_y=my)

        escape = self._safe_grid_target(obs)
        if escape:
            mx, my = self._steer(obs, *_move_toward(me["x"], me["y"], escape[0], escape[1]))
            return BotAction(move_x=mx, move_y=my)

        if me["special_form_unlocked"] and not me["special_form_active"] and (obs["tick"] - self.last_special_tick) > 10:
            self.last_special_tick = obs["tick"]
            return BotAction(action=ActionType.ACTIVATE_SPECIAL_FORM)

        if obs["visible_drops"]:
            d0 = min(obs["visible_drops"], key=lambda d: math.hypot(d["x"] - me["x"], d["y"] - me["y"]))
            dist = math.hypot(d0["x"] - me["x"], d0["y"] - me["y"])
            if dist <= 2.8:
                return BotAction(action=ActionType.INTERACT, interact_kind="PICKUP")
            if dist <= 18.0:
                mx, my = self._steer(obs, *_move_toward(me["x"], me["y"], d0["x"], d0["y"]))
                return BotAction(move_x=mx, move_y=my)

        gear_act = self._try_upgrade_gear_out_of_combat(obs)
        if gear_act:
            return gear_act

        atk_rng = self._effective_attack_range(me)

        if obs["visible_fighters"]:
            targets = sorted(
                obs["visible_fighters"],
                key=lambda t: (0 if t["form"] == "HUMAN" else (1 if t["low_energy_fx"] else 2), math.hypot(t["x"] - me["x"], t["y"] - me["y"])),
            )
            t = targets[0]
            dist = math.hypot(t["x"] - me["x"], t["y"] - me["y"])
            ax, ay = _move_toward(me["x"], me["y"], t["x"], t["y"])
            mx, my = self._steer(obs, ax, ay)

            if dist <= 5.0 and self._has_usable_armor_special(me):
                return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, action=ActionType.ARMOR_SPECIAL)
            if dist <= 5.0 and me["finisher_slots_energy"] >= 1.0 and me["cooldowns"]["finisher"] == 0:
                return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, action=ActionType.FINISHER, slot_index=0)
            if dist <= atk_rng and me["cooldowns"]["attack"] == 0:
                return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, action=ActionType.ATTACK)
            if 4.0 <= dist <= 12.0 and me["cooldowns"]["power_active"] == 0:
                return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, action=ActionType.POWER_ACTIVE)
            return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay)

        if obs["visible_monsters"]:
            m = min(obs["visible_monsters"], key=lambda x: math.hypot(x["x"] - me["x"], x["y"] - me["y"]))
            dist = math.hypot(m["x"] - me["x"], m["y"] - me["y"])
            ax, ay = _move_toward(me["x"], me["y"], m["x"], m["y"])
            mx, my = self._steer(obs, ax, ay)
            if dist <= atk_rng and me["cooldowns"]["attack"] == 0:
                return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, action=ActionType.ATTACK)
            return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay)

        for ad in obs["airdrops"]:
            if not ad["landed"] and math.hypot(ad["x"] - me["x"], ad["y"] - me["y"]) <= 95.0:
                mx, my = self._steer(obs, *_move_toward(me["x"], me["y"], ad["x"], ad["y"]))
                return BotAction(move_x=mx, move_y=my)

        px, py = self._pick_patrol(obs)
        mx, my = self._steer(obs, *_move_toward(me["x"], me["y"], px, py))
        return BotAction(move_x=mx, move_y=my, aim_x=mx, aim_y=my)


class VendingUpgraderBot(SmartBaseBot):
    """經濟構築型：打怪賺金幣、去販賣機升級 Power／擴槽／抽裝，並以滿級特殊形態與格擋接戰。"""

    def decide(self, obs: dict[str, Any]) -> BotAction:
        me = obs["self"]
        if me["form"] == FormState.HUMAN.value:
            if me["energy"] >= 60.0:
                return BotAction(action=ActionType.TRANSFORM)
            if obs["visible_fighters"]:
                e = obs["visible_fighters"][0]
                mx, my = self._steer(obs, *_move_toward(e["x"], e["y"], me["x"], me["y"]))
                return BotAction(move_x=mx, move_y=my)

        escape = self._safe_grid_target(obs)
        if escape:
            mx, my = self._steer(obs, *_move_toward(me["x"], me["y"], escape[0], escape[1]))
            return BotAction(move_x=mx, move_y=my)

        if me["special_form_unlocked"] and not me["special_form_active"] and (obs["tick"] - self.last_special_tick) > 10:
            self.last_special_tick = obs["tick"]
            return BotAction(action=ActionType.ACTIVATE_SPECIAL_FORM)

        if obs["visible_drops"]:
            d0 = min(obs["visible_drops"], key=lambda d: math.hypot(d["x"] - me["x"], d["y"] - me["y"]))
            dist = math.hypot(d0["x"] - me["x"], d0["y"] - me["y"])
            if dist <= 2.8:
                return BotAction(action=ActionType.INTERACT, interact_kind="PICKUP")
            if dist <= 22.0:
                mx, my = self._steer(obs, *_move_toward(me["x"], me["y"], d0["x"], d0["y"]))
                return BotAction(move_x=mx, move_y=my)

        gear_act = self._try_upgrade_gear_out_of_combat(obs)
        if gear_act:
            return gear_act

        if obs["visible_vending_machines"] and (me["coins"] >= 20 or len(me["bag_armors"]) >= 2):
            vm = min(obs["visible_vending_machines"], key=lambda v: math.hypot(v["x"] - me["x"], v["y"] - me["y"]))
            d = math.hypot(vm["x"] - me["x"], vm["y"] - me["y"])
            if d <= 3.8:
                if len(me["bag_armors"]) >= 2 or len(me["bag_finishers"]) >= 2:
                    return BotAction(action=ActionType.INTERACT, interact_kind="SELL_EXTRA")
                if me["coins"] >= 40 and (me["armor_slots"] < 2 or me["finisher_slots"] < 2):
                    return BotAction(action=ActionType.INTERACT, interact_kind="UPGRADE_DRIVER")
                if me["coins"] >= 30 and me["power_level"] < 3:
                    return BotAction(action=ActionType.INTERACT, interact_kind="UPGRADE_POWER")
                if me["coins"] >= 20:
                    return BotAction(action=ActionType.INTERACT, interact_kind="DRAW_ITEM")
            mx, my = self._steer(obs, *_move_toward(me["x"], me["y"], vm["x"], vm["y"]))
            return BotAction(move_x=mx, move_y=my)

        atk_rng = self._effective_attack_range(me)

        if obs["visible_monsters"]:
            m = min(obs["visible_monsters"], key=lambda x: math.hypot(x["x"] - me["x"], x["y"] - me["y"]))
            dist = math.hypot(m["x"] - me["x"], m["y"] - me["y"])
            ax, ay = _move_toward(me["x"], me["y"], m["x"], m["y"])
            mx, my = self._steer(obs, ax, ay)
            if dist <= atk_rng and me["cooldowns"]["attack"] == 0:
                return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, action=ActionType.ATTACK)
            return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay)

        if obs["visible_fighters"]:
            t = obs["visible_fighters"][0]
            dist = math.hypot(t["x"] - me["x"], t["y"] - me["y"])
            ax, ay = _move_toward(me["x"], me["y"], t["x"], t["y"])
            mx, my = self._steer(obs, ax, ay)
            if me["energy"] <= 30.0 and dist <= 4.5 and not me["defending"]:
                return BotAction(move_x=-ax * 0.5, move_y=-ay * 0.5, aim_x=ax, aim_y=ay, action=ActionType.DEFEND)
            if dist <= 5.0 and me["finisher_slots_energy"] >= 1.0 and me["cooldowns"]["finisher"] == 0:
                return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, action=ActionType.FINISHER, slot_index=0)
            if dist <= atk_rng and me["cooldowns"]["attack"] == 0:
                return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, action=ActionType.ATTACK)
            return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay)

        px, py = self._pick_patrol(obs)
        mx, my = self._steer(obs, *_move_toward(me["x"], me["y"], px, py))
        return BotAction(move_x=mx, move_y=my, aim_x=mx, aim_y=my)


class TacticalZBot(SmartBaseBot):
    """Z 軸與風箏型：主動切換遠程/Power 普攻型態，善用 Z 軸機動、閃避與主動避障拉打。"""

    def decide(self, obs: dict[str, Any]) -> BotAction:
        me = obs["self"]
        if me["form"] == FormState.HUMAN.value:
            if me["energy"] >= 60.0:
                return BotAction(action=ActionType.TRANSFORM)
            if obs["visible_fighters"]:
                e = obs["visible_fighters"][0]
                mx, my = self._steer(obs, *_move_toward(e["x"], e["y"], me["x"], me["y"]))
                return BotAction(move_x=mx, move_y=my)

        escape = self._safe_grid_target(obs)
        if escape:
            mx, my = self._steer(obs, *_move_toward(me["x"], me["y"], escape[0], escape[1]))
            return BotAction(move_x=mx, move_y=my)

        p = POWER_POOL.get(me["power"])
        if p and p.has_special_attack and p.special_attack_range >= 6.0 and me["attack_mode"] != "POWER":
            if (obs["tick"] - self.last_mode_switch_tick) > 10:
                self.last_mode_switch_tick = obs["tick"]
                return BotAction(action=ActionType.SWITCH_ATTACK_MODE)

        if obs["visible_drops"]:
            d0 = min(obs["visible_drops"], key=lambda d: math.hypot(d["x"] - me["x"], d["y"] - me["y"]))
            dist = math.hypot(d0["x"] - me["x"], d0["y"] - me["y"])
            if dist <= 2.8:
                return BotAction(action=ActionType.INTERACT, interact_kind="PICKUP")
            if dist <= 18.0:
                mx, my = self._steer(obs, *_move_toward(me["x"], me["y"], d0["x"], d0["y"]))
                return BotAction(move_x=mx, move_y=my)

        gear_act = self._try_upgrade_gear_out_of_combat(obs)
        if gear_act:
            return gear_act

        atk_rng = self._effective_attack_range(me)

        if obs["visible_fighters"]:
            t = obs["visible_fighters"][0]
            d = math.hypot(t["x"] - me["x"], t["y"] - me["y"])
            ax, ay = _move_toward(me["x"], me["y"], t["x"], t["y"])
            if d < 4.5 and me["z_layer"] == 0 and me.get("has_z_mobility"):
                return BotAction(move_x=-ax, move_y=-ay, aim_x=ax, aim_y=ay, action=ActionType.Z_MOBILITY)
            if d < 3.5 and me["cooldowns"]["dodge"] == 0:
                return BotAction(move_x=-ax, move_y=-ay, aim_x=ax, aim_y=ay, action=ActionType.DODGE)
            if d <= 5.0 and me["finisher_slots_energy"] >= 1.0 and me["cooldowns"]["finisher"] == 0:
                return BotAction(move_x=0.0, move_y=0.0, aim_x=ax, aim_y=ay, action=ActionType.FINISHER, slot_index=0)
            if d <= atk_rng and me["cooldowns"]["attack"] == 0:
                kx, ky = self._steer(obs, -ax, -ay) if d < atk_rng * 0.6 else (0.0, 0.0)
                return BotAction(move_x=kx * 0.6, move_y=ky * 0.6, aim_x=ax, aim_y=ay, action=ActionType.ATTACK)
            mx, my = self._steer(obs, ax, ay)
            return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay)

        if obs["visible_monsters"]:
            m = min(obs["visible_monsters"], key=lambda x: math.hypot(x["x"] - me["x"], x["y"] - me["y"]))
            dist = math.hypot(m["x"] - me["x"], m["y"] - me["y"])
            ax, ay = _move_toward(me["x"], me["y"], m["x"], m["y"])
            mx, my = self._steer(obs, ax, ay)
            if dist <= atk_rng and me["cooldowns"]["attack"] == 0:
                return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, action=ActionType.ATTACK)
            return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay)

        px, py = self._pick_patrol(obs)
        mx, my = self._steer(obs, *_move_toward(me["x"], me["y"], px, py))
        return BotAction(move_x=mx, move_y=my, aim_x=mx, aim_y=my)


def create_default_bot_roster() -> list[tuple[str, Any]]:
    bots: list[BaseBot] = [
        AggressiveHunterBot("激進獵殺 Bot-A", seed=11),
        VendingUpgraderBot("經濟投資 Bot-B", seed=22),
        TacticalZBot("Z軸風箏 Bot-C", seed=33),
        AggressiveHunterBot("激進獵殺 Bot-D", seed=44),
        VendingUpgraderBot("經濟投資 Bot-E", seed=55),
        TacticalZBot("Z軸風箏 Bot-F", seed=66),
    ]
    return [(b.name, b.decide) for b in bots]
