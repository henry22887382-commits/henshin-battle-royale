"""《變身大亂鬥》參賽 Bot：Sonnet。

策略：保命優先（能量管理 + 野怪/圈地迴避）→ 經濟發育（遠程武器、升級）
→ 專收肉身／低能量／讀條中的對手 → 有優勢才正面交戰並維持射程風箏。
"""
from __future__ import annotations

import math
from typing import Any

from arena_sdk import ActionType, ARMOR_DATA, BaseArenaBot, BotAction, FINISHER_DATA, POWER_DATA, run_bot

CFG = {
    "detransform_at": 66.0,   # 安全時低於此能量主動退肉身回能
    "retransform_full": 92.0,  # 安全時回到此能量才變身
    "fight_energy": 45.0,      # 主動開戰最低能量
    "mob_avoid": 15.0,
    "farm_energy": 62.0,
    "engage_dist": 30.0,
}

# 武器評分（遠程、高傷優先）
ARMOR_SCORE = {
    "triple_cannon": 100, "pew_bow": 74, "reaper_scythe": 82, "creation_gauntlet": 76,
    "reflect_cloak": 70, "wind_armor": 72, "electric_armor": 70, "flamethrower": 68,
    "fire_armor": 66, "ice_armor": 64, "water_armor": 58, "finisher_sword": 45,
    "breaker_hammer": 42, "agile_whip": 46, "stretch_spear": 44, "bounce_staff": 40,
    "clumsy_musket": 38, "stun_baton": 36, "reinforce_armor": 35, "immortal_rock_shield": 30,
    "holy_armor": 28, "angel_wings": 30, "mole_claws": 26, "poison_dagger": 24,
    "impact_shield": 22, "blink_boots": 20, "hypnosis_flute": 15, "clairvoyance": 8,
}

FINISHER_SCORE = {
    "god_time_count": 100, "divine_judgment": 95, "true_final_fantasy_drop": 92,
    "iaido_finisher": 85, "sacred_dance": 80, "thunder_circle": 66, "strangle_slam": 60,
    "fantasy_drop": 65, "blazing_strike": 62, "permafrost_spin": 63, "assassin_art": 55,
    "final_impact": 50, "ki_fist": 52, "tidal_surf": 50, "venom_throw": 35,
    "requiem_lullaby": 45,
}

POWER_SCORE = {
    "perfect_lion": 100, "absolute_iron": 90, "bloody_wolf": 88, "chaos_qilin": 80,
    "time_power": 74, "fire_bird": 82, "metal_lion": 70, "engine_core": 68,
    "silent_eagle": 66, "telekinesis": 64, "earth_dragon": 60, "forest_cat": 58,
    "blink": 57, "wood_turtle": 56, "water_dragon": 55, "iron_shell": 54,
    "invisible": 52, "motor": 51, "killer_rabbit": 50, "deadly_snake": 48,
    "mind_read": 45, "circuit": 46, "giant_strength": 44, "stretch": 40,
}

DIRS = [(math.cos(i * math.pi / 12.0), math.sin(i * math.pi / 12.0)) for i in range(24)]


def norm(x: float, y: float) -> tuple[float, float]:
    d = math.hypot(x, y)
    if d < 1e-6:
        return (0.0, 0.0)
    return (x / d, y / d)


class SonnetBot(BaseArenaBot):
    name = "Sonnet"

    def on_init(self, fighter_id: str, static_map: dict[str, Any]) -> None:
        super().on_init(fighter_id, static_map)
        self._reset(static_map)

    def _reset(self, static_map: dict[str, Any]) -> None:
        self.vms = static_map.get("vending_machines", []) or []
        self.t = 0
        self.sent: list[int] = []
        self.locks: dict[str, int] = {}
        self.busy_until = -1
        self.busy_kind = ""
        self.enemies: dict[str, dict[str, Any]] = {}
        self.obstacles: dict[str, tuple[float, float, float, float]] = {}
        self.drop_tries: dict[str, int] = {}
        self.dead_airdrops: set[str] = set()
        self.last_dir = (0.0, 0.0)
        self.pos_hist: list[tuple[int, float, float]] = []
        self.unstick_until = -1
        self.unstick_dir = (1.0, 0.0)
        self.last_energy = 100.0
        self.last_form = "TRANSFORMED"
        self.hurt_tick = -999
        self.shop_ban_until = -1

    # ------------------------------------------------------------------ draft
    def draft_decide(self, draft_state: dict[str, Any]) -> dict[str, Any]:
        try:
            cards = draft_state.get("cards", []) or []
            if not cards:
                return {"decision": "SELECT", "power_id": ""}
            best = max(cards, key=lambda c: POWER_SCORE.get(c.get("id", ""), 40))
            sc = POWER_SCORE.get(best.get("id", ""), 40)
            coins = draft_state.get("coins", 0)
            cost = draft_state.get("reroll_cost", 10)
            cur = POWER_SCORE.get(draft_state.get("equipped_power", ""), 0)
            # 保留 20 金幣開局抽裝；只有牌面很差且錢夠時才重抽
            if sc < 52 and cur < 52 and coins - cost >= 20:
                return {"decision": "REROLL", "power_id": ""}
            return {"decision": "SELECT", "power_id": best["id"]}
        except Exception:
            cards = draft_state.get("cards") or [{}]
            return {"decision": "SELECT", "power_id": cards[0].get("id", "")}

    # ------------------------------------------------------------------ grid
    def cell_of(self, x: float, y: float) -> tuple[int, int]:
        return (max(0, min(4, int(y // self.cell))), max(0, min(4, int(x // self.cell))))

    def status_at(self, x: float, y: float) -> str:
        if not self.gs:
            return "SAFE"
        r, c = self.cell_of(x, y)
        return self.gs[r][c]

    def countdown_at(self, x: float, y: float) -> float:
        if not self.gc:
            return 9999
        r, c = self.cell_of(x, y)
        return self.gc[r][c]

    def drop_dist(self, px: float, py: float) -> float:
        """點到最近已崩落宮格的距離（在格內回傳 0）。"""
        if not self.gs:
            return 999.0
        best = 999.0
        r0, c0 = self.cell_of(px, py)
        for r in range(max(0, r0 - 1), min(5, r0 + 2)):
            for c in range(max(0, c0 - 1), min(5, c0 + 2)):
                if self.gs[r][c] != "DROPPED":
                    continue
                x0, y0 = c * self.cell, r * self.cell
                d = math.hypot(max(x0 - px, 0.0, px - x0 - self.cell), max(y0 - py, 0.0, py - y0 - self.cell))
                if d < best:
                    best = d
        return best

    def route(self, tx: float, ty: float) -> tuple[float, float]:
        """回傳不穿越崩落格的下一個航點。"""
        mx, my = self.mx, self.my
        if not self.gs:
            return (tx, ty)
        dist = math.hypot(tx - mx, ty - my)
        n = int(dist / 5.0) + 1
        if all(self.drop_dist(mx + (tx - mx) * i / n, my + (ty - my) * i / n) > 3.5 for i in range(1, n + 1)):
            return (tx, ty)
        start, goal = self.cell_of(mx, my), self.cell_of(tx, ty)
        prev: dict[tuple[int, int], Any] = {start: None}
        q = [start]
        for cur in q:
            r, c = cur
            for nr, nc in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
                if 0 <= nr < 5 and 0 <= nc < 5 and (nr, nc) not in prev and self.gs[nr][nc] != "DROPPED":
                    prev[(nr, nc)] = cur
                    q.append((nr, nc))
        if goal not in prev:
            return (tx, ty)
        path = [goal]
        while prev.get(path[-1]) is not None:
            path.append(prev[path[-1]])
        path.reverse()
        cs = self.cell
        if len(path) == 1:
            r, c = start
            return (min(max(tx, c * cs + 5), c * cs + cs - 5), min(max(ty, r * cs + 5), r * cs + cs - 5))
        (sr, sc), (r, c) = path[0], path[1]
        if r == sr:
            # 左右鄰格：先對齊共享邊中段，再跨過去
            edge = max(c, sc) * cs
            wy = min(max(my, r * cs + 18), r * cs + cs - 18)
            if abs(my - wy) > 4:
                inx = edge - 14 if c > sc else edge + 14
                return (min(mx, inx) if c > sc else max(mx, inx), wy)
            return (edge + (12 if c > sc else -12), wy)
        edge = max(r, sr) * cs
        wx = min(max(mx, c * cs + 18), c * cs + cs - 18)
        if abs(mx - wx) > 4:
            iny = edge - 14 if r > sr else edge + 14
            return (wx, min(my, iny) if r > sr else max(my, iny))
        return (wx, edge + (12 if r > sr else -12))

    def safe_target(self, mx: float, my: float) -> tuple[float, float]:
        """BFS 找最佳 SAFE 宮格，回傳下一步航點。"""
        start = self.cell_of(mx, my)
        dist = {start: 0}
        q = [start]
        for cur in q:
            r, c = cur
            for nr, nc in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
                if 0 <= nr < 5 and 0 <= nc < 5 and (nr, nc) not in dist and self.gs[nr][nc] != "DROPPED":
                    dist[(nr, nc)] = dist[cur] + 1
                    q.append((nr, nc))
        best, bs = None, 1e18
        for cur in q:
            r, c = cur
            if self.gs[r][c] != "SAFE":
                continue
            cx, cy = (c + 0.5) * self.cell, (r + 0.5) * self.cell
            s = math.hypot(cx - mx, cy - my) + 0.45 * math.hypot(cx - 250, cy - 250) + dist[cur] * 15
            if r == 2 and c == 2:
                s += 35
            if s < bs:
                best, bs = cur, s
        if best is None:
            # 沒有 SAFE 格：選倒數最久的格
            best = max(q, key=lambda k: (self.gc[k[0]][k[1]] if self.gc else 0) - dist[k] * 20)
        r, c = best
        x0, y0 = c * self.cell, r * self.cell
        m = 22.0
        return self.route(min(max(mx, x0 + m), x0 + self.cell - m), min(max(my, y0 + m), y0 + self.cell - m))

    def approach_point(self, x: float, y: float, off: float) -> tuple[float, float] | None:
        """目標可能壓在宮格線上：挑一個位於安全側的接近點。"""
        best, bs = None, 1e18
        for ox, oy in ((0, 0), (off, 0), (-off, 0), (0, off), (0, -off), (off * .7, off * .7),
                       (-off * .7, -off * .7), (off * .7, -off * .7), (-off * .7, off * .7)):
            px, py = x + ox, y + oy
            if not (2 < px < 498 and 2 < py < 498) or self.status_at(px, py) != "SAFE":
                continue
            if self.drop_dist(px, py) < 1.8:
                continue
            sc = math.hypot(px - self.mx, py - self.my) + math.hypot(ox, oy) * 0.5
            if sc < bs:
                best, bs = (px, py), sc
        return best

    # ------------------------------------------------------------------ movement
    def steer(self, gx: float, gy: float, threats: list[tuple[float, float, float, float]],
              goal_w: float = 3.0) -> tuple[float, float]:
        """gx,gy 為目標方向（可為 0）；threats = [(x, y, 半徑, 權重)]。"""
        mx, my = self.mx, self.my
        g = norm(gx, gy)
        if self.t < self.unstick_until:
            g = self.unstick_dir
        cur_st = self.status_at(mx, my)
        near_obs = [o for o in self.obstacles.values() if abs(o[0] - mx) < 16 and abs(o[1] - my) < 16]
        best, bs = g, -1e18
        cands = DIRS + ([g] if g != (0.0, 0.0) else [])
        for dx, dy in cands:
            s = goal_w * (dx * g[0] + dy * g[1]) + 0.35 * (dx * self.last_dir[0] + dy * self.last_dir[1])
            for step, ow in ((2.2, 5.0), (4.5, 2.5), (8.0, 0.8)):
                px, py = mx + dx * step, my + dy * step
                if px < 3 or px > 497 or py < 3 or py > 497:
                    s -= ow * 1.5
                for ox, oy, hw, hh in near_obs:
                    if abs(px - ox) < hw + 0.9 and abs(py - oy) < hh + 0.9:
                        s -= ow
                        break
            for step, dw in ((3.0, 200.0), (6.0, 60.0), (10.0, 12.0)):
                px, py = mx + dx * step, my + dy * step
                if self.z == 0:
                    dd = self.drop_dist(px, py)
                    if dd <= 0.0:
                        s -= dw
                    elif dd < 3.0:
                        s -= (3.0 - dd) * dw * 0.03
                if cur_st == "SAFE" and self.status_at(px, py) == "WARNING":
                    s -= 1.5
            px, py = mx + dx * 5.0, my + dy * 5.0
            for tx, ty, rad, w in threats:
                nd = math.hypot(px - tx, py - ty)
                if nd < rad:
                    k = (rad - nd) / rad
                    s -= w * (k + k * k * 2)
            for kind, tx, ty, rad in self.hazards:
                if math.hypot(px - tx, py - ty) < rad + 1.0:
                    s -= 2.5 if kind != "WATER" else 0.4
            if s > bs:
                bs, best = s, (dx, dy)
        self.last_dir = best
        return best

    # ------------------------------------------------------------------ action helpers
    def can_act(self, reserve: int = 0) -> bool:
        recent = sum(1 for k in self.sent if self.t - k < 21)
        return recent < 5 - reserve

    def ready(self, name: str, cd_key: str = "") -> bool:
        if self.t < self.locks.get(name, 0):
            return False
        if cd_key and self.me["cooldowns"].get(cd_key, 0) > 3:
            return False
        return True

    def out(self, mv: tuple[float, float], aim: tuple[float, float] | None = None, action: str = ActionType.NONE,
            lock: int = 5, slot: int = 0, item: str = "", kind: str = "", reason: str = "") -> BotAction:
        if aim is None or (abs(aim[0]) < 1e-6 and abs(aim[1]) < 1e-6):
            aim = mv if (mv[0] or mv[1]) else (1.0, 0.0)
        if action != ActionType.NONE:
            self.sent.append(self.t)
            self.sent = self.sent[-12:]
            self.locks[action] = self.t + lock
        return BotAction(move_x=mv[0], move_y=mv[1], aim_x=aim[0], aim_y=aim[1], action=action,
                         slot_index=slot, item_id=item, interact_kind=kind, reason=reason)

    def weapon(self) -> dict[str, Any]:
        """目前普攻資料：射程、冷卻、彈速、是否遠程。"""
        me = self.me
        power = POWER_DATA.get(me.get("power", ""), {})
        if me.get("attack_mode") == "POWER" and power.get("has_special_attack"):
            r = power.get("special_attack_range", 8.0)
            return {"range": r, "cd": 11, "speed": 1.5}
        for aid in me.get("armors", []):
            a = ARMOR_DATA.get(aid, {})
            if a.get("changes_basic_attack"):
                return {"range": a["attack_range"], "cd": a["attack_cooldown"], "speed": a.get("proj_speed", 1.6)}
        return {"range": 2.6 + power.get("melee_range_bonus", 0.0), "cd": 10, "speed": 1.6}

    def desired_mode(self) -> str:
        me = self.me
        power = POWER_DATA.get(me.get("power", ""), {})
        if not power.get("has_special_attack"):
            return "ARMOR"
        pr = power.get("special_attack_range", 0.0)
        ar = 2.6
        for aid in me.get("armors", []):
            a = ARMOR_DATA.get(aid, {})
            if a.get("changes_basic_attack"):
                ar = a["attack_range"]
                break
        return "POWER" if pr > ar + 0.4 else "ARMOR"

    def aim_at(self, e: dict[str, Any], speed: float) -> tuple[float, float]:
        d = math.hypot(e["x"] - self.mx, e["y"] - self.my)
        lead = 3.0 + min(10.0, d / max(0.5, speed)) * 0.8
        return (e["x"] + e.get("vx", 0.0) * lead - self.mx, e["y"] + e.get("vy", 0.0) * lead - self.my)

    # ------------------------------------------------------------------ main
    def decide(self, obs: dict[str, Any]) -> BotAction:
        try:
            return self._decide(obs)
        except Exception:
            try:
                s = obs["self"]
                return BotAction(move_x=250.0 - s["x"], move_y=250.0 - s["y"], reason="fallback")
            except Exception:
                return BotAction()

    def _decide(self, obs: dict[str, Any]) -> BotAction:
        me = obs["self"]
        tick = obs.get("tick", self.t + 1)
        if tick < self.t - 20:
            self._reset(self.static_map)
        self.t = tick
        self.me = me
        # 3 tick 觀測延遲補償
        self.mx = me["x"] + me.get("vx", 0.0) * 2.0
        self.my = me["y"] + me.get("vy", 0.0) * 2.0
        mx, my = self.mx, self.my
        self.z = me.get("z_layer", 0)
        self.cell = obs.get("cell_size", 100.0)
        self.gs = obs.get("grid_status") or []
        self.gc = obs.get("grid_countdown") or []
        human = me["form"] == "HUMAN"
        energy = me["energy"]
        if energy < self.last_energy - 2.0 and me["form"] == self.last_form:
            self.hurt_tick = tick
        self.last_energy = energy
        self.last_form = me["form"]

        for o in obs.get("visible_obstacles", []):
            self.obstacles[o["id"]] = (o["x"], o["y"], o.get("w", 3.0) / 2.0, o.get("d", o.get("h", 3.0)) / 2.0)
        self.hazards = [(h.get("kind", ""), h["x"], h["y"], h.get("r", 3.0))
                        for h in obs.get("visible_terrains", [])
                        if h.get("kind") in ("FIRE", "POISON", "FIRE_SEA", "TOXIC")]

        foes = [f for f in obs.get("visible_fighters", []) if f.get("form") != "ELIMINATED" and f.get("id") != me["id"]]
        for f in foes:
            self.enemies[f["id"]] = {**f, "seen": tick}
        for f in foes:
            f["d"] = math.hypot(f["x"] - mx, f["y"] - my)
        foes.sort(key=lambda f: f["d"])
        mobs = obs.get("visible_monsters", []) or []
        for m in mobs:
            m["d"] = math.hypot(m["x"] - mx, m["y"] - my)
        mobs = sorted(mobs, key=lambda m: m["d"])
        self.foes, self.mobs = foes, mobs

        # 卡牆偵測
        self.pos_hist.append((tick, me["x"], me["y"]))
        if len(self.pos_hist) > 24:
            self.pos_hist.pop(0)
        if len(self.pos_hist) >= 24 and tick >= self.unstick_until and tick > self.busy_until + 24:
            ox, oy = self.pos_hist[0][1], self.pos_hist[0][2]
            if math.hypot(me["x"] - ox, me["y"] - oy) < 1.2 and (self.last_dir[0] or self.last_dir[1]):
                sign = 1.0 if (tick // 40) % 2 == 0 else -1.0
                self.unstick_dir = (-self.last_dir[1] * sign, self.last_dir[0] * sign)
                self.unstick_until = tick + 14
                self.pos_hist.clear()

        # 讀條中：保持站定
        if me.get("casting") or me.get("switching"):
            self.last_dir = (0.0, 0.0)
            self.pos_hist.clear()
            return BotAction(reason="channel")
        if tick < self.busy_until:
            self.last_dir = (0.0, 0.0)
            self.pos_hist.clear()
            return BotAction(reason="wait_channel")

        threats = self.threat_field(human)

        # ---- 預警圈 ----
        for w in obs.get("visible_warnings", []):
            dx, dy = mx - w["x"], my - w["y"]
            d = math.hypot(dx, dy)
            if d <= w["r"] + 2.0:
                e = norm(dx, dy) if d > 0.05 else (1.0, 0.0)
                mv = self.steer(e[0], e[1], threats, 8.0)
                if not human and w.get("eta_ticks", 99) <= 10 and self.can_act() and self.ready(ActionType.DODGE, "dodge"):
                    return self.out(mv, mv, ActionType.DODGE, 20, reason="dodge_warn")
                return self.out(mv, reason="leave_warn")

        if human:
            return self.human_logic(obs, threats)

        # ---- 彈道閃避 ----
        for p in obs.get("visible_projectiles", []):
            if p.get("owner_id") == me["id"] or abs(p.get("z_layer", 0) - self.z) > 0 and not p.get("is_3d"):
                continue
            rx, ry = mx - p["x"], my - p["y"]
            vx, vy = p.get("vx", 0.0), p.get("vy", 0.0)
            v2 = vx * vx + vy * vy
            if v2 < 1e-4:
                continue
            tt = (rx * vx + ry * vy) / v2
            if 0 < tt < 16:
                cx, cy = rx - vx * tt, ry - vy * tt
                if math.hypot(cx, cy) < p.get("radius", 0.6) + 2.0:
                    side = norm(-vy, vx)
                    if side[0] * cx + side[1] * cy < 0:
                        side = (-side[0], -side[1])
                    mv = self.steer(side[0], side[1], threats, 6.0)
                    if tt < 9 and self.can_act() and self.ready(ActionType.DODGE, "dodge"):
                        return self.out(mv, (-rx, -ry), ActionType.DODGE, 20, reason="dodge_proj")
                    # 側移同時反擊
                    if foes and foes[0]["d"] <= self.weapon()["range"] + 1:
                        break
                    return self.out(mv, (-rx, -ry), reason="strafe_proj")

        # ---- 圈外撤離 ----
        st = self.status_at(mx, my)
        escaping = False
        if st != "SAFE":
            cdn = self.countdown_at(mx, my)
            tx, ty = self.safe_target(mx, my)
            escaping = True
            if st == "DROPPED" or cdn < 230 or not (foes and foes[0]["d"] < 14):
                mv = self.steer(tx - mx, ty - my, threats, 7.0)
                if me.get("has_z_mobility") and self.z == 0 and cdn < 40 and self.can_act() and self.ready(ActionType.Z_MOBILITY):
                    return self.out(mv, None, ActionType.Z_MOBILITY, 30, reason="air_escape")
                if foes:
                    act = self.attack_if_possible(foes[0], mv, "escape_shoot")
                    if act:
                        return act
                if mobs and mobs[0]["d"] <= self.weapon()["range"] and self.can_act(2) and self.ready(ActionType.ATTACK, "attack"):
                    aim = (mobs[0]["x"] - mx, mobs[0]["y"] - my)
                    return self.out(mv, aim, ActionType.ATTACK, self.weapon()["cd"], reason="escape_hit_mob")
                return self.out(mv, reason="zone_escape")

        near = foes[0] if foes else None

        # ---- 特殊形態 ----
        if (me.get("special_form_unlocked") or me.get("has_final_enhancer")) and not me.get("special_form_active"):
            if near and near["d"] < 24 and energy >= 40 and near["form"] != "HUMAN" and self.can_act() and self.ready(ActionType.SPECIAL_FORM):
                return self.out((near["x"] - mx, near["y"] - my), None, ActionType.SPECIAL_FORM, 40, reason="awaken")

        # ---- 模式切換 ----
        want_mode = self.desired_mode()
        if me.get("attack_mode", "ARMOR") != want_mode and (not near or near["d"] > 10) and self.can_act(2) and self.ready(ActionType.SWITCH_ATTACK_MODE):
            return self.out(self.last_dir, None, ActionType.SWITCH_ATTACK_MODE, 30, reason="switch_mode")

        # ---- 交戰 / 脫離 ----
        if near:
            act = self.combat(obs, threats, escaping)
            if act:
                return act

        # ---- 回能 ----
        if self.safe_to_revert(obs):
            if energy < CFG["detransform_at"] and self.can_act() and self.ready(ActionType.DETRANSFORM):
                return self.out((0.0, 0.0), None, ActionType.DETRANSFORM, 20, reason="regen")

        # ---- 裝備 ----
        if not near or near["d"] > 20:
            act = self.equip_logic(threats)
            if act:
                return act

        # ---- 拾取 ----
        act = self.loot_logic(obs, threats)
        if act:
            return act

        # ---- 商店 ----
        act = self.shop_logic(obs, threats)
        if act:
            return act

        # ---- 打怪發育 ----
        act = self.farm_logic(threats)
        if act:
            return act

        return self.roam(obs, threats)

    # ------------------------------------------------------------------ sub logic
    def threat_field(self, human: bool) -> list[tuple[float, float, float, float]]:
        th = []
        for m in self.mobs:
            if m.get("is_boss"):
                th.append((m["x"], m["y"], 30.0, 12.0))
            elif m.get("is_elite"):
                th.append((m["x"], m["y"], 22.0, 8.0))
            else:
                th.append((m["x"], m["y"], CFG["mob_avoid"] if human else 10.0, 8.0 if human else 3.5))
        for tid, e in self.enemies.items():
            age = self.t - e["seen"]
            if age > (60 if human else 6):
                continue
            if human:
                th.append((e["x"], e["y"], 55.0, 14.0))
        return th

    def attack_if_possible(self, e: dict[str, Any], mv: tuple[float, float], reason: str) -> BotAction | None:
        w = self.weapon()
        if e["d"] <= w["range"] + 0.6 and self.can_act() and self.ready(ActionType.ATTACK, "attack"):
            if e.get("z_layer", 0) != self.z and w["range"] < 5:
                return None
            return self.out(mv, self.aim_at(e, w["speed"]), ActionType.ATTACK, w["cd"], reason=reason)
        return None

    def finisher_if_possible(self, e: dict[str, Any], mv: tuple[float, float]) -> BotAction | None:
        me = self.me
        if not me.get("finishers") or not self.can_act() or not self.ready(ActionType.FINISHER, "finisher"):
            return None
        ranked = sorted(enumerate(me["finishers"]), key=lambda kv: -FINISHER_SCORE.get(kv[1], 0))
        for si, fid in ranked:
            f = FINISHER_DATA.get(fid, {})
            if me.get("finisher_slots_energy", 0) < f.get("slot_cost", 1.0):
                continue
            if f.get("freeze_time_ticks", 0) > 0:
                reach = 30.0
            else:
                reach = f.get("range_radius", 4.0) * 0.85 + f.get("dash_distance", 0.0) * 0.7
            if e["d"] <= reach:
                if e.get("z_layer", 0) != self.z and not f.get("is_3d"):
                    continue
                return self.out(mv, self.aim_at(e, 3.0), ActionType.FINISHER, 20, slot=si, reason="finisher")
        return None

    def combat(self, obs: dict[str, Any], threats: list, escaping: bool) -> BotAction | None:
        me = self.me
        mx, my = self.mx, self.my
        energy = me["energy"]
        foes = self.foes
        w = self.weapon()
        wr = w["range"]
        ranged = wr >= 7.0
        humans = [f for f in foes if f["form"] == "HUMAN" and f["d"] < 45 and self.status_at(f["x"], f["y"]) != "DROPPED"]
        if humans:
            e = humans[0]
            wx, wy = self.route(e["x"] + e.get("vx", 0) * 6, e["y"] + e.get("vy", 0) * 6)
            to = (wx - mx, wy - my)
            mv = self.steer(to[0], to[1], threats, 6.0)
            act = self.attack_if_possible(e, mv, "execute_human")
            if act:
                return act
            act = self.finisher_if_possible(e, mv)
            if act:
                return act
            if e["d"] < 14 and e["d"] > wr and me["cooldowns"].get("power_active", 0) == 0 and self.can_act() and self.ready(ActionType.POWER_ACTIVE):
                return self.out(mv, self.aim_at(e, 3.0), ActionType.POWER_ACTIVE, 30, reason="gap_close")
            if me.get("has_z_mobility") and self.z == 1 and wr < 5 and e.get("z_layer", 0) == 0:
                pass
            return self.out(mv, self.aim_at(e, w["speed"]), reason="hunt_human")

        e = foes[0]
        d = e["d"]
        vulnerable = e.get("casting") or e.get("switching") or any(s in ("PARALYZE", "FREEZE", "SLEEP", "STUN") for s in e.get("statuses", []))
        weak = e.get("low_energy_fx", False)
        gear = sum(ARMOR_SCORE.get(a, 20) for a in me.get("armors", [])) + 0.7 * sum(FINISHER_SCORE.get(f, 20) for f in me.get("finishers", []))
        egear = sum(ARMOR_SCORE.get(a, 20) for a in e.get("armors", []))
        strength = energy + gear * 0.35 - egear * 0.25 + (me.get("power_level", 1) - 1) * 12
        if me.get("special_form_active"):
            strength += 40
        if e.get("special_form"):
            strength -= 40
        crowd = len([f for f in foes if f["d"] < 28])
        strength -= (crowd - 1) * 18
        engage = (energy >= CFG["fight_energy"] and strength >= 62) or (weak and energy >= 25) or (vulnerable and energy >= 30)
        cornered = d < 7 and energy < 25

        toward = norm(e["x"] - mx, e["y"] - my)
        away = (-toward[0], -toward[1])
        if engage and d < CFG["engage_dist"] and not escaping:
            # 理想距離：遠程風箏、近戰貼身
            if ranged:
                ideal = min(wr * 0.8, 14.0)
                if d > ideal + 2:
                    g = toward
                elif d < ideal - 2.5:
                    g = away
                else:
                    sign = 1.0 if (self.t // 24) % 2 == 0 else -1.0
                    g = (-toward[1] * sign, toward[0] * sign)
            else:
                g = toward if d > wr * 0.7 else (-toward[1], toward[0])
            mv = self.steer(g[0], g[1], threats, 4.5)
            act = self.finisher_if_possible(e, mv)
            if act:
                return act
            if d < 11 and me["cooldowns"].get("power_active", 0) == 0 and self.can_act(1) and self.ready(ActionType.POWER_ACTIVE):
                return self.out(mv, self.aim_at(e, 3.0), ActionType.POWER_ACTIVE, 30, reason="power_fight")
            if me.get("armors") and d < 12 and self.has_armor_special() and self.can_act(2) and self.ready(ActionType.ARMOR_SPECIAL, "armor_special"):
                return self.out(mv, self.aim_at(e, 2.0), ActionType.ARMOR_SPECIAL, 40, reason="armor_special")
            act = self.attack_if_possible(e, mv, "fight")
            if act:
                return act
            return self.out(mv, self.aim_at(e, w["speed"]), reason="position")

        if d < 32 or (escaping and d < 20):
            g = away
            if escaping:
                tx, ty = self.safe_target(mx, my)
                s = norm(tx - mx, ty - my)
                g = (s[0] * 1.4 + away[0], s[1] * 1.4 + away[1])
            flee_th = threats + [(f["x"], f["y"], 34.0, 7.0) for f in foes]
            mv = self.steer(g[0], g[1], flee_th, 4.0)
            if d < 9 or cornered:
                act = self.finisher_if_possible(e, mv)
                if act:
                    return act
            if d < 8 and self.can_act() and self.ready(ActionType.DODGE, "dodge"):
                return self.out(mv, mv, ActionType.DODGE, 20, reason="flee_dodge")
            if me.get("has_z_mobility") and self.z == 0 and d < 12 and self.can_act(1) and self.ready(ActionType.Z_MOBILITY):
                return self.out(mv, None, ActionType.Z_MOBILITY, 40, reason="flee_air")
            if d < 14 and me.get("power") in ("blink", "forest_cat", "invisible", "motor", "water_dragon", "silent_eagle", "fire_bird", "iron_shell", "wood_turtle", "killer_rabbit"):
                if me["cooldowns"].get("power_active", 0) == 0 and self.can_act(1) and self.ready(ActionType.POWER_ACTIVE):
                    return self.out(mv, mv, ActionType.POWER_ACTIVE, 30, reason="flee_power")
            # 邊退邊打
            act = self.attack_if_possible(e, mv, "flee_shoot")
            if act:
                return act
            return self.out(mv, self.aim_at(e, w["speed"]) if ranged else None, reason="flee")
        return None

    def has_armor_special(self) -> bool:
        for a in self.me.get("armors", []):
            if ARMOR_DATA.get(a, {}).get("has_armor_finisher"):
                return self.me.get("finisher_slots_energy", 0) >= 1.0
        return False

    def safe_to_revert(self, obs: dict[str, Any]) -> bool:
        me = self.me
        mx, my = self.mx, self.my
        if self.z != 0:
            return False
        if self.status_at(mx, my) != "SAFE":
            return False
        if any(s in ("BURN", "POISON") for s in me.get("statuses", [])):
            return False
        for e in self.enemies.values():
            if self.t - e["seen"] < 50 and math.hypot(e["x"] - mx, e["y"] - my) < 50:
                return False
        if any(m["d"] < (34 if m.get("is_boss") else 24) for m in self.mobs):
            return False
        if obs.get("visible_warnings"):
            return False
        for p in obs.get("visible_projectiles", []):
            if p.get("owner_id") != me["id"]:
                return False
        for kind, hx, hy, hr in self.hazards:
            if math.hypot(mx - hx, my - hy) < hr + 3:
                return False
        return True

    def human_logic(self, obs: dict[str, Any], threats: list) -> BotAction:
        me = self.me
        mx, my = self.mx, self.my
        energy = me["energy"]
        danger = False
        for f in self.foes:
            if f["d"] < 45:
                danger = True
        if any(m["d"] < 14 for m in self.mobs):
            danger = True
        for p in obs.get("visible_projectiles", []):
            if p.get("owner_id") != me["id"] and math.hypot(p["x"] - mx, p["y"] - my) < 18:
                danger = True
        st = self.status_at(mx, my)
        if energy >= 59.99 and (danger or st != "SAFE" or energy >= CFG["retransform_full"]):
            if self.ready(ActionType.TRANSFORM) and me.get("apm_remaining", 1) > 0:
                return self.out(self.last_dir, None, ActionType.TRANSFORM, 5, reason="transform")
        if st != "SAFE":
            tx, ty = self.safe_target(mx, my)
            return self.out(self.steer(tx - mx, ty - my, threats, 5.0), reason="human_zone")
        gx = gy = 0.0
        for tx, ty, rad, wgt in threats:
            d = math.hypot(mx - tx, my - ty)
            if d < rad:
                u = norm(mx - tx, my - ty)
                k = (rad - d) / rad * wgt
                gx += u[0] * k
                gy += u[1] * k
        if abs(gx) + abs(gy) > 0.3:
            return self.out(self.steer(gx, gy, threats, 3.0), reason="human_flee")
        self.last_dir = (0.0, 0.0)
        self.pos_hist.clear()
        return BotAction(reason="human_rest")

    def equip_logic(self, threats: list) -> BotAction | None:
        me = self.me
        if not self.can_act(1) or any(m["d"] < 9 for m in self.mobs):
            return None
        if self.t - self.hurt_tick < 20:
            return None
        for bag_key, eq_key, slot_key, table, action in (
            ("bag_armors", "armors", "armor_slots", ARMOR_SCORE, ActionType.SWAP_ARMOR),
            ("bag_finishers", "finishers", "finisher_slots", FINISHER_SCORE, ActionType.SWAP_FINISHER),
        ):
            bag = me.get(bag_key) or []
            if not bag or not self.ready(action):
                continue
            eq = me.get(eq_key) or []
            best = max(bag, key=lambda i: table.get(i, 0))
            if len(eq) < me.get(slot_key, 1):
                if best in eq:
                    continue
                slot = len(eq)
            else:
                slot = min(range(len(eq)), key=lambda i: table.get(eq[i], 0))
                if table.get(best, 0) <= table.get(eq[slot], 0) + 6 or best in eq:
                    continue
            self.busy_until = self.t + 8
            return self.out((0.0, 0.0), None, action, 30, slot=slot, item=best, reason="equip")
        bp = me.get("bag_powers") or []
        if bp and self.ready(ActionType.SWAP_POWER) and me.get("power_level", 1) == 1:
            best = max(bp, key=lambda i: POWER_SCORE.get(i, 0))
            if POWER_SCORE.get(best, 0) >= POWER_SCORE.get(me.get("power", ""), 0) + 15:
                self.busy_until = self.t + 8
                return self.out((0.0, 0.0), None, ActionType.SWAP_POWER, 40, item=best, reason="swap_power")
        return None

    def loot_logic(self, obs: dict[str, Any], threats: list) -> BotAction | None:
        mx, my = self.mx, self.my
        reach = 2.0 + POWER_DATA.get(self.me.get("power", ""), {}).get("pickup_radius_bonus", 0.0)
        drops = [d for d in obs.get("visible_drops", [])
                 if self.drop_tries.get(d["id"], 0) < 4 and self.status_at(d["x"], d["y"]) == "SAFE"
                 and self.drop_dist(d["x"], d["y"]) > 1.5]
        if drops:
            d0 = min(drops, key=lambda d: (d["x"] - mx) ** 2 + (d["y"] - my) ** 2)
            dist = math.hypot(d0["x"] - mx, d0["y"] - my)
            if dist <= reach:
                if self.can_act(1) and self.ready(ActionType.INTERACT):
                    self.drop_tries[d0["id"]] = self.drop_tries.get(d0["id"], 0) + 1
                    return self.out((0.0, 0.0), None, ActionType.INTERACT, 8, kind="PICKUP", reason="pickup")
                return self.out((0.0, 0.0), reason="pickup_wait")
            # 長時間走不到的掉落物放棄
            self.drop_tries[d0["id"]] = self.drop_tries.get(d0["id"], 0) + 0.02
            wx, wy = self.route(d0["x"], d0["y"])
            return self.out(self.steer(wx - mx, wy - my, threats, 4.0), reason="to_drop")
        for a in obs.get("airdrops", []):
            aid = str(a.get("id", f"{a['x']}_{a['y']}"))
            if aid in self.dead_airdrops or self.status_at(a["x"], a["y"]) != "SAFE":
                continue
            if a.get("landed") or a.get("eta_ticks", 999) <= 200:
                d = math.hypot(a["x"] - mx, a["y"] - my)
                if a.get("landed") and d < 8:
                    self.dead_airdrops.add(aid)
                    continue
                if d <= 140 and self.me["energy"] > 40:
                    if not a.get("landed") and d < 15:
                        self.last_dir = (0.0, 0.0)
                        return self.out((0.0, 0.0), reason="wait_airdrop")
                    wx, wy = self.route(a["x"], a["y"])
                    return self.out(self.steer(wx - mx, wy - my, threats, 3.5), reason="to_airdrop")
        return None

    def shop_choice(self) -> str:
        me = self.me
        costs = me.get("shop_costs") or {}
        coins = me.get("coins", 0)
        draw = costs.get("draw", 20)
        up = costs.get("upgrade_power", 30)
        drv = costs.get("upgrade_driver", 40)
        lvl = me.get("power_level", 1)
        has_gun = any(ARMOR_DATA.get(a, {}).get("changes_basic_attack") and ARMOR_DATA.get(a, {}).get("attack_range", 0) >= 7
                      for a in (me.get("armors") or []) + (me.get("bag_armors") or []))
        n_arm = len(me.get("armors") or []) + len(me.get("bag_armors") or [])
        n_fin = len(me.get("finishers") or []) + len(me.get("bag_finishers") or [])
        if (n_arm == 0 or n_fin == 0) and coins >= draw:
            return "DRAW_ITEM"
        extras = max(0, n_arm - me.get("armor_slots", 1)) + max(0, n_fin - me.get("finisher_slots", 1))
        if extras >= 2:
            return "SELL_EXTRA"
        if not has_gun and me.get("attack_mode") != "POWER" and coins >= draw and lvl >= 2:
            return "DRAW_ITEM"
        if lvl < 3 and coins >= up:
            return "UPGRADE_POWER"
        if lvl >= 3:
            if (me.get("armor_slots", 1) < 2 or me.get("finisher_slots", 1) < 2) and coins >= drv:
                return "UPGRADE_DRIVER"
            if coins >= draw and (n_arm < me.get("armor_slots", 1) or n_fin < me.get("finisher_slots", 1) or not has_gun):
                return "DRAW_ITEM"
        return ""

    def shop_logic(self, obs: dict[str, Any], threats: list) -> BotAction | None:
        if self.t < self.shop_ban_until:
            return None
        want = self.shop_choice()
        if not want:
            return None
        mx, my = self.mx, self.my
        vms = []
        for vm in (obs.get("known_vending_machines") or self.vms):
            ap = self.approach_point(vm["x"], vm["y"], 3.0)
            if ap:
                vms.append((math.hypot(ap[0] - mx, ap[1] - my), vm, ap))
        if not vms:
            return None
        _, v, ap = min(vms, key=lambda k: k[0])
        d = math.hypot(v["x"] - mx, v["y"] - my)
        if d > 180:
            return None
        if d <= 3.8 and self.drop_dist(mx, my) > 0.8:
            if any(m["d"] < 13 for m in self.mobs):
                # 先清掉旁邊的怪
                m = self.mobs[0]
                w = self.weapon()
                if m["d"] <= w["range"] + 0.8 and self.can_act(1) and self.ready(ActionType.ATTACK, "attack"):
                    return self.out((0.0, 0.0), (m["x"] - mx, m["y"] - my), ActionType.ATTACK, w["cd"], reason="clear_shop")
                if m["d"] < 8:
                    self.shop_ban_until = self.t + 60
                    return None
                return self.out((0.0, 0.0), (m["x"] - mx, m["y"] - my), reason="shop_wait")
            if self.can_act(1) and self.ready(ActionType.INTERACT):
                self.busy_until = self.t + 8
                self.pos_hist.clear()
                return self.out((0.0, 0.0), None, ActionType.INTERACT, 26, kind=want, reason="shop")
            self.last_dir = (0.0, 0.0)
            self.pos_hist.clear()
            return self.out((0.0, 0.0), reason="shop_wait")
        wx, wy = self.route(ap[0], ap[1])
        mv = self.steer(wx - mx, wy - my, threats, 4.0 if d > 12 else 9.0)
        m = self.mobs[0] if self.mobs else None
        if m and not m.get("is_boss"):
            w = self.weapon()
            if m["d"] <= w["range"] + 0.5 and self.can_act(2) and self.ready(ActionType.ATTACK, "attack"):
                return self.out(mv, (m["x"] - mx, m["y"] - my), ActionType.ATTACK, w["cd"], reason="shop_path_hit")
        return self.out(mv, reason="to_shop")

    def farm_logic(self, threats: list) -> BotAction | None:
        me = self.me
        mx, my = self.mx, self.my
        w = self.weapon()
        wr = w["range"]
        ranged = wr >= 7.0
        energy = me["energy"]
        need = CFG["farm_energy"] if ranged else CFG["farm_energy"] + 8
        if energy < need:
            return None
        targets = [m for m in self.mobs if not m.get("is_boss") and self.status_at(m["x"], m["y"]) == "SAFE"
                   and (not m.get("is_elite") or (ranged and energy > 70))]
        if not targets:
            return None
        m = targets[0]
        d = m["d"]
        toward = norm(m["x"] - mx, m["y"] - my)
        if ranged:
            ideal = min(wr * 0.85, 13.0)
            if d > ideal + 1.0:
                g = toward
            elif d < ideal - 3.0:
                g = (-toward[0], -toward[1])
            else:
                g = (-toward[1], toward[0])
        else:
            g = toward if d > wr * 0.8 else (-toward[1], toward[0])
        others = [(o["x"], o["y"], 20.0 if o.get("is_boss") or o.get("is_elite") else 7.0, 4.0) for o in self.mobs if o is not m]
        mv = self.steer(g[0], g[1], others, 4.0)
        if d <= wr + 0.5 and self.can_act(1) and self.ready(ActionType.ATTACK, "attack"):
            return self.out(mv, (m["x"] - mx, m["y"] - my), ActionType.ATTACK, w["cd"], reason="farm")
        return self.out(mv, (m["x"] - mx, m["y"] - my), reason="farm_move")

    def roam(self, obs: dict[str, Any], threats: list) -> BotAction:
        mx, my = self.mx, self.my
        if self.status_at(mx, my) != "SAFE":
            tx, ty = self.safe_target(mx, my)
        else:
            safe = []
            for r in range(5):
                for c in range(5):
                    if self.gs and self.gs[r][c] == "SAFE":
                        safe.append(((c + 0.5) * self.cell, (r + 0.5) * self.cell))
            if safe and len(safe) <= 9:
                # 圈小時待在安全區中央外緣
                cx = sum(p[0] for p in safe) / len(safe)
                cy = sum(p[1] for p in safe) / len(safe)
            else:
                cx, cy = 250.0, 250.0
            # 環繞中心巡邏（半徑避開 Boss）
            ang = math.atan2(my - cy, mx - cx) + 0.45
            rad = 70.0 if len(safe) > 5 else 38.0
            tx, ty = cx + math.cos(ang) * rad, cy + math.sin(ang) * rad
            if self.status_at(tx, ty) != "SAFE":
                tx, ty = self.safe_target(mx, my)
                if math.hypot(tx - mx, ty - my) < 10:
                    r, c = self.cell_of(mx, my)
                    tx, ty = (c + 0.5) * self.cell, (r + 0.5) * self.cell
        if math.hypot(tx - mx, ty - my) < 4:
            self.last_dir = (0.0, 0.0)
            self.pos_hist.clear()
            return self.out((0.0, 0.0), reason="hold")
        flee = threats + [(m["x"], m["y"], 18.0, 4.0) for m in self.mobs]
        tx, ty = self.route(tx, ty)
        return self.out(self.steer(tx - mx, ty - my, flee, 3.0), reason="roam")


if __name__ == "__main__":
    run_bot(SonnetBot)
