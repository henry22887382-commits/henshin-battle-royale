"""《變身大亂鬥》StrongBot — 綜合戰術與生存優化 AI。"""
from __future__ import annotations

import math
from typing import Any

from arena_sdk import ActionType, ARMOR_DATA, BaseArenaBot, BotAction, FINISHER_DATA, POWER_DATA, run_bot

N = 5
DIRS = [(math.cos(i * math.pi / 12.0), math.sin(i * math.pi / 12.0)) for i in range(24)]


def _norm(x: float, y: float) -> tuple[float, float]:
    d = math.hypot(x, y)
    return (x / d, y / d) if d > 1e-6 else (0.0, 0.0)


def _armor_val(aid: str) -> float:
    a = ARMOR_DATA.get(aid, {})
    if not a:
        return 10.0
    rng = a.get("attack_range", 2.5)
    dmg = a.get("attack_damage", 6.0)
    s = a.get("tier", 1) * 18.0 + dmg * 1.4
    if a.get("changes_basic_attack"):
        s += rng * (1.8 if rng >= 6.5 else 0.7)
    s += a.get("def_bonus", 0.0) * 20.0 + a.get("speed_bonus", 0.0) * 15.0
    if a.get("has_armor_finisher"):
        s += 10.0
    if a.get("anti_projectile") or a.get("grants_flight"):
        s += 12.0
    return s


def _finisher_val(fid: str) -> float:
    f = FINISHER_DATA.get(fid, {})
    if not f:
        return 10.0
    s = f.get("damage", 10.0) * 1.3 + f.get("range_radius", 4.0) * 1.8 + f.get("dash_distance", 0.0) * 0.9
    if f.get("is_high_tier"):
        s += 22.0
    if f.get("freeze_time_ticks", 0) > 0:
        s += 28.0
    if f.get("is_3d"):
        s += 8.0
    if f.get("status"):
        s += 6.0
    return s


def _power_val(pid: str, card: dict[str, Any] | None = None) -> float:
    pd = POWER_DATA.get(pid, {})
    c = card or pd
    s = c.get("tier", pd.get("tier", 1)) * 18.0
    s += (c.get("atk_mult", pd.get("atk_mult", 1.0)) - 1.0) * 45.0
    s += (c.get("def_mult", pd.get("def_mult", 1.0)) - 1.0) * 45.0
    s += (c.get("speed_mult", pd.get("speed_mult", 1.0)) - 1.0) * 40.0
    s -= (c.get("drain_mult", pd.get("drain_mult", 1.0)) - 1.0) * 30.0
    s += (pd.get("human_regen_mult", 1.0) - 1.0) * 18.0
    if c.get("has_special_attack", pd.get("has_special_attack")):
        s += 10.0
    if c.get("grants_z_mobility", pd.get("grants_z_mobility")):
        s += 8.0
    s += pd.get("vision_bonus", 0.0) * 0.25
    return s


class StrongBot(BaseArenaBot):
    name = "StrongBot"

    def on_init(self, fighter_id: str, static_map: dict[str, Any]) -> None:
        super().on_init(fighter_id, static_map)
        self.cell = float(static_map.get("cell_size", 100.0) or 100.0)
        self.map_size = float(static_map.get("map_size", 500.0) or 500.0)
        self.static_obs = [o for o in static_map.get("static_obstacles", []) if not o.get("destructible")]
        self.vms = static_map.get("vending_machines", []) or []
        self.tick = 0
        self.obs_cache: dict[str, tuple[float, float, float, float]] = {}
        for o in self.static_obs:
            self.obs_cache[str(o.get("id", f"{o['x']}_{o['y']}"))] = (
                o["x"], o["y"], o.get("w", 2.0) * 0.5, o.get("d", o.get("h", 2.0)) * 0.5
            )
        self.last_dir = (0.0, 0.0)
        self.pos_hist: list[tuple[float, float]] = []
        self.unstick_until = -1
        self.unstick_dir = (1.0, 0.0)
        self.sent_ticks: list[int] = []
        self.locks: dict[str, int] = {}
        self.drop_tries: dict[str, float] = {}
        self.dead_airdrops: set[str] = set()
        self.seen_enemies: dict[str, dict[str, Any]] = {}
        self.last_energy = 100.0
        self.last_form = "TRANSFORMED"
        self.hurt_tick = -999

    # ------------------------------------------------------------------ draft
    def draft_decide(self, draft_state: dict[str, Any]) -> dict[str, Any]:
        try:
            cards = draft_state.get("cards", []) or []
            if not cards:
                return {"decision": "SELECT", "power_id": ""}
            best = max(cards, key=lambda c: _power_val(c.get("id", ""), c))
            best_sc = _power_val(best.get("id", ""), best)
            coins = draft_state.get("coins", 0)
            rc = draft_state.get("reroll_count", 0)
            cost = draft_state.get("reroll_cost", 10)
            if best.get("tier", 1) <= 1 and best_sc < 28.0 and rc < 1 and coins >= cost + 20:
                return {"decision": "REROLL", "power_id": ""}
            return {"decision": "SELECT", "power_id": best["id"]}
        except Exception:
            cards = draft_state.get("cards") or [{}]
            return {"decision": "SELECT", "power_id": cards[0].get("id", "")}

    # ------------------------------------------------------------------ grid
    def _rc(self, x: float, y: float) -> tuple[int, int]:
        return max(0, min(N - 1, int(y // self.cell))), max(0, min(N - 1, int(x // self.cell)))

    def _cell_state(self, gs: list, x: float, y: float) -> str:
        if not gs:
            return "SAFE"
        if x < 0 or y < 0 or x >= self.map_size or y >= self.map_size:
            return "DROPPED"
        r, c = self._rc(x, y)
        return gs[r][c]

    def _drop_dist(self, gs: list, px: float, py: float) -> float:
        if not gs:
            return 999.0
        best = 999.0
        r0, c0 = self._rc(px, py)
        for r in range(max(0, r0 - 1), min(N, r0 + 2)):
            for c in range(max(0, c0 - 1), min(N, c0 + 2)):
                if gs[r][c] != "DROPPED":
                    continue
                x0, y0 = c * self.cell, r * self.cell
                d = math.hypot(max(x0 - px, 0.0, px - x0 - self.cell), max(y0 - py, 0.0, py - y0 - self.cell))
                if d < best:
                    best = d
        return best

    def _bfs(self, gs: list, sr: int, sc: int) -> dict[tuple[int, int], int]:
        dist = {(sr, sc): 0}
        q = [(sr, sc)]
        i = 0
        while i < len(q):
            r, c = q[i]
            i += 1
            for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                rr, cc = r + dr, c + dc
                if 0 <= rr < N and 0 <= cc < N and (rr, cc) not in dist and gs[rr][cc] != "DROPPED":
                    dist[(rr, cc)] = dist[(r, c)] + 1
                    q.append((rr, cc))
        return dist

    def _route(self, gs: list, mx: float, my: float, tx: float, ty: float) -> tuple[float, float]:
        if not gs:
            return tx, ty
        dist = math.hypot(tx - mx, ty - my)
        steps = max(1, int(dist / 6.0) + 1)
        if all(self._drop_dist(gs, mx + (tx - mx) * i / steps, my + (ty - my) * i / steps) > 3.0 for i in range(1, steps + 1)):
            return tx, ty
        mr, mc = self._rc(mx, my)
        tr, tc = self._rc(tx, ty)
        if (mr, mc) == (tr, tc):
            cs = self.cell
            return min(max(tx, mc * cs + 6.0), (mc + 1) * cs - 6.0), min(max(ty, mr * cs + 6.0), (mr + 1) * cs - 6.0)
        dmap = self._bfs(gs, tr, tc)
        best, bd = None, dmap.get((mr, mc), 99)
        for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            rr, cc = mr + dr, mc + dc
            if (rr, cc) in dmap and dmap[(rr, cc)] < bd:
                bd, best = dmap[(rr, cc)], (rr, cc)
        if best is None:
            return tx, ty
        rr, cc = best
        cs = self.cell
        if rr == mr:
            edge = max(cc, mc) * cs
            wy = min(max(my, rr * cs + 16.0), (rr + 1) * cs - 16.0)
            return (edge + (12.0 if cc > mc else -12.0)), wy
        edge = max(rr, mr) * cs
        wx = min(max(mx, cc * cs + 16.0), (cc + 1) * cs - 16.0)
        return wx, (edge + (12.0 if rr > mr else -12.0))

    def _home_point(self, gs: list, gc: list, mx: float, my: float) -> tuple[float, float]:
        if not gs:
            return 250.0, 250.0
        mr, mc = self._rc(mx, my)
        dist = self._bfs(gs, mr, mc)
        best, bs = (mr, mc), 1e18
        for r in range(N):
            for c in range(N):
                if gs[r][c] != "SAFE":
                    continue
                d = dist.get((r, c), abs(r - mr) + abs(c - mc) + 4)
                cen = abs(r - 2) + abs(c - 2)
                nb = sum(1 for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1))
                         if 0 <= r + dr < N and 0 <= c + dc < N and gs[r + dr][c + dc] == "SAFE")
                s = d * 1.1 + cen * 0.85 - nb * 0.4 + (0.6 if (r, c) == (2, 2) else 0.0)
                if s < bs:
                    bs, best = s, (r, c)
        if gs[best[0]][best[1]] != "SAFE" and dist:
            best = max(dist.keys(), key=lambda rc: (gc[rc[0]][rc[1]] if gc else 0) - dist[rc] * 15)
        r, c = best
        if (r, c) == (2, 2):
            return 250.0 + (24.0 if mx >= 250.0 else -24.0), 250.0 + (24.0 if my >= 250.0 else -24.0)
        return (c + 0.5) * self.cell, (r + 0.5) * self.cell

    # ------------------------------------------------------------------ steering
    def _steer(self, obs: dict[str, Any], me: dict[str, Any], mx: float, my: float,
               gx: float, gy: float, threats: list[tuple[float, float, float, float]], goal_w: float = 3.2) -> tuple[float, float]:
        g = _norm(gx, gy)
        if self.tick < self.unstick_until:
            g = self.unstick_dir
        if g == (0.0, 0.0) and not threats:
            return 0.0, 0.0

        gs = obs.get("grid_status") or []
        gc = obs.get("grid_countdown") or []
        cur_st = self._cell_state(gs, mx, my)
        on_ground = me.get("z_layer", 0) == 0 and me.get("standing_elev", 0) == 0
        near_obs = [o for o in self.obs_cache.values() if abs(o[0] - mx) < 16 and abs(o[1] - my) < 16] if on_ground else []

        hazards = []
        for w in obs.get("visible_warnings", []):
            hazards.append((w["x"], w["y"], w["r"] + 1.8, 12.0))
        for t in obs.get("visible_terrains", []):
            k = str(t.get("kind", ""))
            if any(x in k for x in ("FIRE", "POISON", "TOXIC", "LAVA", "STEAM")):
                hazards.append((t["x"], t["y"], t.get("r", 4.0) + 1.0, 3.0))

        cands = DIRS + ([g] if g != (0.0, 0.0) else [])
        best, bs = g, -1e18
        for ux, uy in cands:
            s = goal_w * (ux * g[0] + uy * g[1]) + 0.35 * (ux * self.last_dir[0] + uy * self.last_dir[1])
            for step, ow in ((2.0, 5.5), (4.2, 2.8), (7.5, 1.0)):
                px, py = mx + ux * step, my + uy * step
                if px < 3.0 or px > self.map_size - 3.0 or py < 3.0 or py > self.map_size - 3.0:
                    s -= ow * 1.6
                for ox, oy, hw, hh in near_obs:
                    if abs(px - ox) < hw + 0.95 and abs(py - oy) < hh + 0.95:
                        s -= ow
                        break
            if me.get("z_layer", 0) == 0 and gs:
                for step, dw in ((3.0, 180.0), (6.0, 50.0)):
                    px, py = mx + ux * step, my + uy * step
                    dd = self._drop_dist(gs, px, py)
                    if dd <= 0.0:
                        s -= dw
                    elif dd < 3.0:
                        s -= (3.0 - dd) * dw * 0.04
                    if cur_st == "SAFE" and self._cell_state(gs, px, py) == "WARNING":
                        pr, pc = self._rc(px, py)
                        cd = gc[pr][pc] if gc else 999
                        s -= 4.0 if cd < 120 else 1.2
            px, py = mx + ux * 5.0, my + uy * 5.0
            for hx, hy, hr, hw in hazards:
                d0 = math.hypot(mx - hx, my - hy)
                d1 = math.hypot(px - hx, py - hy)
                if d1 < hr:
                    s -= hw * (1.0 + (d0 - d1) / 5.0)
            for tx, ty, rad, tw in threats:
                nd = math.hypot(px - tx, py - ty)
                if nd < rad:
                    k = (rad - nd) / rad
                    s -= tw * (k + k * k * 1.8)
            if s > bs:
                bs, best = s, (ux, uy)
        self.last_dir = best
        return best

    # ------------------------------------------------------------------ action helpers
    def _can_act(self, me: dict[str, Any], reserve: int = 0) -> bool:
        recent = sum(1 for k in self.sent_ticks if self.tick - k < 21)
        return me.get("apm_remaining", 6) > reserve and recent < 5 - reserve

    def _ready(self, me: dict[str, Any], name: str, cd_key: str = "") -> bool:
        if self.tick < self.locks.get(name, 0):
            return False
        if cd_key and me.get("cooldowns", {}).get(cd_key, 0) > 1:
            return False
        return True

    def _out(self, mv: tuple[float, float], aim: tuple[float, float] | None = None,
             action: str = ActionType.NONE, lock: int = 4, slot: int = 0,
             item: str = "", kind: str = "", reason: str = "") -> BotAction:
        if aim is None or (abs(aim[0]) < 1e-6 and abs(aim[1]) < 1e-6):
            aim = mv if (mv[0] or mv[1]) else (1.0, 0.0)
        if action != ActionType.NONE:
            self.sent_ticks.append(self.tick)
            self.sent_ticks = self.sent_ticks[-12:]
            self.locks[action] = self.tick + lock
        return BotAction(move_x=mv[0], move_y=mv[1], aim_x=aim[0], aim_y=aim[1],
                         action=action, slot_index=slot, item_id=item, interact_kind=kind, reason=reason)

    def _weapon(self, me: dict[str, Any]) -> tuple[float, float, float, bool]:
        """Return (range, cooldown, proj_speed, is_ranged)."""
        pd = POWER_DATA.get(me.get("power", ""), {})
        if me.get("attack_mode") == "POWER" and pd.get("has_special_attack"):
            r = pd.get("special_attack_range", 8.0)
            return r, 10.0, 1.5, r >= 6.0
        best_r, best_cd, best_sp = 0.0, 10.0, 1.6
        for aid in me.get("armors", []):
            a = ARMOR_DATA.get(aid, {})
            if a.get("changes_basic_attack") and a.get("attack_range", 0.0) > best_r:
                best_r = a["attack_range"]
                best_cd = a.get("attack_cooldown", 10)
                best_sp = a.get("proj_speed", 1.6)
        if best_r > 0.0:
            return best_r, best_cd, best_sp, best_r >= 6.0
        r = 2.6 + pd.get("melee_range_bonus", 0.0)
        return r, 10.0, 1.6, False

    def _desired_mode(self, me: dict[str, Any]) -> str:
        pd = POWER_DATA.get(me.get("power", ""), {})
        if not pd.get("has_special_attack"):
            return "ARMOR"
        pr = pd.get("special_attack_range", 0.0)
        ar = max((ARMOR_DATA.get(aid, {}).get("attack_range", 2.6)
                  for aid in me.get("armors", []) if ARMOR_DATA.get(aid, {}).get("changes_basic_attack")), default=2.6)
        return "POWER" if pr > ar + 0.5 else "ARMOR"

    # ------------------------------------------------------------------ main decide
    def decide(self, obs: dict[str, Any]) -> BotAction:
        try:
            return self._decide(obs)
        except Exception:
            try:
                me = obs["self"]
                if me.get("form") == "HUMAN" and me.get("energy", 0) >= 60.0:
                    return BotAction(action=ActionType.TRANSFORM, reason="fallback_tf")
                return BotAction(move_x=250.0 - me["x"], move_y=250.0 - me["y"], reason="fallback")
            except Exception:
                return BotAction()

    def _decide(self, obs: dict[str, Any]) -> BotAction:
        me = obs["self"]
        self.tick = obs.get("tick", self.tick + 1)
        self.cell = float(obs.get("cell_size", self.cell) or 100.0)
        gs = obs.get("grid_status") or []
        gc = obs.get("grid_countdown") or []

        for o in obs.get("visible_obstacles", []):
            self.obs_cache[str(o.get("id", f"{o['x']}_{o['y']}"))] = (
                o["x"], o["y"], o.get("w", 2.0) * 0.5, o.get("d", o.get("h", 2.0)) * 0.5
            )

        # 3-tick delay compensation
        mx = max(1.0, min(self.map_size - 1.0, me["x"] + me.get("vx", 0.0) * 2.0))
        my = max(1.0, min(self.map_size - 1.0, me["y"] + me.get("vy", 0.0) * 2.0))
        human = me.get("form") == "HUMAN"
        energy = me.get("energy", 0.0)
        if energy < self.last_energy - 2.0 and me.get("form") == self.last_form:
            self.hurt_tick = self.tick
        self.last_energy = energy
        self.last_form = me.get("form", "TRANSFORMED")

        # Stuck detection
        self.pos_hist.append((me["x"], me["y"]))
        if len(self.pos_hist) > 20:
            self.pos_hist.pop(0)
        if me.get("casting") or me.get("switching"):
            self.pos_hist.clear()
            self.last_dir = (0.0, 0.0)
            return BotAction(reason="busy")
        if len(self.pos_hist) >= 20 and self.tick >= self.unstick_until:
            ox, oy = self.pos_hist[0]
            if math.hypot(me["x"] - ox, me["y"] - oy) < 1.0 and (self.last_dir[0] or self.last_dir[1]):
                sign = 1.0 if (self.tick // 35) % 2 == 0 else -1.0
                self.unstick_dir = (-self.last_dir[1] * sign, self.last_dir[0] * sign)
                self.unstick_until = self.tick + 12
                self.pos_hist.clear()

        foes = [f for f in obs.get("visible_fighters", []) if f.get("id") != me["id"] and f.get("form") != "ELIMINATED"]
        for f in foes:
            f["d"] = math.hypot(f["x"] - mx, f["y"] - my)
            self.seen_enemies[f["id"]] = {**f, "seen": self.tick}
        foes.sort(key=lambda f: f["d"])

        mobs = obs.get("visible_monsters", []) or []
        for m in mobs:
            m["d"] = math.hypot(m["x"] - mx, m["y"] - my)
        mobs.sort(key=lambda m: m["d"])

        threats: list[tuple[float, float, float, float]] = []
        for m in mobs:
            if m.get("is_boss"):
                threats.append((m["x"], m["y"], 28.0, 12.0))
            elif m.get("is_elite"):
                threats.append((m["x"], m["y"], 18.0, 6.0))
            else:
                threats.append((m["x"], m["y"], 12.0 if human else 7.0, 7.0 if human else 2.5))
        if human:
            for e in self.seen_enemies.values():
                if self.tick - e["seen"] < 50:
                    threats.append((e["x"], e["y"], 50.0, 14.0))

        # 1. Warnings
        for w in obs.get("visible_warnings", []):
            dx, dy = mx - w["x"], my - w["y"]
            d = math.hypot(dx, dy)
            if d <= w["r"] + 2.0:
                ex, ey = _norm(dx, dy) if d > 0.05 else (1.0, 0.0)
                mv = self._steer(obs, me, mx, my, ex, ey, threats, 8.0)
                if not human and w.get("eta_ticks", 99) <= 9 and self._can_act(me) and self._ready(me, ActionType.DODGE, "dodge"):
                    return self._out(mv, mv, ActionType.DODGE, 16, reason="dodge_warn")
                return self._out(mv, mv, reason="leave_warn")

        # 2. Human form
        if human:
            if energy >= 60.0 and self._can_act(me) and self._ready(me, ActionType.TRANSFORM):
                return self._out(self.last_dir, None, ActionType.TRANSFORM, 5, reason="transform")
            st = self._cell_state(gs, mx, my)
            if st != "SAFE":
                hx, hy = self._home_point(gs, gc, mx, my)
                wx, wy = self._route(gs, mx, my, hx, hy)
                return self._out(self._steer(obs, me, mx, my, wx - mx, wy - my, threats, 6.0), reason="human_zone")
            if threats:
                hx, hy = self._home_point(gs, gc, mx, my)
                mv = self._steer(obs, me, mx, my, (hx - mx) * 0.25, (hy - my) * 0.25, threats, 2.5)
                return self._out(mv, mv, reason="human_flee")
            return self._out((0.0, 0.0), reason="human_regen")

        # 3. Incoming projectiles
        for p in obs.get("visible_projectiles", []):
            if p.get("owner_id") == me["id"]:
                continue
            if p.get("z_layer", 0) != me.get("z_layer", 0) and not p.get("is_3d"):
                continue
            vx, vy = p.get("vx", 0.0), p.get("vy", 0.0)
            v2 = vx * vx + vy * vy
            if v2 < 1e-4:
                continue
            rx, ry = mx - p["x"], my - p["y"]
            tt = (rx * vx + ry * vy) / v2
            if 0.0 < tt < 14.0:
                cx, cy = rx - vx * tt, ry - vy * tt
                if math.hypot(cx, cy) < p.get("radius", 0.6) + 1.8:
                    side = _norm(-vy, vx)
                    if side[0] * cx + side[1] * cy < 0:
                        side = (-side[0], -side[1])
                    mv = self._steer(obs, me, mx, my, side[0], side[1], threats, 6.0)
                    if tt < 8.0 and self._can_act(me) and self._ready(me, ActionType.DODGE, "dodge"):
                        return self._out(mv, (-rx, -ry), ActionType.DODGE, 16, reason="dodge_proj")
                    if not (foes and foes[0]["d"] <= self._weapon(me)[0] + 0.5):
                        return self._out(mv, (-rx, -ry), reason="strafe_proj")

        # 4. Zone escape
        cur_st = self._cell_state(gs, mx, my)
        mr, mc = self._rc(mx, my)
        cur_cd = gc[mr][mc] if gc else 999
        home_x, home_y = self._home_point(gs, gc, mx, my)
        escaping = cur_st != "SAFE"
        if escaping and (cur_st == "DROPPED" or cur_cd < 200 or not (foes and foes[0]["d"] < 14)):
            wx, wy = self._route(gs, mx, my, home_x, home_y)
            mv = self._steer(obs, me, mx, my, wx - mx, wy - my, threats, 7.0)
            if me.get("has_z_mobility") and me.get("z_layer", 0) == 0 and (cur_st == "DROPPED" or cur_cd < 40):
                if self._can_act(me) and self._ready(me, ActionType.Z_MOBILITY):
                    return self._out(mv, None, ActionType.Z_MOBILITY, 24, reason="air_escape")
            wrng, wcd, wspd, _ = self._weapon(me)
            if foes and foes[0]["d"] <= wrng + 0.6 and self._can_act(me, 1) and self._ready(me, ActionType.ATTACK, "attack"):
                e = foes[0]
                return self._out(mv, (e["x"] - mx, e["y"] - my), ActionType.ATTACK, int(wcd), reason="escape_hit")
            return self._out(mv, mv, reason="zone_escape")

        # 5. Special form awaken
        near = foes[0] if foes else None
        if (me.get("special_form_unlocked") or me.get("has_final_enhancer")) and not me.get("special_form_active"):
            if energy >= 42.0 and (energy >= 72.0 or (near and near["d"] < 26.0 and near["form"] != "HUMAN")):
                if self._can_act(me) and self._ready(me, ActionType.SPECIAL_FORM):
                    return self._out(self.last_dir, None, ActionType.SPECIAL_FORM, 20, reason="special_form")

        # 6. Attack mode sync
        want_mode = self._desired_mode(me)
        if me.get("attack_mode", "ARMOR") != want_mode and (not near or near["d"] > 12.0):
            if self._can_act(me, 2) and self._ready(me, ActionType.SWITCH_ATTACK_MODE):
                return self._out(self.last_dir, None, ActionType.SWITCH_ATTACK_MODE, 20, reason="switch_mode")

        # 7. Combat / Opportunistic kills
        if near:
            act = self._combat(obs, me, mx, my, foes, threats, escaping, home_x, home_y)
            if act is not None:
                return act

        # 8. Safe detransform to recover energy
        near_d = near["d"] if near else 999.0
        mobs_close = any(m["d"] < 20.0 for m in mobs)
        if (energy <= 28.0 and cur_st == "SAFE" and near_d > 42.0 and not mobs_close
                and me.get("z_layer", 0) == 0 and not obs.get("visible_warnings")
                and not any(s in ("BURN", "POISON") for s in me.get("statuses", []))
                and self._can_act(me) and self._ready(me, ActionType.DETRANSFORM)):
            return self._out((0.0, 0.0), None, ActionType.DETRANSFORM, 16, reason="safe_regen")

        # 9. Equip upgrades when quiet
        if near_d > 14.0 and not any(m["d"] < 10.0 for m in mobs) and self.tick - self.hurt_tick > 14 and self._can_act(me, 1):
            eq = self._equip(me)
            if eq is not None:
                return eq

        # 10. Loot drops & airdrops
        if near_d > 10.0:
            loot = self._loot(obs, me, mx, my, gs, threats)
            if loot is not None:
                return loot

        # 11. Vending machine economy
        if near_d > 24.0 and not any(m["d"] < 12.0 for m in mobs) and energy >= 25.0:
            shop = self._shop(obs, me, mx, my, gs, threats)
            if shop is not None:
                return shop

        # 12. Farm PvE mobs
        if energy > 38.0:
            farm = self._farm(obs, me, mx, my, gs, mobs, threats)
            if farm is not None:
                return farm

        # 13. Patrol safe home
        hd = math.hypot(home_x - mx, home_y - my)
        if hd > 26.0:
            wx, wy = self._route(gs, mx, my, home_x, home_y)
            mv = self._steer(obs, me, mx, my, wx - mx, wy - my, threats, 3.0)
            return self._out(mv, mv, reason="to_home")
        ang = (self.tick * 0.04) % (2.0 * math.pi)
        px, py = home_x + math.cos(ang) * 20.0, home_y + math.sin(ang) * 20.0
        mv = self._steer(obs, me, mx, my, px - mx, py - my, threats, 2.5)
        return self._out(mv, mv, reason="patrol")

    # ------------------------------------------------------------------ combat
    def _combat(self, obs: dict[str, Any], me: dict[str, Any], mx: float, my: float,
                foes: list[dict[str, Any]], threats: list[tuple[float, float, float, float]],
                escaping: bool, home_x: float, home_y: float) -> BotAction | None:
        wrng, wcd, wspd, wranged = self._weapon(me)
        energy = me.get("energy", 0.0)

        # Pick best target within engagement range
        best_e, best_sc = None, -1e9
        for e in foes:
            d = e["d"]
            if d > 38.0:
                continue
            sc = -d
            if e.get("form") == "HUMAN":
                sc += 48.0
            if e.get("casting") or e.get("switching"):
                sc += 20.0
            if e.get("low_energy_fx"):
                sc += 14.0
            if any(st in ("FREEZE", "SLEEP", "STUN", "PARALYZE") for st in e.get("statuses", [])):
                sc += 12.0
            if e.get("special_form") and not me.get("special_form_active"):
                sc -= 26.0
            if e.get("z_layer", 0) != me.get("z_layer", 0) and not wranged:
                sc -= 14.0
            if sc > best_sc:
                best_sc, best_e = sc, e
        if best_e is None:
            return None

        e = best_e
        d = e["d"]
        easy = (e.get("form") == "HUMAN" or e.get("casting") or e.get("switching")
                or e.get("low_energy_fx"))
        near_tr = sum(1 for f in foes if f["d"] < 24.0 and f.get("form") != "HUMAN")
        gear_me = sum(_armor_val(a) for a in me.get("armors", [])) + (me.get("power_level", 1) - 1) * 22.0
        gear_e = sum(_armor_val(a) for a in e.get("armors", []))
        advantage = energy + gear_me * 0.25 - gear_e * 0.2 - max(0, near_tr - 1) * 18.0
        if me.get("special_form_active"):
            advantage += 35.0
        if e.get("special_form"):
            advantage -= 35.0

        engage = (easy and (near_tr <= 1 or d < 10.0)) or (advantage >= 36.0 and energy >= 26.0) or (d < 8.0)
        if e.get("special_form") and not me.get("special_form_active") and not easy and d > 6.0:
            engage = False

        lead = min(8.0, d / max(0.8, wspd)) * 0.75
        ax = e["x"] + e.get("vx", 0.0) * lead - mx
        ay = e["y"] + e.get("vy", 0.0) * lead - my

        if engage and not escaping:
            # Finisher burst (save slot energy if target is already HUMAN)
            if e.get("form") != "HUMAN" and me.get("finishers") and self._can_act(me) and self._ready(me, ActionType.FINISHER, "finisher"):
                ranked_fins = sorted(enumerate(me["finishers"]), key=lambda kv: -_finisher_val(kv[1]))
                for si, fid in ranked_fins:
                    fd = FINISHER_DATA.get(fid, {})
                    if me.get("finisher_slots_energy", 0.0) < fd.get("slot_cost", 1.0):
                        continue
                    if e.get("z_layer", 0) != me.get("z_layer", 0) and not fd.get("is_3d"):
                        continue
                    reach = 26.0 if fd.get("freeze_time_ticks", 0) > 0 else (fd.get("range_radius", 4.0) + fd.get("dash_distance", 0.0) * 0.8)
                    if d <= reach:
                        return self._out(_norm(ax, ay), (ax, ay), ActionType.FINISHER, 18, slot=si, reason="finisher")

            # Power active / Armor special
            if d <= 10.0 and me.get("cooldowns", {}).get("power_active", 1) == 0 and self._can_act(me, 1) and self._ready(me, ActionType.POWER_ACTIVE):
                return self._out(_norm(ax, ay), (ax, ay), ActionType.POWER_ACTIVE, 24, reason="power_act")
            if d <= 11.0 and me.get("finisher_slots_energy", 0.0) >= 1.0 and self._can_act(me, 2) and self._ready(me, ActionType.ARMOR_SPECIAL, "armor_special"):
                if any(ARMOR_DATA.get(a, {}).get("has_armor_finisher") for a in me.get("armors", [])):
                    return self._out(_norm(ax, ay), (ax, ay), ActionType.ARMOR_SPECIAL, 28, reason="armor_sp")

            # Positioning
            toward = _norm(ax, ay)
            if wranged:
                ideal = min(wrng * 0.78, 13.5)
                if d > ideal + 1.5:
                    gx, gy = toward
                elif d < ideal - 2.2:
                    gx, gy = -toward[0], -toward[1]
                else:
                    sign = 1.0 if (self.tick // 22) % 2 == 0 else -1.0
                    gx, gy = -toward[1] * sign, toward[0] * sign
            else:
                gx, gy = toward if d > wrng * 0.65 else (-toward[1], toward[0])

            mv = self._steer(obs, me, mx, my, gx, gy, threats, 4.5)
            if d <= wrng + 0.6 and self._can_act(me) and self._ready(me, ActionType.ATTACK, "attack"):
                if e.get("z_layer", 0) == me.get("z_layer", 0) or wranged:
                    return self._out(mv, (ax, ay), ActionType.ATTACK, int(wcd), reason="fight")
            return self._out(mv, (ax, ay), reason="position")

        # Retreat & kite while backing toward home
        if d < 32.0:
            away = _norm(mx - e["x"], my - e["y"])
            to_home = _norm(home_x - mx, home_y - my)
            gx, gy = away[0] + to_home[0] * 0.7, away[1] + to_home[1] * 0.7
            flee_th = threats + [(f["x"], f["y"], 28.0, 6.0) for f in foes]
            mv = self._steer(obs, me, mx, my, gx, gy, flee_th, 4.0)
            if d <= wrng + 0.6 and self._can_act(me, 1) and self._ready(me, ActionType.ATTACK, "attack"):
                if e.get("z_layer", 0) == me.get("z_layer", 0) or wranged:
                    return self._out(mv, (ax, ay), ActionType.ATTACK, int(wcd), reason="kite_back")
            return self._out(mv, (ax, ay) if wranged else mv, reason="retreat")
        return None

    # ------------------------------------------------------------------ sub-behaviours
    def _equip(self, me: dict[str, Any]) -> BotAction | None:
        for bag_k, eq_k, slot_k, val_fn, act in (
            ("bag_armors", "armors", "armor_slots", _armor_val, ActionType.SWAP_ARMOR),
            ("bag_finishers", "finishers", "finisher_slots", _finisher_val, ActionType.SWAP_FINISHER),
        ):
            bag = me.get(bag_k) or []
            if not bag or not self._ready(me, act):
                continue
            eq = me.get(eq_k) or []
            cands = [x for x in bag if x not in eq]
            if not cands:
                continue
            best = max(cands, key=val_fn)
            if len(eq) < me.get(slot_k, 1):
                return self._out((0.0, 0.0), None, act, 12, slot=len(eq), item=best, reason="equip")
            worst_i = min(range(len(eq)), key=lambda i: val_fn(eq[i]))
            if val_fn(best) > val_fn(eq[worst_i]) + 6.0:
                return self._out((0.0, 0.0), None, act, 12, slot=worst_i, item=best, reason="upgrade_gear")
        bp = me.get("bag_powers") or []
        if bp and me.get("power_level", 1) == 1 and self._ready(me, ActionType.SWAP_POWER):
            best_p = max(bp, key=lambda p: _power_val(p))
            if _power_val(best_p) > _power_val(me.get("power", "")) + 14.0:
                return self._out((0.0, 0.0), None, ActionType.SWAP_POWER, 16, item=best_p, reason="swap_power")
        return None

    def _loot(self, obs: dict[str, Any], me: dict[str, Any], mx: float, my: float,
              gs: list, threats: list[tuple[float, float, float, float]]) -> BotAction | None:
        reach = 2.0 + POWER_DATA.get(me.get("power", ""), {}).get("pickup_radius_bonus", 0.0)
        drops = [d for d in obs.get("visible_drops", [])
                 if self.drop_tries.get(d["id"], 0) < 4 and self._cell_state(gs, d["x"], d["y"]) == "SAFE"]
        if drops:
            d0 = min(drops, key=lambda d: (d["x"] - mx) ** 2 + (d["y"] - my) ** 2)
            dist = math.hypot(d0["x"] - mx, d0["y"] - my)
            if dist <= reach and math.hypot(d0["x"] - me["x"], d0["y"] - me["y"]) <= reach:
                if self._can_act(me, 1) and self._ready(me, ActionType.INTERACT):
                    self.drop_tries[d0["id"]] = self.drop_tries.get(d0["id"], 0) + 1
                    return self._out((0.0, 0.0), None, ActionType.INTERACT, 8, kind="PICKUP", reason="pickup")
                return self._out((0.0, 0.0), reason="pickup_wait")
            self.drop_tries[d0["id"]] = self.drop_tries.get(d0["id"], 0) + 0.02
            wx, wy = self._route(gs, mx, my, d0["x"], d0["y"])
            return self._out(self._steer(obs, me, mx, my, wx - mx, wy - my, threats, 4.0), reason="to_drop")
        for a in obs.get("airdrops", []):
            aid = str(a.get("id", f"{a['x']}_{a['y']}"))
            if aid in self.dead_airdrops or self._cell_state(gs, a["x"], a["y"]) != "SAFE":
                continue
            if (a.get("landed") or a.get("eta_ticks", 999) <= 180) and me.get("energy", 0.0) > 38.0:
                d = math.hypot(a["x"] - mx, a["y"] - my)
                if a.get("landed") and d < 7.0:
                    self.dead_airdrops.add(aid)
                    continue
                if d <= 120.0:
                    wx, wy = self._route(gs, mx, my, a["x"], a["y"])
                    return self._out(self._steer(obs, me, mx, my, wx - mx, wy - my, threats, 3.5), reason="to_airdrop")
        return None

    def _shop(self, obs: dict[str, Any], me: dict[str, Any], mx: float, my: float,
              gs: list, threats: list[tuple[float, float, float, float]]) -> BotAction | None:
        costs = me.get("shop_costs") or {}
        coins = me.get("coins", 0)
        c_draw = costs.get("draw", 25)
        c_up = costs.get("upgrade_power", 50)
        c_drv = costs.get("upgrade_driver", 55)
        n_arm = len(me.get("armors") or []) + len(me.get("bag_armors") or [])
        n_fin = len(me.get("finishers") or []) + len(me.get("bag_finishers") or [])
        extras = max(0, n_arm - me.get("armor_slots", 1)) + max(0, n_fin - me.get("finisher_slots", 1))
        want = None
        if extras >= 2:
            want = "SELL_EXTRA"
        elif n_arm == 0 and coins >= c_draw:
            want = "DRAW_ITEM"
        elif me.get("power_level", 1) < 3 and coins >= c_up:
            want = "UPGRADE_POWER"
        elif (me.get("armor_slots", 1) < 2 or me.get("finisher_slots", 1) < 2) and coins >= c_drv:
            want = "UPGRADE_DRIVER"
        elif coins >= c_draw and (n_arm < me.get("armor_slots", 1) or n_fin < me.get("finisher_slots", 1)):
            want = "DRAW_ITEM"
        if not want:
            return None

        vms = [v for v in (obs.get("known_vending_machines") or self.vms)
               if self._cell_state(gs, v["x"], v["y"]) == "SAFE" and self._drop_dist(gs, v["x"], v["y"]) > 1.5]
        if not vms:
            return None
        vm = min(vms, key=lambda v: (v["x"] - mx) ** 2 + (v["y"] - my) ** 2)
        d = math.hypot(vm["x"] - mx, vm["y"] - my)
        if d > 170.0:
            return None
        if d <= 3.8 and math.hypot(vm["x"] - me["x"], vm["y"] - me["y"]) <= 4.0:
            if self._can_act(me, 1) and self._ready(me, ActionType.INTERACT):
                return self._out((0.0, 0.0), (vm["x"] - mx, vm["y"] - my), ActionType.INTERACT, 24, kind=want, reason=f"vm_{want}")
            return self._out((0.0, 0.0), reason="vm_wait")
        wx, wy = self._route(gs, mx, my, vm["x"], vm["y"])
        return self._out(self._steer(obs, me, mx, my, wx - mx, wy - my, threats, 4.5), reason="to_vm")

    def _farm(self, obs: dict[str, Any], me: dict[str, Any], mx: float, my: float,
              gs: list, mobs: list[dict[str, Any]], threats: list[tuple[float, float, float, float]]) -> BotAction | None:
        wrng, wcd, _, wranged = self._weapon(me)
        targets = [m for m in mobs if not m.get("is_boss") and self._cell_state(gs, m["x"], m["y"]) == "SAFE"
                   and (not m.get("is_elite") or (me.get("armors") and me.get("energy", 0.0) > 55.0))]
        if not targets:
            return None
        m = targets[0]
        d = m["d"]
        toward = _norm(m["x"] - mx, m["y"] - my)
        ideal = max(1.6, wrng * (0.78 if wranged else 0.6))
        if d > ideal + 0.8:
            gx, gy = toward
        elif wranged and d < ideal * 0.65:
            gx, gy = -toward[0], -toward[1]
        else:
            gx, gy = -toward[1], toward[0]
        others = [(o["x"], o["y"], 20.0 if o.get("is_boss") or o.get("is_elite") else 6.0, 4.0) for o in mobs if o is not m]
        mv = self._steer(obs, me, mx, my, gx, gy, others, 4.0)
        aim = (m["x"] - mx, m["y"] - my)
        if d <= wrng + 0.6 and self._can_act(me, 1) and self._ready(me, ActionType.ATTACK, "attack"):
            return self._out(mv, aim, ActionType.ATTACK, int(wcd), reason="farm")
        return self._out(mv, aim, reason="farm_move")


if __name__ == "__main__":
    run_bot(StrongBot)
