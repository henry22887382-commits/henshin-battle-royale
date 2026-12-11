"""《變身大亂鬥》參賽選手提交檔 (submission/bot.py) — Opus 生存優先戰術 Bot

策略重點：
1. 名次分遠大於擊殺分：生存優先，避開多人混戰、Boss 與危險地形。
2. N 宮格縮圈：以 BFS 規劃不經 DROPPED 格的路徑，提早移往靠中心的安全格。
3. 16 方向轉向評分：同時考慮目標、障礙物、崩塌格、預警圈、危險地形與威脅。
4. 機會擊殺：優先打肉身／讀條／低能量的落單敵人（肉身受擊即死）。
5. 發育：安全時刷小怪、抽獎、擴槽、升級 Power；低能量且安全時主動退肉身回能。
"""
from __future__ import annotations

import math
from typing import Any

from arena_sdk import ActionType, ARMOR_DATA, BaseArenaBot, BotAction, FINISHER_DATA, POWER_DATA, run_bot

N = 5
DIRS = [(math.cos(i * math.pi / 8.0), math.sin(i * math.pi / 8.0)) for i in range(16)]


def _hyp(x: float, y: float) -> float:
    return math.sqrt(x * x + y * y)


class MySubmissionBot(BaseArenaBot):
    name = "Opus"

    def on_init(self, fighter_id: str, static_map: dict[str, Any]) -> None:
        super().on_init(fighter_id, static_map)
        self.cell = float(static_map.get("cell_size", 100.0) or 100.0)
        self.map_size = float(static_map.get("map_size", 500.0) or 500.0)
        self.static_obs = [o for o in static_map.get("static_obstacles", []) if not o.get("destructible")]
        self.tick = 0
        self.last_pos: tuple[float, float] | None = None
        self.stuck = 0
        self.unstick_ticks = 0
        self.unstick_dir = (1.0, 0.0)
        self.mode_switched = False
        self.wander: tuple[float, float] | None = None
        self.wander_t = 0
        self.last_aggressor: dict[str, int] = {}

    # ------------------------------------------------------------------ draft
    def draft_decide(self, draft_state: dict[str, Any]) -> dict[str, Any]:
        try:
            cards = draft_state.get("cards", [])
            if not cards:
                return {"decision": "SELECT", "power_id": ""}

            def score(c: dict[str, Any]) -> float:
                pd = POWER_DATA.get(c.get("id", ""), {})
                s = c.get("tier", 1) * 2.0
                s += (c.get("def_mult", 1.0) - 1.0) * 8.0
                s += (c.get("speed_mult", 1.0) - 1.0) * 8.0
                s += (c.get("atk_mult", 1.0) - 1.0) * 5.0
                s -= (c.get("drain_mult", 1.0) - 1.0) * 6.0
                s += (pd.get("human_regen_mult", 1.0) - 1.0) * 3.0
                s += 0.8 if c.get("grants_z_mobility") else 0.0
                s += 1.0 if c.get("has_special_attack") else 0.0
                s += pd.get("vision_bonus", 0.0) * 0.05
                return s

            best = max(cards, key=score)
            if (best.get("tier", 1) <= 1 and draft_state.get("reroll_count", 0) == 0
                    and draft_state.get("coins", 0) >= draft_state.get("reroll_cost", 10) + 20):
                return {"decision": "REROLL", "power_id": ""}
            return {"decision": "SELECT", "power_id": best["id"]}
        except Exception:
            return {"decision": "SELECT", "power_id": ""}

    # ------------------------------------------------------------------ helpers
    def _rc(self, x: float, y: float) -> tuple[int, int]:
        return max(0, min(N - 1, int(y // self.cell))), max(0, min(N - 1, int(x // self.cell)))

    def _cell_state(self, gs, x: float, y: float) -> str:
        if not gs:
            return "SAFE"
        if x < 0 or y < 0 or x >= self.map_size or y >= self.map_size:
            return "DROPPED"
        r, c = self._rc(x, y)
        return gs[r][c]

    def _countdown(self, gc, r: int, c: int) -> int:
        try:
            return int(gc[r][c])
        except Exception:
            return 0

    def _home_cell(self, obs, mx: float, my: float) -> tuple[int, int]:
        gs = obs.get("grid_status") or []
        mr, mc = self._rc(mx, my)
        if not gs:
            return 2, 2
        # BFS distances over non-DROPPED cells
        dist = self._bfs(gs, mr, mc)
        best, bs = (mr, mc), 1e18
        for r in range(N):
            for c in range(N):
                if gs[r][c] != "SAFE":
                    continue
                d = dist.get((r, c))
                if d is None:
                    d = abs(r - mr) + abs(c - mc) + 3
                cen = abs(r - 2) + abs(c - 2)
                # count safe neighbours (cells surrounded by safe cells drop later)
                nb = 0
                for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    rr, cc = r + dr, c + dc
                    if 0 <= rr < N and 0 <= cc < N and gs[rr][cc] == "SAFE":
                        nb += 1
                s = d * 1.0 + cen * 0.9 - nb * 0.35
                if (r, c) == (2, 2):
                    s += 0.6  # boss plaza
                if s < bs:
                    bs, best = s, (r, c)
        return best

    def _bfs(self, gs, sr: int, sc: int) -> dict[tuple[int, int], int]:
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

    def _path_waypoint(self, gs, mx: float, my: float, tr: int, tc: int) -> tuple[float, float]:
        mr, mc = self._rc(mx, my)
        cx, cy = (tc + 0.5) * self.cell, (tr + 0.5) * self.cell
        if (mr, mc) == (tr, tc) or not gs:
            return cx, cy
        # BFS from target back to find next cell
        dist = self._bfs(gs, tr, tc)
        best, bd = None, dist.get((mr, mc), 99)
        for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            rr, cc = mr + dr, mc + dc
            if (rr, cc) in dist and dist[(rr, cc)] < bd:
                bd, best = dist[(rr, cc)], (rr, cc)
        if best is None:
            return cx, cy
        rr, cc = best
        # aim at the shared edge midpoint region, biased to cell centre
        ex = (cc + 0.5) * self.cell
        ey = (rr + 0.5) * self.cell
        if rr == mr:  # horizontal move: keep y within current row safely
            ey = min(max(my, mr * self.cell + 15), (mr + 1) * self.cell - 15)
        else:
            ex = min(max(mx, mc * self.cell + 15), (mc + 1) * self.cell - 15)
        return ex, ey

    def _steer(self, obs, me, dx: float, dy: float, threats=None, avoid_r: float = 0.0) -> tuple[float, float]:
        """Pick one of 16 directions balancing goal vs hazards."""
        mx, my = me["x"], me["y"]
        L = _hyp(dx, dy)
        if L < 0.05 and not threats:
            return 0.0, 0.0
        gx, gy = (dx / L, dy / L) if L >= 0.05 else (0.0, 0.0)
        gs = obs.get("grid_status") or []
        gc = obs.get("grid_countdown") or []
        on_ground = me.get("z_layer", 0) == 0
        mr, mc = self._rc(mx, my)
        cur_state = self._cell_state(gs, mx, my)

        rects = []
        for o in obs.get("visible_obstacles", []):
            if abs(o["x"] - mx) < 14 and abs(o["y"] - my) < 14:
                rects.append((o["x"], o["y"], o.get("w", 2.0) * 0.5 + 1.1, o.get("h", 2.0) * 0.5 + 1.1))
        for o in self.static_obs:
            if abs(o["x"] - mx) < 14 and abs(o["y"] - my) < 14:
                rects.append((o["x"], o["y"], o.get("w", 2.0) * 0.5 + 1.1, o.get("h", 2.0) * 0.5 + 1.1))
        if not on_ground or me.get("standing_elev", 0) > 0:
            rects = []
        hazards = []
        for w in obs.get("visible_warnings", []):
            hazards.append((w["x"], w["y"], w["r"] + 1.5, 6.0))
        for t in obs.get("visible_terrains", []):
            k = str(t.get("kind", ""))
            if "FIRE" in k or "POISON" in k or "LAVA" in k or "STEAM" in k:
                hazards.append((t["x"], t["y"], t.get("r", 5.0) + 1.0, 2.5))

        best, bs = (gx, gy), -1e18
        for ux, uy in DIRS:
            s = ux * gx + uy * gy
            for step in (1.5, 3.0, 4.5):
                px, py = mx + ux * step, my + uy * step
                hit = False
                for (ox, oy, hw, hh) in rects:
                    if abs(px - ox) < hw and abs(py - oy) < hh:
                        hit = True
                        break
                if hit:
                    s -= 1.6 if step < 2 else 0.9
                    break
            px, py = mx + ux * 6.0, my + uy * 6.0
            if on_ground and gs:
                st = self._cell_state(gs, px, py)
                if st == "DROPPED":
                    s -= 12.0
                elif st == "WARNING" and cur_state == "SAFE":
                    pr, pc = self._rc(px, py)
                    s -= 3.0 if self._countdown(gc, pr, pc) < 120 else 0.6
            if px < 3 or py < 3 or px > self.map_size - 3 or py > self.map_size - 3:
                s -= 4.0
            for (hx, hy, hr, wt) in hazards:
                d0 = _hyp(mx - hx, my - hy)
                d1 = _hyp(px - hx, py - hy)
                if d1 < hr:
                    s -= wt * (1.0 + (d0 - d1) / 6.0)
            if threats:
                for (tx, ty, tw) in threats:
                    d0 = _hyp(mx - tx, my - ty)
                    if d0 < avoid_r:
                        d1 = _hyp(px - tx, py - ty)
                        s += tw * (d1 - d0) / 6.0
            if s > bs:
                bs, best = s, (ux, uy)
        return best

    def _move(self, obs, me, tx: float, ty: float, threats=None, avoid_r: float = 0.0) -> tuple[float, float]:
        mx, my = me["x"], me["y"]
        gs = obs.get("grid_status") or []
        tr, tc = self._rc(tx, ty)
        mr, mc = self._rc(mx, my)
        if gs and (tr, tc) != (mr, mc) and me.get("z_layer", 0) == 0:
            wx, wy = self._path_waypoint(gs, mx, my, tr, tc)
        else:
            wx, wy = tx, ty
        if self.unstick_ticks > 0:
            self.unstick_ticks -= 1
            return self.unstick_dir
        return self._steer(obs, me, wx - mx, wy - my, threats, avoid_r)

    def _weapon(self, me) -> tuple[float, float, bool]:
        """Return (range, damage, is_ranged) for current basic attack."""
        rng, dmg = 0.0, 0.0
        for aid in me.get("armors", []):
            ad = ARMOR_DATA.get(aid, {})
            rng = max(rng, ad.get("attack_range", 2.5))
            dmg = max(dmg, ad.get("attack_damage", 6.0))
        pd = POWER_DATA.get(me.get("power", ""), {})
        if me.get("attack_mode") not in (None, "ARMOR") and pd.get("has_special_attack"):
            return pd.get("special_attack_range", 6.0), pd.get("special_attack_damage", 8.0), True
        if rng <= 0.0:
            return 2.6, 5.0, False
        return rng, dmg, rng >= 6.0

    # ------------------------------------------------------------------ decide
    def decide(self, obs: dict[str, Any]) -> BotAction:
        try:
            return self._decide(obs)
        except Exception:
            try:
                me = obs["self"]
                if me.get("form") == "HUMAN" and me.get("energy", 0) >= 60:
                    return BotAction(action=ActionType.TRANSFORM, reason="fallback_tf")
                return BotAction(move_x=250.0 - me["x"], move_y=250.0 - me["y"], reason="fallback")
            except Exception:
                return BotAction()

    def _act(self, me, mv, aim, action=ActionType.NONE, reason="", **kw) -> BotAction:
        if action != ActionType.NONE and me.get("apm_remaining", 6) <= 0:
            action = ActionType.NONE
        ax, ay = aim
        if abs(ax) < 1e-6 and abs(ay) < 1e-6:
            ax, ay = me.get("facing_x", 1.0) or 1.0, me.get("facing_y", 0.0)
        return BotAction(move_x=mv[0], move_y=mv[1], aim_x=ax, aim_y=ay, action=action, reason=reason, **kw)

    def _decide(self, obs: dict[str, Any]) -> BotAction:
        self.tick += 1
        me = obs["self"]
        mx, my = me["x"], me["y"]
        self.cell = float(obs.get("cell_size", self.cell) or 100.0)
        gs = obs.get("grid_status") or []
        gc = obs.get("grid_countdown") or []
        human = me.get("form") == "HUMAN"
        energy = me.get("energy", 0.0)
        cds = me.get("cooldowns", {})
        apm = me.get("apm_remaining", 6)
        on_ground = me.get("z_layer", 0) == 0

        # stuck detection
        if self.last_pos is not None:
            moved = _hyp(mx - self.last_pos[0], my - self.last_pos[1])
            if moved < 0.04 and not me.get("casting") and not me.get("switching"):
                self.stuck += 1
            else:
                self.stuck = 0
        self.last_pos = (mx, my)
        if self.stuck > 12 and self.unstick_ticks == 0:
            a = (self.tick * 2.39996) % (2 * math.pi)
            self.unstick_dir = (math.cos(a), math.sin(a))
            self.unstick_ticks = 14
            self.stuck = 0

        if me.get("casting") or me.get("switching"):
            return BotAction(reason="busy")

        enemies = []
        for e in obs.get("visible_fighters", []):
            if e.get("id") == me.get("id"):
                continue
            d = _hyp(e["x"] - mx, e["y"] - my)
            enemies.append((d, e))
        enemies.sort(key=lambda t: t[0])
        monsters = []
        boss = None
        for m in obs.get("visible_monsters", []):
            d = _hyp(m["x"] - mx, m["y"] - my)
            monsters.append((d, m))
            if m.get("is_boss"):
                boss = (d, m)
        monsters.sort(key=lambda t: t[0])

        mr, mc = self._rc(mx, my)
        cur_state = gs[mr][mc] if gs else "SAFE"
        home_r, home_c = self._home_cell(obs, mx, my)
        home = ((home_c + 0.5) * self.cell, (home_r + 0.5) * self.cell)
        if (home_r, home_c) == (2, 2):
            # avoid standing right on the boss spawn: hover off-centre
            home = (250.0 + (18.0 if mx >= 250 else -18.0), 250.0 + (18.0 if my >= 250 else -18.0))

        # ---------------- 1. warnings (strike / car fuse)
        for w in obs.get("visible_warnings", []):
            dx, dy = mx - w["x"], my - w["y"]
            dist = _hyp(dx, dy)
            if dist <= w["r"] + 1.5:
                ex, ey = (dx / dist, dy / dist) if dist > 0.05 else (1.0, 0.0)
                mv = self._steer(obs, me, ex * 10, ey * 10)
                act = ActionType.NONE
                if (not human and cds.get("dodge", 1) == 0 and w.get("eta_ticks", 99) <= 8
                        and (w["r"] - dist) > 1.0):
                    act = ActionType.DODGE
                return self._act(me, mv, mv, act, "dodge_warn")

        # ---------------- 2. projectiles
        for p in obs.get("visible_projectiles", []):
            if p.get("owner_id") == me.get("id"):
                continue
            if p.get("z_layer", 0) != me.get("z_layer", 0) and not p.get("is_3d"):
                continue
            rx, ry = mx - p["x"], my - p["y"]
            dist = _hyp(rx, ry)
            pv = _hyp(p["vx"], p["vy"])
            if dist > 10.0 or pv < 1e-3:
                continue
            dot = (rx * p["vx"] + ry * p["vy"]) / pv
            if dot <= 0:
                continue
            perp = abs(rx * p["vy"] - ry * p["vx"]) / pv
            if perp > p.get("radius", 0.6) + 1.6:
                continue
            sx, sy = -p["vy"] / pv, p["vx"] / pv
            if sx * rx + sy * ry < 0:
                sx, sy = -sx, -sy
            mv = self._steer(obs, me, sx * 10, sy * 10)
            act = ActionType.NONE
            if (human or dist <= 5.0) and not human and cds.get("dodge", 1) == 0:
                act = ActionType.DODGE
            if human and me.get("energy", 0) >= 60:
                act = ActionType.TRANSFORM
            return self._act(me, mv, (-rx, -ry), act, "dodge_proj")

        # ---------------- 3. zone escape
        zone_urgent = False
        if gs and on_ground and cur_state != "SAFE":
            zone_urgent = True
        if zone_urgent:
            tx, ty = home
            mv = self._move(obs, me, tx, ty)
            act = ActionType.NONE
            cd = self._countdown(gc, mr, mc)
            if human and energy >= 60:
                act = ActionType.TRANSFORM
            elif (not human and me.get("has_z_mobility") and cur_state == "DROPPED"):
                act = ActionType.Z_MOBILITY
            elif (not human and me.get("has_z_mobility") and cur_state == "WARNING" and 0 < cd < 25):
                act = ActionType.Z_MOBILITY
            # fight back only if something adjacent & we are transformed
            if act == ActionType.NONE and not human and enemies and enemies[0][0] < 3.0 and cds.get("attack", 1) == 0 and apm >= 2:
                e = enemies[0][1]
                return self._act(me, mv, (e["x"] - mx, e["y"] - my), ActionType.ATTACK, "zone_swing")
            return self._act(me, mv, mv, act, "zone_escape")

        # ---------------- 4. human form
        if human:
            if energy >= 60.0 and apm > 0:
                return self._act(me, (0, 0), (1, 0), ActionType.TRANSFORM, "transform")
            threats = [(e["x"], e["y"], 2.0) for d, e in enemies if d < 40]
            threats += [(m["x"], m["y"], 3.0 if m.get("is_boss") else 1.5) for d, m in monsters if d < 25]
            if threats:
                tx, ty = home
                mv = self._move(obs, me, tx, ty, threats, 45.0)
                return self._act(me, mv, mv, ActionType.NONE, "human_flee")
            # regen quietly: stay put near home
            if _hyp(home[0] - mx, home[1] - my) > 20:
                mv = self._move(obs, me, home[0], home[1])
                return self._act(me, mv, mv, ActionType.NONE, "human_home")
            return self._act(me, (0, 0), (1, 0), ActionType.NONE, "human_regen")

        # ---------------- 5. transformed
        if me.get("special_form_unlocked") and not me.get("special_form_active") and energy >= 40 and apm > 0:
            if enemies and enemies[0][0] < 30 or energy >= 70:
                return self._act(me, (0, 0), (1, 0), ActionType.SPECIAL_FORM, "special_form")

        wrng, wdmg, wranged = self._weapon(me)

        # attack-mode: use power special attack when no armor equipped
        pd = POWER_DATA.get(me.get("power", ""), {})
        if (pd.get("has_special_attack") and not me.get("armors") and me.get("attack_mode") == "ARMOR"
                and not self.mode_switched and apm >= 2 and not (enemies and enemies[0][0] < 12)):
            self.mode_switched = True
            return self._act(me, (0, 0), (1, 0), ActionType.SWITCH_ATTACK_MODE, "mode_power")
        if (me.get("armors") and me.get("attack_mode") not in (None, "ARMOR") and self.mode_switched
                and apm >= 2 and not (enemies and enemies[0][0] < 12)):
            self.mode_switched = False
            return self._act(me, (0, 0), (1, 0), ActionType.SWITCH_ATTACK_MODE, "mode_armor")

        near_enemy_d = enemies[0][0] if enemies else 999.0

        # ---- choose combat target
        target = None
        tscore = -1e9
        for d, e in enemies:
            if d > 34:
                continue
            s = -d
            if e.get("form") == "HUMAN":
                s += 40
            if e.get("casting") or e.get("switching"):
                s += 15
            if e.get("low_energy_fx"):
                s += 12
            if any(st in ("FREEZE", "SLEEP", "STUN", "PARALYZE") for st in e.get("statuses", [])):
                s += 10
            if e.get("special_form"):
                s -= 25
            if e.get("z_layer", 0) != me.get("z_layer", 0) and not wranged:
                s -= 15
            if s > tscore:
                tscore, target = s, (d, e)

        transformed_near = [(d, e) for d, e in enemies if d < 22 and e.get("form") != "HUMAN"]
        engage = False
        if target is not None:
            d, e = target
            easy = e.get("form") == "HUMAN" or e.get("casting") or e.get("switching") or e.get("low_energy_fx")
            n_threat = len(transformed_near)
            if easy and (n_threat <= 1 or d < 8):
                engage = True
            elif n_threat <= 1 and (energy >= 30 or d < 9):
                engage = True
            elif d < 6.5:
                engage = True  # cornered: fight back
            if e.get("special_form") and not me.get("special_form_active") and d > 5 and not easy:
                engage = False
            if boss and boss[0] < 20 and d > 6:
                engage = False

        if target is not None and engage:
            return self._fight(obs, me, target[1], target[0], wrng, wranged, enemies, home)

        # ---- retreat from threats we are not engaging
        if transformed_near:
            threats = [(e["x"], e["y"], 2.0) for d, e in transformed_near]
            if boss:
                threats.append((boss[1]["x"], boss[1]["y"], 3.0))
            mv = self._move(obs, me, home[0], home[1], threats, 30.0)
            act = ActionType.NONE
            return self._act(me, mv, mv, act, "retreat")

        if boss and boss[0] < 24:
            threats = [(boss[1]["x"], boss[1]["y"], 3.0)]
            mv = self._move(obs, me, home[0], home[1], threats, 26.0)
            return self._act(me, mv, mv, ActionType.NONE, "avoid_boss")

        # ---- energy management: voluntary detransform when safe
        mobs_close = any(d < 18 for d, m in monsters)
        cd_here = self._countdown(gc, mr, mc)
        if (energy <= 20.0 and near_enemy_d > 45 and not mobs_close and cur_state == "SAFE"
                and apm > 0 and _hyp(home[0] - mx, home[1] - my) < 60):
            return self._act(me, (0, 0), (1, 0), ActionType.DETRANSFORM, "safe_regen")

        # ---- equip
        quiet = near_enemy_d > 18 and not mobs_close
        if quiet and apm >= 2:
            eq = self._equip(me)
            if eq is not None:
                return eq

        # ---- pickup drops
        drops = obs.get("visible_drops", [])
        if drops:
            best_d, bdd = None, 1e9
            for dr in drops:
                dd = _hyp(dr["x"] - mx, dr["y"] - my)
                if self._cell_state(gs, dr["x"], dr["y"]) != "SAFE":
                    continue
                if dd < bdd and dd < 40:
                    bdd, best_d = dd, dr
            if best_d is not None and near_enemy_d > 12:
                if bdd <= 2.2 and apm >= 1:
                    return self._act(me, (0, 0), (1, 0), ActionType.INTERACT, "pickup", interact_kind="PICKUP")
                mv = self._move(obs, me, best_d["x"], best_d["y"])
                return self._act(me, mv, mv, ActionType.NONE, "to_drop")

        # ---- landed airdrops nearby when quiet
        for a in obs.get("airdrops", []):
            if a.get("landed") and self._cell_state(gs, a["x"], a["y"]) == "SAFE":
                dd = _hyp(a["x"] - mx, a["y"] - my)
                if dd < 70 and near_enemy_d > 30 and energy > 35:
                    mv = self._move(obs, me, a["x"], a["y"])
                    return self._act(me, mv, mv, ActionType.NONE, "to_airdrop")

        # ---- shopping
        shop = self._shop(obs, me, near_enemy_d, mobs_close)
        if shop is not None:
            return shop

        # ---- farm monsters (non-boss)
        if energy > 30:
            best_m, bmd = None, 1e9
            for d, m in monsters:
                if m.get("is_boss"):
                    continue
                if m.get("is_elite") and (not me.get("armors") or energy < 55):
                    continue
                if self._cell_state(gs, m["x"], m["y"]) != "SAFE":
                    continue
                if d < bmd and d < 34:
                    bmd, best_m = d, m
            if best_m is not None:
                return self._fight_mob(obs, me, best_m, bmd, wrng, wranged)

        # ---- go home / wander in home cell
        hd = _hyp(home[0] - mx, home[1] - my)
        if hd > 30:
            mv = self._move(obs, me, home[0], home[1])
            return self._act(me, mv, mv, ActionType.NONE, "to_home")
        if self.wander is None or self.tick > self.wander_t or _hyp(self.wander[0] - mx, self.wander[1] - my) < 3:
            a = (self.tick * 1.618) % (2 * math.pi)
            rad = 22.0
            self.wander = (home[0] + math.cos(a) * rad, home[1] + math.sin(a) * rad)
            self.wander_t = self.tick + 80
        mv = self._move(obs, me, self.wander[0], self.wander[1])
        return self._act(me, mv, mv, ActionType.NONE, "patrol")

    # ------------------------------------------------------------------ sub-behaviours
    def _equip(self, me):
        slots_a = me.get("armor_slots", 1)
        armors = me.get("armors", [])
        bag_a = me.get("bag_armors", [])
        if bag_a:
            if len(armors) < slots_a:
                best = max(bag_a, key=lambda a: ARMOR_DATA.get(a, {}).get("tier", 1))
                return self._act(me, (0, 0), (1, 0), ActionType.SWAP_ARMOR, "equip_armor",
                                 slot_index=len(armors), item_id=best)
            worst_i = min(range(len(armors)), key=lambda i: ARMOR_DATA.get(armors[i], {}).get("tier", 1))
            best = max(bag_a, key=lambda a: ARMOR_DATA.get(a, {}).get("tier", 1))
            if ARMOR_DATA.get(best, {}).get("tier", 1) > ARMOR_DATA.get(armors[worst_i], {}).get("tier", 1):
                return self._act(me, (0, 0), (1, 0), ActionType.SWAP_ARMOR, "upgrade_armor",
                                 slot_index=worst_i, item_id=best)
        slots_f = me.get("finisher_slots", 1)
        fins = me.get("finishers", [])
        bag_f = me.get("bag_finishers", [])
        if bag_f:
            fval = lambda f: FINISHER_DATA.get(f, {}).get("damage", 10.0) + (20 if FINISHER_DATA.get(f, {}).get("is_high_tier") else 0)
            best = max(bag_f, key=fval)
            if len(fins) < slots_f:
                return self._act(me, (0, 0), (1, 0), ActionType.SWAP_FINISHER, "equip_fin",
                                 slot_index=len(fins), item_id=best)
            worst_i = min(range(len(fins)), key=lambda i: fval(fins[i]))
            if fval(best) > fval(fins[worst_i]) + 3:
                return self._act(me, (0, 0), (1, 0), ActionType.SWAP_FINISHER, "upgrade_fin",
                                 slot_index=worst_i, item_id=best)
        return None

    def _shop(self, obs, me, near_enemy_d, mobs_close):
        if near_enemy_d < 40 or mobs_close or me.get("energy", 0) < 25:
            return None
        costs = me.get("shop_costs") or {}
        coins = me.get("coins", 0)
        c_draw = costs.get("draw", 25)
        c_up = costs.get("upgrade_power", 50)
        c_drv = costs.get("upgrade_driver", 55)
        armors = me.get("armors", [])
        want = None
        bag_total = len(me.get("bag_armors", [])) + len(me.get("bag_finishers", []))
        if bag_total >= 3 and costs.get("sell"):
            want = "SELL_EXTRA"
        elif not armors and not me.get("bag_armors") and coins >= c_draw:
            want = "DRAW_ITEM"
        elif me.get("power_level", 1) < 3 and coins >= c_up and armors:
            want = "UPGRADE_POWER"
        elif (me.get("armor_slots", 1) < 2 or me.get("finisher_slots", 1) < 2) and coins >= c_drv and me.get("power_level", 1) >= 3:
            want = "UPGRADE_DRIVER"
        elif coins >= c_draw and (len(armors) < me.get("armor_slots", 1) or len(me.get("finishers", [])) < me.get("finisher_slots", 1)) and bag_total == 0:
            want = "DRAW_ITEM"
        if not want:
            return None
        gs = obs.get("grid_status") or []
        gc = obs.get("grid_countdown") or []
        mx, my = me["x"], me["y"]
        best, bd = None, 1e9
        for v in obs.get("known_vending_machines", []):
            if self._cell_state(gs, v["x"], v["y"]) != "SAFE":
                continue
            d = _hyp(v["x"] - mx, v["y"] - my)
            if d < bd:
                bd, best = d, v
        if best is None or bd > 160:
            return None
        if bd <= 4.0:
            if me.get("apm_remaining", 6) >= 1:
                return self._act(me, (0, 0), (best["x"] - mx, best["y"] - my), ActionType.INTERACT,
                                 "vm_" + want, interact_kind=want)
            return self._act(me, (0, 0), (1, 0), ActionType.NONE, "vm_wait")
        mv = self._move(obs, me, best["x"], best["y"])
        if bd < 8:
            mv = (best["x"] - mx, best["y"] - my)
        return self._act(me, mv, mv, ActionType.NONE, "to_vm")

    def _fight_mob(self, obs, me, m, d, wrng, wranged):
        mx, my = me["x"], me["y"]
        dx, dy = m["x"] - mx, m["y"] - my
        cds = me.get("cooldowns", {})
        ideal = max(1.6, wrng * (0.75 if wranged else 0.6))
        if d > ideal:
            mv = self._move(obs, me, m["x"], m["y"])
        elif wranged and d < ideal * 0.6:
            mv = self._steer(obs, me, -dx, -dy)
        else:
            mv = (0.0, 0.0)
        act = ActionType.NONE
        if d <= wrng + 0.6 and cds.get("attack", 1) == 0 and me.get("apm_remaining", 6) >= 2:
            act = ActionType.ATTACK
        return self._act(me, mv, (dx, dy), act, "farm_mob")

    def _fight(self, obs, me, e, d, wrng, wranged, enemies, home):
        mx, my = me["x"], me["y"]
        cds = me.get("cooldowns", {})
        apm = me.get("apm_remaining", 6)
        lead = min(6.0, d * 0.2)
        ax = e["x"] + e.get("vx", 0.0) * lead - mx
        ay = e["y"] + e.get("vy", 0.0) * lead - my
        easy = e.get("form") == "HUMAN"

        # finisher
        fins = me.get("finishers", [])
        if fins and cds.get("finisher", 1) == 0 and apm >= 1 and not easy:
            for si, fid in enumerate(fins):
                fd = FINISHER_DATA.get(fid, {})
                reach = fd.get("range_radius", 4.0) + fd.get("dash_distance", 0.0) + 0.5
                if fd.get("is_3d"):
                    reach = max(reach, 8.0)
                if d <= reach and me.get("finisher_slots_energy", 0) >= fd.get("slot_cost", 1.0):
                    return self._act(me, (ax, ay), (ax, ay), ActionType.FINISHER, "finisher", slot_index=si)

        # power active at close range
        if d <= 8.0 and cds.get("power_active", 1) == 0 and apm >= 3 and not easy:
            return self._act(me, (ax, ay), (ax, ay), ActionType.POWER_ACTIVE, "power_active")

        # movement: keep ideal range
        ideal = max(1.4, wrng * (0.7 if wranged else 0.55))
        if d > ideal:
            mv = self._move(obs, me, e["x"] + e.get("vx", 0.0) * lead, e["y"] + e.get("vy", 0.0) * lead)
            if d < 10:
                mv = (ax, ay)
        elif wranged and d < ideal * 0.6:
            mv = self._steer(obs, me, -ax, -ay)
        else:
            # strafe slightly
            mv = (-ay * 0.3, ax * 0.3) if (self.tick // 20) % 2 == 0 else (ay * 0.3, -ax * 0.3)

        act = ActionType.NONE
        if d <= wrng + 0.5 and cds.get("attack", 1) == 0 and apm >= 1:
            act = ActionType.ATTACK
        elif e.get("form") != "HUMAN" and d < 5.0 and cds.get("dodge", 1) == 0 and apm >= 3 and e.get("casting"):
            act = ActionType.DODGE
        return self._act(me, mv, (ax, ay), act, "fight")


if __name__ == "__main__":
    run_bot(MySubmissionBot)
