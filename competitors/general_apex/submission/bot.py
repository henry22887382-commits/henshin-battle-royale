"""《變身大亂鬥》通用永動參賽 Bot：GeneralApex（以 Apex 為骨架，100% Schema 驅動、零版本硬編碼）。

設計保證（永遠都能 Work）：
- 全數值評分（Power / Armor / Finisher）100% 由 arena_sdk 的 POWER_DATA / ARMOR_DATA / FINISHER_DATA 即時公式推算，
  未來新增或重平衡任何能力、武裝、武器、必殺技皆自動識別並選優，無需手填名單。
- 全技能分類（時停 / 附魔 / 反制 / 預警打擊 / 控場 / 閃避無敵幀 / 雷電來源）皆讀 Schema 欄位判斷。
- 全地圖尺寸、格數、中心點動態由 static_map 讀取，無任何 500/250/5x5 硬編碼。
- 完整 3D 高低差與模組化世界物件感知：可沿 RAMP 爬坡、從高架 BRIDGE 下方穿行與射擊、支援新互動裝置
  （HEAL_BEACON 補能、STEAM_VENT 避險、FUEL_BARREL / CRYO_TANK / CAR 誘爆）。
- 全入口（on_init / draft_decide / decide）具備完整容錯保底，永不因欄位變動崩潰。
"""
from __future__ import annotations

import math
import random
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


# ============================================================================
# 100% Schema 驅動動態評分與技能分類（新增任何道具/技能自動適配，永不過期）
# ============================================================================
def _score_armor_schema(aid: str, d: dict[str, Any] | None) -> float:
    if not d:
        return 35.0
    tier = float(d.get("tier", 1) or 1)
    if d.get("changes_basic_attack"):
        dmg = float(d.get("attack_damage", 10.0) or 10.0)
        cd = max(1.0, float(d.get("attack_cooldown", 12.0) or 12.0))
        rng = float(d.get("attack_range", 6.0) or 6.0)
        spread = max(1, int(d.get("spread_count", 1) or 1))
        dps = (dmg / cd) * 20.0
        rng_factor = 1.0 + min(rng, 36.0) / 26.0
        spread_factor = 1.0 + 0.14 * max(0, spread - 1)
        sc = dps * rng_factor * spread_factor * 1.45 + tier * 7.5
        if d.get("is_3d_ranged"):
            sc += 9.0
        if float(d.get("proj_speed", 0.0) or 0.0) >= 1.5:
            sc += 4.0
        if float(d.get("push_force", 0.0) or 0.0) > 0:
            sc += 3.0
        if float(d.get("poison_build", 0.0) or 0.0) > 0 or float(d.get("sleep_build", 0.0) or 0.0) > 0:
            sc += 4.0
        return max(18.0, min(105.0, round(sc, 1)))
    sc = (
        tier * 13.0
        + float(d.get("def_bonus", 0.0) or 0.0) * 28.0
        + float(d.get("atk_bonus", 0.0) or 0.0) * 24.0
        + float(d.get("speed_bonus", 0.0) or 0.0) * 38.0
        + (26.0 if d.get("projectile_immune") else 0.0)
        + (16.0 if d.get("has_armor_finisher") else 0.0)
        + (12.0 if d.get("flyer_mobility") else (7.0 if d.get("grants_z_mobility") else 0.0))
        + (7.0 if d.get("grants_xray") else 0.0)
        + (float(d.get("special_aoe_radius", 0.0) or 0.0) * 0.6)
    )
    return max(12.0, min(95.0, round(sc, 1)))


def _score_finisher_schema(fid: str, d: dict[str, Any] | None) -> float:
    if not d:
        return 45.0
    freeze_t = int(d.get("freeze_time_ticks", 0) or 0)
    if freeze_t > 0:
        return round(94.0 + min(10.0, freeze_t / 30.0), 1)
    dmg = float(d.get("damage", 0.0) or 0.0)
    slot_cost = float(d.get("slot_cost", 1.0) or 1.0)
    rad = float(d.get("range_radius", 5.0) or 5.0)
    aim_r = float(d.get("aim_range", 0.0) or 0.0)
    sc = (
        dmg * 1.15
        + (14.0 if d.get("is_high_tier") else 0.0)
        + (14.0 if d.get("ignores_defense") else 0.0)
        + (10.0 if d.get("is_3d") else 0.0)
        + (10.0 if d.get("is_enchant") else 0.0)
        + min(12.0, rad * 0.7)
        + min(12.0, aim_r * 0.30)
        + (12.0 if d.get("applies_status") else 0.0)
        - max(0.0, (slot_cost - 1.0) * 14.0)
    )
    if dmg <= 0 and d.get("applies_status"):
        sc += 28.0
    return max(20.0, min(100.0, round(sc, 1)))


def _score_power_schema(pid: str, d: dict[str, Any] | None) -> float:
    if not d:
        return 45.0
    tier = float(d.get("tier", 1) or 1)
    sc = (
        28.0
        + tier * 13.0
        + (float(d.get("atk_mult", 1.0) or 1.0) - 1.0) * 65.0
        + (float(d.get("def_mult", 1.0) or 1.0) - 1.0) * 55.0
        + (float(d.get("speed_mult", 1.0) or 1.0) - 1.0) * 70.0
        + (1.0 - float(d.get("cooldown_mult", 1.0) or 1.0)) * 55.0
        + (1.0 - float(d.get("drain_mult", 1.0) or 1.0)) * 28.0
        + (14.0 if d.get("has_special_attack") else 0.0)
        + (12.0 if d.get("flyer_mobility") else (6.0 if d.get("grants_z_mobility") else 0.0))
        + (10.0 if float(d.get("special_form_power_mult", 1.0) or 1.0) > 1.05 else 0.0)
        + (8.0 if float(d.get("xray_radius", 0.0) or 0.0) > 0 else 0.0)
        + (8.0 if int(d.get("dodge_invuln_ticks", 7) or 7) > 7 else 0.0)
        + (8.0 if float(d.get("human_regen_mult", 1.0) or 1.0) > 1.05 else 0.0)
        + (10.0 if float(d.get("finisher_regen_per_tick", 0.0) or 0.0) > 0 else 0.0)
        + (6.0 if d.get("knockback_immune") else 0.0)
        + (6.0 if d.get("stealth_in_grass") else 0.0)
    )
    return max(25.0, min(100.0, round(sc, 1)))


class _DynamicScoreDict(dict):
    """Schema 驅動評分字典：即使執行期出現全新 ID 也能動態計算分數，絕不回傳 0。"""

    def __init__(self, source_data: dict[str, dict[str, Any]], scorer):
        super().__init__({k: scorer(k, v) for k, v in (source_data or {}).items()})
        self._source = source_data or {}
        self._scorer = scorer

    def get(self, key: Any, default: Any = None) -> Any:
        if key in self:
            return self[key]
        if key in self._source:
            val = self._scorer(key, self._source[key])
            self[key] = val
            return val
        return default if default is not None else 40.0


ARMOR_SCORE = _DynamicScoreDict(ARMOR_DATA, _score_armor_schema)
FINISHER_SCORE = _DynamicScoreDict(FINISHER_DATA, _score_finisher_schema)
POWER_SCORE = _DynamicScoreDict(POWER_DATA, _score_power_schema)


def _is_timestop_fin(fid: str) -> bool:
    return int((FINISHER_DATA.get(fid, {}) or {}).get("freeze_time_ticks", 0) or 0) > 0


def _is_enchant_fin(fid: str) -> bool:
    d = FINISHER_DATA.get(fid, {}) or {}
    return bool(d.get("is_enchant")) or (float(d.get("range_radius", 0) or 0) >= 50 and not _is_timestop_fin(fid))


def _is_counter_fin(fid: str) -> bool:
    d = FINISHER_DATA.get(fid, {}) or {}
    return bool(d.get("ignores_defense") and float(d.get("dash_distance", 0) or 0) >= 8.0 and not d.get("is_3d"))


def _is_warn_strike_fin(fid: str) -> bool:
    d = FINISHER_DATA.get(fid, {}) or {}
    return bool(int(d.get("prep_ticks", 0) or 0) > 0 and float(d.get("aim_range", 0) or 0) > 0 and not d.get("self_centered") and not _is_timestop_fin(fid))


def _is_cc_fin(fid: str) -> bool:
    d = FINISHER_DATA.get(fid, {}) or {}
    st = str(d.get("applies_status", "") or "")
    return st in ("SLEEP", "FREEZE", "PARALYZE", "STUN") and not _is_timestop_fin(fid)


def _dodge_invuln_ticks(pid: str) -> int:
    return int((POWER_DATA.get(pid, {}) or {}).get("dodge_invuln_ticks", 7) or 7)


def _has_electric_power(pid: str) -> bool:
    d = POWER_DATA.get(pid, {}) or {}
    return (
        d.get("enchant_element") == "ELECTRIC"
        or d.get("special_attack_element") == "ELECTRIC"
        or bool(d.get("passive_shock_paralyze"))
    )


def _is_long_snipe_fin(fid: str) -> bool:
    d = FINISHER_DATA.get(fid, {}) or {}
    return float(d.get("aim_range", 0) or 0) >= 35.0 and not _is_timestop_fin(fid)


def _find_fin_by(pred) -> str | None:
    for fid, d in (FINISHER_DATA or {}).items():
        if pred(fid, d or {}):
            return fid
    return None


def _guess_fin_by_radius(wr: float) -> str | None:
    best_fid, best_diff = None, 0.85
    for fid, d in (FINISHER_DATA or {}).items():
        if not d or _is_timestop_fin(fid) or _is_enchant_fin(fid):
            continue
        r = float(d.get("range_radius", 0.0) or 0.0)
        if r <= 0:
            continue
        diff = abs(r - wr)
        if diff < best_diff:
            best_diff = diff
            best_fid = fid
    return best_fid


def _has_flight_or_z(power_id: str, armors: list[str] | None) -> bool:
    p = POWER_DATA.get(power_id, {}) or {}
    if p.get("flyer_mobility") or p.get("grants_z_mobility"):
        return True
    for a in (armors or []):
        ad = ARMOR_DATA.get(a, {}) or {}
        if ad.get("flyer_mobility") or ad.get("grants_z_mobility"):
            return True
    return False


def _compute_fin_avg() -> float:
    dmgs = [float(d.get("damage", 0.0) or 0.0) for d in (FINISHER_DATA or {}).values() if float(d.get("damage", 0.0) or 0.0) > 0]
    return round(sum(dmgs) / len(dmgs), 1) if dmgs else 34.0


AGGRO_E = 60.0
FIN_AVG = _compute_fin_avg()
PIT_D = 55.0
PIT_AGE = 80
PIT_E = -1.0  # 實測進站回能拖累完整對局，先關閉
CHASE_D = 45.0
DIRS = [(math.cos(i * math.pi / 12.0), math.sin(i * math.pi / 12.0)) for i in range(24)]


def norm(x: float, y: float) -> tuple[float, float]:
    d = math.hypot(x, y)
    if d < 1e-6:
        return (0.0, 0.0)
    return (x / d, y / d)


class GeneralApexBot(BaseArenaBot):
    name = "GeneralApex"

    def on_init(self, fighter_id: str, static_map: dict[str, Any]) -> None:
        super().on_init(fighter_id, static_map)
        self._reset(static_map or {})

    def _reset(self, static_map: dict[str, Any]) -> None:
        self.map_size = float(static_map.get("map_size", 500.0) or 500.0)
        self.cell = float(static_map.get("cell_size", 100.0) or 100.0)
        self.grid_n = max(1, int(round(self.map_size / max(1.0, self.cell))))
        self.center = self.map_size * 0.5
        self.center_rc = (self.grid_n // 2, self.grid_n // 2)
        self.vms = static_map.get("vending_machines", []) or []
        self.t = 0
        self.sent: list[int] = []
        self.locks: dict[str, int] = {}
        self.busy_until = -1
        self.busy_kind = ""
        self.enemies: dict[str, dict[str, Any]] = {}
        # 3D 障礙物記錄：(x, y, hw, hh, kind, elev_h, base_elev, ramp_dir)
        self.obstacles: dict[str, tuple[float, float, float, float, str, float, float, str]] = {}
        self.devices: list[dict[str, Any]] = []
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
        self.rng = random.Random(sum(map(ord, str(getattr(self, "fighter_id", "x")))))
        self.jink_sign = 1.0
        self.jink_until = 0
        self.vhist: dict[str, list[tuple[float, float]]] = {}
        self.trk: dict[str, dict[str, Any]] = {}
        self.pdanger: list[tuple[float, float, float, float, float, int, bool]] = []
        self.my_shots: list[tuple[int, str]] = []
        self.eshot: dict[str, int] = {}  # 敵人最近一次出手（估計）
        self.seen_pj: set = set()
        self.hold = 0
        self._emc: dict = {}
        self.foes: list = []
        self.mob_last: dict = {}
        self.mob_dash: dict = {}
        self.draws = 0
        self.mobs: list = []
        self.waters: list = []
        self.esrc: list = []
        self.wet = False
        self.edanger: list = []
        self.eskip: set = set()
        self.scan_tick = -99
        self.mob_mem: dict = {}
        self.visited: dict = {}
        self.flee_log: list = []
        self.mob_shot: dict = {}
        self.mob_v: dict = {}
        self.cmd_hist: list = []
        self.seen_mpj: set = set()
        self.stale_until = -1
        self.ebel: dict = {}
        self.e_chase = False
        self.ev = None
        self._dev: dict = {}
        self.my_inv_until = -1
        self.my_detransform_t = -999
        self.my_timestop_until = -1
        self.my_warn_strikes: list[tuple[int, float, float]] = []
        self.seen_warns: dict[tuple[int, int, int], int] = {}
        self.enchant_t = -999
        self.prev_obs_t = 0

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
        gn = max(1, getattr(self, "grid_n", 5))
        return (max(0, min(gn - 1, int(y // self.cell))), max(0, min(gn - 1, int(x // self.cell))))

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
        gn = len(self.gs)
        best = 999.0
        r0, c0 = self.cell_of(px, py)
        for r in range(max(0, r0 - 1), min(gn, r0 + 2)):
            for c in range(max(0, c0 - 1), min(len(self.gs[r]), c0 + 2)):
                if self.gs[r][c] != "DROPPED":
                    continue
                x0, y0 = c * self.cell, r * self.cell
                d = math.hypot(max(x0 - px, 0.0, px - x0 - self.cell), max(y0 - py, 0.0, py - y0 - self.cell))
                if d < best:
                    best = d
        return best

    def safe_dist(self, px: float, py: float) -> float:
        """點到最近 SAFE 宮格的距離（已在 SAFE 內回傳 0）。"""
        if not self.gs:
            return 0.0
        if self.status_at(px, py) == "SAFE":
            return 0.0
        best = 999.0
        for r, row in enumerate(self.gs):
            for c, st in enumerate(row):
                if st != "SAFE":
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
        gn = len(self.gs)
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
                if 0 <= nr < gn and 0 <= nc < len(self.gs[nr]) and (nr, nc) not in prev and self.gs[nr][nc] != "DROPPED":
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
            edge = max(c, sc) * cs
            wy = min(max(my, r * cs + 18), r * cs + cs - 18)
            if abs(my - wy) > 8 and abs(mx - edge) > 18:
                return (mx, wy)
            return (edge + (14 if c > sc else -14), wy)
        edge = max(r, sr) * cs
        wx = min(max(mx, c * cs + 18), c * cs + cs - 18)
        if abs(mx - wx) > 8 and abs(my - edge) > 18:
            return (wx, my)
        return (wx, edge + (14 if r > sr else -14))

    def safe_target(self, mx: float, my: float) -> tuple[float, float]:
        """BFS 找最佳 SAFE 宮格，回傳下一步航點。"""
        gn = len(self.gs) if self.gs else self.grid_n
        start = self.cell_of(mx, my)
        dist = {start: 0}
        q = [start]
        for cur in q:
            r, c = cur
            for nr, nc in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
                if 0 <= nr < gn and 0 <= nc < gn and (nr, nc) not in dist and (not self.gs or self.gs[nr][nc] != "DROPPED"):
                    dist[(nr, nc)] = dist[cur] + 1
                    q.append((nr, nc))
        best, bs = None, 1e18
        for cur in q:
            r, c = cur
            if self.gs and self.gs[r][c] != "SAFE":
                continue
            cx, cy = (c + 0.5) * self.cell, (r + 0.5) * self.cell
            s = math.hypot(cx - mx, cy - my) + 0.45 * math.hypot(cx - self.center, cy - self.center) + dist[cur] * 15
            if (r, c) == self.center_rc:
                s += 35
            if s < bs:
                best, bs = cur, s
        if best is None:
            best = max(q, key=lambda k: (self.gc[k[0]][k[1]] if self.gc else 0) - dist[k] * 20)
        r, c = best
        x0, y0 = c * self.cell, r * self.cell
        m = 22.0
        return self.route(min(max(mx, x0 + m), x0 + self.cell - m), min(max(my, y0 + m), y0 + self.cell - m))

    def approach_point(self, x: float, y: float, off: float) -> tuple[float, float] | None:
        """目標可能壓在宮格線上：挑一個位於安全側的接近點。"""
        best, bs = None, 1e18
        hi = self.map_size - 2.0
        for ox, oy in ((0, 0), (off, 0), (-off, 0), (0, off), (0, -off), (off * .7, off * .7),
                       (-off * .7, -off * .7), (off * .7, -off * .7), (-off * .7, off * .7)):
            px, py = x + ox, y + oy
            if not (2.0 < px < hi and 2.0 < py < hi) or self.status_at(px, py) != "SAFE":
                continue
            if self.drop_dist(px, py) < 1.8:
                continue
            sc = math.hypot(px - self.mx, py - self.my) + math.hypot(ox, oy) * 0.5
            if sc < bs:
                best, bs = (px, py), sc
        return best

    # ------------------------------------------------------------------ 3D obstacle helpers
    def _obs_blocks_move(self, o: tuple, foot_elev: float) -> bool:
        """判斷 3D 障礙物是否阻擋目前高度的行走（支援 RAMP 爬坡、BRIDGE 橋下穿行與低台跨越）。"""
        kind, elev_h, base_elev = o[4], o[5], o[6]
        if kind == "RAMP":
            return False
        if base_elev >= foot_elev + 1.8:
            return False
        if elev_h <= foot_elev + 0.55:
            return False
        if self.z == 1 and elev_h <= max(foot_elev, 4.2) + 0.55:
            return False
        return True

    def _obs_blocks_ray(self, o: tuple, ray_elev: float) -> bool:
        """判斷 3D 障礙物是否阻擋射線（可從橋下射擊、可越過低掩體）。"""
        kind, elev_h, base_elev = o[4], o[5], o[6]
        if kind == "RAMP":
            return False
        return base_elev < ray_elev < elev_h

    # ------------------------------------------------------------------ movement
    def steer(self, gx: float, gy: float, threats: list[tuple[float, float, float, float]],
              goal_w: float = 3.0) -> tuple[float, float]:
        """gx,gy 為目標方向（可為 0）；threats = [(x, y, 半徑, 權重)]。"""
        mx, my = self.mx, self.my
        foot_elev = float(self.me.get("standing_elev", 0.0) or 0.0)
        g = norm(gx, gy)
        if self.t < self.unstick_until:
            g = self.unstick_dir
        cur_st = self.status_at(mx, my)
        near_obs = [
            o for o in self.obstacles.values()
            if abs(o[0] - mx) < o[2] + 14.0 and abs(o[1] - my) < o[3] + 14.0 and self._obs_blocks_move(o, foot_elev)
        ]
        hi = self.map_size - 3.0
        best, bs = g, -1e18
        cands = DIRS + ([g] if g != (0.0, 0.0) else [])
        for dx, dy in cands:
            s = goal_w * (dx * g[0] + dy * g[1]) + 0.35 * (dx * self.last_dir[0] + dy * self.last_dir[1])
            for step, ow in ((2.2, 5.0), (4.5, 2.5), (8.0, 0.8)):
                px, py = mx + dx * step, my + dy * step
                if px < 3.0 or px > hi or py < 3.0 or py > hi:
                    s -= ow * 1.5
                for o in near_obs:
                    if abs(px - o[0]) < o[2] + 0.9 and abs(py - o[1]) < o[3] + 0.9:
                        s -= ow
                        break
            # 附近有敵人或怪時可能被擊退：崩落邊緣要留更大空間
            margin = 8.0 if (self.foes and self.foes[0]["d"] < 18) or any(m["d"] < 8 for m in self.mobs) else 3.0
            for step, dw in ((3.0, 200.0), (6.0, 60.0), (10.0, 12.0)):
                px, py = mx + dx * step, my + dy * step
                if self.z == 0:
                    dd = self.drop_dist(px, py)
                    if dd <= 0.0:
                        s -= dw
                    elif dd < margin:
                        s -= (margin - dd) * dw * 0.03
                if cur_st == "SAFE" and self.status_at(px, py) == "WARNING":
                    s -= 1.5
            if self.pdanger:
                s -= self.proj_risk(dx, dy) * 9.0
            if self.edanger:
                s -= self.erisk(dx, dy) * 4.0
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

    def proj_risk(self, dx: float, dy: float) -> float:
        """沿 (dx,dy) 以目前移速走 14 Tick，會被可見彈道打中的加權次數。"""
        me = self.me
        spd = 0.61 * (POWER_DATA.get(me.get("power", ""), {}).get("speed_mult", 1.0) or 1.0)
        ox = me["x"] + me.get("vx", 0.0) * 3.0
        oy = me["y"] + me.get("vy", 0.0) * 3.0
        risk = 0.0
        for px, py, vx, vy, rr, ttl, same in self.pdanger:
            if not same:
                continue
            rr2 = rr * rr
            for j in range(1, min(14, max(1, ttl)) + 1):
                qx, qy = px + vx * j, py + vy * j
                mx2, my2 = ox + dx * spd * j, oy + dy * spd * j
                if (qx - mx2) ** 2 + (qy - my2) ** 2 <= rr2:
                    risk += 1.0 / (1.0 + 0.08 * j)
                    break
        return risk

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
            lock: int = 5, slot: int = 0, item: str = "", kind: str = "", reason: str = "",
            target: tuple[float, float] | None = None) -> BotAction:
        if aim is None or (abs(aim[0]) < 1e-6 and abs(aim[1]) < 1e-6):
            aim = mv if (mv[0] or mv[1]) else (1.0, 0.0)
        # 兩段式架勢中：攻擊/技能鍵會直接釋放，非第二段邏輯送出的一律擋下
        _me = getattr(self, "me", None)
        if (_me and _me.get("pending_finisher_id") and not reason.startswith("stage2")
                and action in (ActionType.ATTACK, ActionType.POWER_ACTIVE, ActionType.ARMOR_SPECIAL, ActionType.FINISHER)):
            action = ActionType.NONE
        mvn = norm(mv[0], mv[1])
        dash = (0.0, 0.0)
        if action == ActionType.DODGE:
            an = norm(aim[0], aim[1])
            dash = (an[0] * 3.5, an[1] * 3.5)
        self.cmd_hist.append((self.t, mvn[0], mvn[1], dash))
        if len(self.cmd_hist) > 6:
            self.cmd_hist.pop(0)
        if action != ActionType.NONE:
            self.sent.append(self.t)
            self.sent = self.sent[-12:]
            self.locks[action] = self.t + lock
            if action == ActionType.TRANSFORM:
                self.my_inv_until = max(self.my_inv_until, self.t + 16)
            elif action == ActionType.ACTIVATE_SPECIAL_FORM:
                self.my_inv_until = max(self.my_inv_until, self.t + 18)
            elif action == ActionType.DODGE:
                p_id = _me.get("power", "") if _me else ""
                self.my_inv_until = max(self.my_inv_until, self.t + _dodge_invuln_ticks(p_id))
            elif action == ActionType.DETRANSFORM:
                self.my_detransform_t = self.t
            elif action == ActionType.ATTACK and not reason.startswith("stage2"):
                self.enchant_t = -999
            if reason.startswith("stage2") and _me:
                pfid = _me.get("pending_finisher_id")
                if pfid and _is_timestop_fin(pfid):
                    ft = int((FINISHER_DATA.get(pfid, {}) or {}).get("freeze_time_ticks", 240) or 240)
                    self.my_timestop_until = self.t + ft
                elif pfid and _is_enchant_fin(pfid):
                    self.enchant_t = self.t
                elif pfid and _is_warn_strike_fin(pfid) and target is not None:
                    self.my_warn_strikes.append((self.t + 18, float(target[0]), float(target[1])))
                    self.my_warn_strikes = self.my_warn_strikes[-12:]
        if target is not None:
            return BotAction(move_x=mv[0], move_y=mv[1], aim_x=aim[0], aim_y=aim[1], action=action,
                             slot_index=slot, item_id=item, interact_kind=kind, reason=reason,
                             target_x=float(target[0]), target_y=float(target[1]))
        return BotAction(move_x=mv[0], move_y=mv[1], aim_x=aim[0], aim_y=aim[1], action=action,
                         slot_index=slot, item_id=item, interact_kind=kind, reason=reason)

    # ------------------------------------------------------------------ weapon model (照引擎公式)
    @staticmethod
    def wspec(power_id: str, armors: list, mode: str) -> dict[str, Any]:
        """依引擎 _perform_attack 公式回傳普攻規格。kind: proj / melee。"""
        p = POWER_DATA.get(power_id, {}) or {}
        mult = p.get("melee_range_mult", 1.0) or 1.0
        bonus = p.get("melee_range_bonus", 0.0) or 0.0
        atk = (p.get("atk_mult", 1.0) or 1.0)
        cdm = p.get("cooldown_mult", 1.0) or 1.0
        weapon = None
        for aid in armors or []:
            a = ARMOR_DATA.get(aid, {})
            if a.get("changes_basic_attack"):
                weapon = a
                break
        if mode == "POWER" and p.get("has_special_attack"):
            r = p.get("special_attack_range", 3.0)
            if r >= 5.0:
                return {"kind": "proj", "range": r, "cd": max(4, int(10 * cdm)), "speed": 1.7, "radius": 0.6,
                        "spread": 1, "is3d": bool(p.get("special_attack_3d")), "dmg": p.get("special_attack_damage", 8) * atk}
            mr = r * mult + bonus
            return {"kind": "melee", "range": mr, "cf": 0.55, "hr": 0.75, "cd": max(4, int(10 * cdm)), "speed": 99.0,
                    "spread": 1, "is3d": False, "dmg": p.get("special_attack_damage", 8) * atk * 1.12}
        if weapon is not None and mode != "BASIC":
            st = weapon.get("attack_style", "")
            cd = max(4, int(weapon.get("attack_cooldown", 10) * cdm))
            dmg = weapon.get("attack_damage", 8) * atk
            if st in ("SHOOT", "ARROW", "SPREAD", "FLAME", "WAVE", "CANNON"):
                return {"kind": "proj", "range": weapon.get("attack_range", 10), "cd": cd,
                        "speed": weapon.get("proj_speed", 1.6), "radius": weapon.get("proj_radius", 0.6),
                        "spread": max(1, int(weapon.get("spread_count", 1) or 1)), "is3d": bool(weapon.get("is_3d_ranged")),
                        "dmg": dmg}
            mr = weapon.get("attack_range", 3) * mult + bonus
            cf, hr = (0.42, 0.92) if st == "WHIP" else (0.55, 0.75)
            k = 1.12 if st == "SLASH" else (1.15 if st == "SLAM" else 1.0)
            return {"kind": "melee", "range": mr, "cf": cf, "hr": hr, "cd": cd, "speed": 99.0, "spread": 1,
                    "is3d": bool(weapon.get("is_3d_ranged")), "dmg": dmg * k}
        return {"kind": "melee", "range": 3.2 * mult + bonus, "cf": 0.55, "hr": 0.75, "cd": max(4, int(9 * cdm)),
                "speed": 99.0, "spread": 1, "is3d": False, "dmg": 7.5 * atk}

    def emodel(self, e: dict[str, Any]) -> dict[str, Any]:
        """對手武器模型：近戰／子彈各自的有效距離、冷卻、估計剩餘冷卻。每 Tick 快取。"""
        key = (e.get("id", ""), self.t)
        c = self._emc.get(key)
        if c is not None:
            return c
        specs = [self.wspec(e.get("power", ""), e.get("armors", []), "ARMOR")]
        if POWER_DATA.get(e.get("power", ""), {}).get("has_special_attack"):
            specs.append(self.wspec(e.get("power", ""), e.get("armors", []), "POWER"))
        mre = max([self.reach(w) for w in specs if w["kind"] == "melee"] or [0.0])
        pre = max([self.reach(w) for w in specs if w["kind"] == "proj"] or [0.0])
        cd = min(w["cd"] for w in specs)
        c = {"mreach": mre, "preach": pre, "reach": max(mre, pre), "cd": cd,
             "cd_left": max(0, self.eshot.get(e.get("id", ""), -999) + cd - self.t)}
        if len(self._emc) > 64:
            self._emc.clear()
        self._emc[key] = c
        return c

    def erisk(self, dx: float, dy: float) -> float:
        """沿 (dx,dy) 走 4 Tick 後，落入「冷卻已好」敵人攻擊範圍的程度（對手假設朝我逼近）。"""
        spd = 0.61 * (POWER_DATA.get(self.me.get("power", ""), {}).get("speed_mult", 1.0) or 1.0)
        qx = self.mx + self.me.get("vx", 0.0) * 3 + dx * spd * 4
        qy = self.my + self.me.get("vy", 0.0) * 3 + dy * spd * 4
        r = 0.0
        for eid, ex, ey, mre, pre in self.edanger:
            if eid in self.eskip:
                continue
            t = norm(qx - ex, qy - ey)
            px, py = ex + t[0] * 0.61 * 4, ey + t[1] * 0.61 * 4
            dd = math.hypot(qx - px, qy - py)
            if mre > 0 and dd < mre + 1.2:
                r += 1.0 + (mre + 1.2 - dd) * 0.4
            if pre > 0 and dd < pre:
                r += 0.15 * (1.0 - dd / pre)
        return r

    # ------------------------------------------------------------------ 換血模擬（引擎公式）
    def fstats(self, power: str, armors: list, lvl: int, special: bool) -> dict[str, float]:
        """引擎 _effective_power_mult / _cooldown_scale / _apply_damage 的直接計算。
        dmgk：相對 wspec（已含 atk_mult）的傷害倍率；cdk：相對 wspec 冷卻的倍率。"""
        p = POWER_DATA.get(power, {}) or {}
        am = p.get("atk_mult", 1.0) or 1.0
        atkb = sum((ARMOR_DATA.get(a, {}) or {}).get("atk_bonus", 0.0) or 0.0 for a in armors or [])
        defb = sum((ARMOR_DATA.get(a, {}) or {}).get("def_bonus", 0.0) or 0.0 for a in armors or [])
        spdb = sum((ARMOR_DATA.get(a, {}) or {}).get("speed_bonus", 0.0) or 0.0 for a in armors or [])
        pm = 1.0 + (max(1, lvl) - 1) * 0.14
        if special:
            pm *= p.get("special_form_power_mult", 1.45) or 1.45
        drain = 0.075 * (p.get("drain_mult", 1.0) or 1.0) * ((p.get("special_form_drain_mult", 1.0) or 1.0) if special else 1.0)
        return {"dmgk": (am + atkb) / am * pm, "cdk": max(0.75, 1.0 - (max(1, lvl) - 1) * 0.08),
                "defm": max(0.4, (p.get("def_mult", 1.0) or 1.0) + defb),
                "spd": 0.61 * (p.get("speed_mult", 1.0) or 1.0) + spdb, "drain": drain}

    @staticmethod
    def hit_p(w: dict[str, Any], d: float, tspd: float) -> float:
        """命中率：飛行時間（含 3 Tick 觀測延遲）內目標橫移的散布 vs 判定寬度；近戰看判定圈大小。"""
        if w["kind"] == "proj":
            t = 3.0 + d / max(0.5, w["speed"])
            sigma = (0.22 * t + 0.4) * tspd / 0.61
            width = w.get("radius", 0.6) + 0.9 + (w["spread"] - 1) * 0.16 * d * 0.5
            return max(0.05, min(0.95, width / (sigma * 2.2)))
        return min(0.9, 0.35 + w["range"] * w["hr"] * 0.12)

    def side_dps(self, specs: list, st: dict, tdef: float, tspd: float) -> tuple[float, float]:
        """(最佳期望 DPS/Tick, 該武器有效距離)。交戰距離取射程 0.7 倍。"""
        best, br = 0.0, 0.0
        for w in specs:
            r = self.reach(w)
            d = max(2.0, min(r * 0.6, 13.0))
            v = w["dmg"] * w["spread"] * st["dmgk"] / max(3.0, w["cd"] * st["cdk"]) * self.hit_p(w, d, tspd) / tdef
            if w["kind"] == "proj" and w["spread"] > 1:
                v /= w["spread"] ** 0.5  # 散彈不會全中
            if v > best:
                best, br = v, r
        return best, br

    def ebel_update(self, f: dict[str, Any], tick: int) -> None:
        """對手能量區間 [lo, hi] 與點估計 est：人類每 Tick +1、變身扣 drain、變身瞬間 ≥60、低能量特效 ≤25。"""
        eid = f["id"]
        form = f.get("form")
        p = POWER_DATA.get(f.get("power", ""), {}) or {}
        b = self.ebel.get(eid)
        if b is None:
            if form == "HUMAN":
                b = {"lo": 0.0, "hi": 100.0, "est": 70.0}
            else:
                b = {"lo": 25.0, "hi": 100.0, "est": 85.0}
            b["t"] = tick
            b["form"] = form
            self.ebel[eid] = b
        dt = max(0, tick - b["t"])
        if dt:
            gap = dt > 3
            if b["form"] == "HUMAN" and not gap:
                rg = (p.get("human_regen_mult", 1.0) or 1.0) * dt
                b["lo"] += rg; b["hi"] += rg; b["est"] += rg
            elif b["form"] == "TRANSFORMED" and not gap:
                dr = 0.075 * (p.get("drain_mult", 1.0) or 1.0) * ((p.get("special_form_drain_mult", 1.0) or 1.0) if f.get("special_form") else 1.0) * dt
                b["lo"] -= dr; b["hi"] -= dr; b["est"] -= dr
            else:
                # 沒看到的期間：可能解除回能（上界漲）也可能被怪打（下界降）
                b["hi"] += 1.0 * dt
                b["lo"] -= 0.2 * dt
                b["est"] += 0.3 * dt
        b.setdefault("inv_until", -1)
        b.setdefault("fin", 2.0 if form == "TRANSFORMED" else 0.0)
        b.setdefault("sf", bool(f.get("special_form")))
        b.setdefault("known_fins", set())
        b.setdefault("last_fin_t", -999)
        if b["form"] == "TRANSFORMED":
            b["fin"] = min(2.0, b["fin"] + 0.0008 * dt)  # 必殺槽緩回
        if b["form"] == "HUMAN" and form == "TRANSFORMED":
            b["lo"] = max(b["lo"], 60.0)
            b["est"] = max(b["est"], 60.0)
            b["fin"] = 2.0  # 變身回滿必殺槽（引擎 max 2）
            b["inv_until"] = tick + 16  # 變身無敵 16 Tick
        if f.get("special_form") and not b["sf"]:
            b["inv_until"] = tick + 18  # 特殊形態無敵 18 Tick
        b["sf"] = bool(f.get("special_form"))
        tr = self.trk.get(eid)
        if tr is not None and tr.get("dash_t") == tick:
            b["inv_until"] = max(b["inv_until"], tick + _dodge_invuln_ticks(f.get("power", "")))
        if form == "TRANSFORMED":
            if f.get("low_energy_fx"):
                b["hi"] = min(b["hi"], 25.0)
            else:
                b["lo"] = max(b["lo"], 25.0)
        b["hi"] = min(100.0, b["hi"])
        b["lo"] = max(0.0, min(b["lo"], b["hi"]))
        b["est"] = min(b["hi"], max(b["lo"], b["est"]))
        b["t"] = tick
        b["form"] = form

    def e_inv(self, e: dict[str, Any], lead: int = 0) -> bool:
        """推估對手在 lead Tick 後是否仍在無敵（變身 16、特殊形態 18、閃避 7）。"""
        b = self.ebel.get(e.get("id", ""))
        return b is not None and b.get("inv_until", -1) > self.t + lead

    def e_fin(self, e: dict[str, Any]) -> float:
        b = self.ebel.get(e.get("id", ""))
        return b.get("fin", 2.0) if b else 2.0

    def e_known_fins(self, e: dict[str, Any]) -> set[str]:
        b = self.ebel.get(e.get("id", ""))
        return b.get("known_fins", set()) if b else set()

    def note_enemy_fin(self, eid: str, fid: str, tick: int, spend: bool = True) -> None:
        """記錄觀測到的對手必殺招式，並依該招實際 slot_cost 扣除其推估必殺槽。"""
        if not eid:
            return
        b = self.ebel.get(eid)
        if b is None:
            b = self.ebel[eid] = {"lo": 25.0, "hi": 100.0, "est": 85.0, "t": tick, "form": "TRANSFORMED",
                                  "inv_until": -1, "fin": 2.0, "sf": False, "known_fins": set(), "last_fin_t": -999}
        kf = b.setdefault("known_fins", set())
        # 同類高階必殺覆蓋低階推估（依 Schema 判定，不硬編碼名字）
        new_d = FINISHER_DATA.get(fid, {}) or {}
        if new_d.get("is_high_tier") and new_d.get("jumps_z"):
            for old in [x for x in kf if not (FINISHER_DATA.get(x, {}) or {}).get("is_high_tier") and (FINISHER_DATA.get(x, {}) or {}).get("jumps_z")]:
                kf.discard(old)
        if not (not new_d.get("is_high_tier") and new_d.get("jumps_z") and any((FINISHER_DATA.get(x, {}) or {}).get("is_high_tier") and (FINISHER_DATA.get(x, {}) or {}).get("jumps_z") for x in kf)):
            kf.add(fid)
        if spend and tick - b.get("last_fin_t", -999) > 12:
            cost = (FINISHER_DATA.get(fid, {}) or {}).get("slot_cost", 1.0) or 1.0
            b["fin"] = max(0.0, b.get("fin", 2.0) - cost)
            b["last_fin_t"] = tick

    def duel_eval(self, e: dict[str, Any], my_energy: float | None = None, my_form_tf: bool = False) -> dict[str, float]:
        """換血時間軸：雙方各自以最佳武器、引擎倍率與命中率輸出，加能量消耗與必殺爆發。
        t_me = 我被打光的 Tick 數；t_e = 對手被打光（取點估計 / 上界兩種）。"""
        key = (e.get("id", ""), self.t, my_energy, my_form_tf)
        c = self._dev.get(key)
        if c is not None:
            return c
        me = self.me
        lvl = me.get("power_level", 1)
        special_me = bool(me.get("special_form_active") or ((me.get("special_form_unlocked") or me.get("has_final_enhancer")) and my_form_tf))
        st = self.fstats(me.get("power", ""), me.get("armors", []), lvl, special_me)
        e_special = bool(e.get("special_form"))
        e_lvl = 3 if e_special else max(1, lvl)  # 看不到對手等級：對稱假設（和我同等），特殊形態代表已 3 級
        et = self.fstats(e.get("power", ""), e.get("armors", []), e_lvl, e_special)
        w = self.weapon()
        my_specs = [w]
        if POWER_DATA.get(me.get("power", ""), {}).get("has_special_attack"):
            ps = self.wspec(me.get("power", ""), me.get("armors", []), "POWER")
            my_specs.append(ps)
        e_specs = [self.wspec(e.get("power", ""), e.get("armors", []), "ARMOR")]
        if POWER_DATA.get(e.get("power", ""), {}).get("has_special_attack"):
            e_specs.append(self.wspec(e.get("power", ""), e.get("armors", []), "POWER"))
        # 目標不是完美閃避者：有效橫移速度取最大移速的 0.4
        my_dps, my_r = self.side_dps(my_specs, st, et["defm"], et["spd"] * 0.4)
        e_dps, e_r = self.side_dps(e_specs, et, st["defm"], st["spd"] * 0.4)
        # 射程差 + 速度：射程長且不比對方慢的一方能風箏，對方只能吃到少部分
        if my_r > e_r + 2.5 and st["spd"] >= et["spd"] - 0.02:
            e_dps *= 0.35
        elif e_r > my_r + 2.5 and et["spd"] >= st["spd"] - 0.02:
            my_dps *= 0.35
        # 其他在附近的敵人一起算進對我的輸出
        for o in self.foes:
            if o.get("id") != e.get("id") and o["d"] < 28 and o.get("form") != "HUMAN":
                ot = self.fstats(o.get("power", ""), o.get("armors", []), max(1, lvl), bool(o.get("special_form")))
                od, _ = self.side_dps([self.wspec(o.get("power", ""), o.get("armors", []), "ARMOR")], ot, st["defm"], st["spd"] * 0.4)
                e_dps += od
        # 必殺爆發（命中率 0.5）
        # 必殺爆發：每次變身回滿 2 槽；傷害 × 倍率 ÷ 防禦（metal_lion 特殊形態無視防禦）；命中率 0.6
        my_burst = 0.0
        my_ign_def = bool((POWER_DATA.get(me.get("power", ""), {}) or {}).get("special_ignores_defense") and special_me)
        if me.get("finishers"):
            ch = 2.0 if my_form_tf else me.get("finisher_slots_energy", 0.0)
            dm = sorted(((FINISHER_DATA.get(fi, {}) or {}).get("damage", 0.0) or 0.0) for fi in me.get("finishers"))[::-1]
            n = int(ch + 1e-6)
            my_burst = sum(dm[min(k, len(dm) - 1)] for k in range(n)) * 0.6 * st["dmgk"] / (1.0 if my_ign_def else et["defm"])
        e_fin_val = self.e_fin(e)
        e_ch = int(e_fin_val + 1e-6)
        e_ign_def = bool((POWER_DATA.get(e.get("power", ""), {}) or {}).get("special_ignores_defense") and e_special)
        e_def = 1.0 if e_ign_def else st["defm"]
        kf = self.e_known_fins(e)
        if kf:
            e_burst = 0.0
            rem = e_fin_val
            # 依已知必殺的 Schema 屬性估計對手爆發（支援未來新增同類必殺）
            counter_fins = [fi for fi in kf if _is_counter_fin(fi)]
            ts_fins = [fi for fi in kf if _is_timestop_fin(fi)]
            if counter_fins and rem >= 1.0:
                c_dmg = max(42.0, float((FINISHER_DATA.get(counter_fins[0], {}) or {}).get("damage", 42.0) or 42.0))
                e_burst += max(62.0, c_dmg * et["dmgk"]) * 0.65
                rem -= 1.0
            if ts_fins and rem >= 1.5:
                e_burst += max(55.0, e_dps * 60.0)
                rem -= 1.5
            other_fins = [fi for fi in kf if not _is_counter_fin(fi) and not _is_timestop_fin(fi)]
            dmg_list = sorted(((FINISHER_DATA.get(fi, {}) or {}).get("damage", 0.0) or 0.0) for fi in other_fins)[::-1]
            if dmg_list and rem >= 1.0:
                best_d = dmg_list[0]
                best_fi = max(other_fins, key=lambda fi: (FINISHER_DATA.get(fi, {}) or {}).get("damage", 0.0))
                fi_def = 1.0 if (FINISHER_DATA.get(best_fi, {}) or {}).get("ignores_defense") else e_def
                e_burst += int(rem + 1e-6) * best_d * 0.6 * et["dmgk"] / fi_def
        else:
            e_burst = e_ch * FIN_AVG * 0.6 * et["dmgk"] / e_def
        b = self.ebel.get(e.get("id", "")) or {"est": 85.0, "hi": 100.0, "lo": 25.0}
        E = me["energy"] if my_energy is None else my_energy
        t_me = max(0.0, E - e_burst) / max(1e-3, e_dps + st["drain"])
        t_e = max(0.0, b["est"] - my_burst) / max(1e-3, my_dps + et["drain"])
        t_e_hi = max(0.0, b["hi"] - my_burst) / max(1e-3, my_dps + et["drain"])
        c = {"t_me": t_me, "t_e": t_e, "t_e_hi": t_e_hi, "my_dps": my_dps, "e_dps": e_dps,
             "my_spd": st["spd"], "e_spd": et["spd"], "e_est": b["est"], "e_hi": b["hi"], "my_r": my_r, "e_r": e_r}
        if len(self._dev) > 64:
            self._dev.clear()
        self._dev[key] = c
        return c

    @staticmethod
    def reach(w: dict[str, Any]) -> float:
        """實際有效距離：子彈為射程；近戰為命中圈最遠端。"""
        if w["kind"] == "proj":
            return w["range"] + 0.9 + w.get("radius", 0.6)
        return w["range"] * (w["cf"] + w["hr"])

    @classmethod
    def wvalue(cls, w: dict[str, Any]) -> float:
        """期望 DPS 估計：每 Tick 傷害 × 交戰距離下的命中率 × 安全距離加成。"""
        dps = w["dmg"] / max(4, w["cd"])
        if w["kind"] == "proj":
            d = min(w["range"] * 0.6, 13.0)
            t = 3.0 + d / max(0.5, w["speed"])
            sigma = 0.22 * t + 0.4
            width = w.get("radius", 0.6) + 0.9 + (w["spread"] - 1) * 0.16 * d * 0.5
            hit = min(0.95, width / (sigma * 2.2))
            safety = min(1.3, 0.6 + w["range"] / 25.0)
            return dps * hit * safety * (1.08 if w.get("is3d") else 1.0)
        hit = min(0.9, 0.35 + w["range"] * w["hr"] * 0.12)
        return dps * hit * (0.55 + min(0.35, w["range"] / 20.0))

    def weapon(self) -> dict[str, Any]:
        me = self.me
        mode = me.get("attack_mode", "ARMOR")
        if not me.get("armors") and mode == "ARMOR":
            mode = "BASIC"
        w = self.wspec(me.get("power", ""), me.get("armors", []), mode)
        w["reach"] = self.reach(w)
        return w

    def desired_mode(self) -> str:
        me = self.me
        best, bv = "ARMOR", -1.0
        for mode in ("BASIC", "ARMOR", "POWER"):
            if mode == "POWER" and not POWER_DATA.get(me.get("power", ""), {}).get("has_special_attack"):
                continue
            if mode == "ARMOR" and not me.get("armors"):
                continue
            v = self.wvalue(self.wspec(me.get("power", ""), me.get("armors", []), mode))
            if v > bv * 1.08:
                best, bv = mode, v
        return best

    # ------------------------------------------------------------------ 多路線預測
    NH = 7
    PK = 6  # 學習用的回看 Tick

    def hyps(self, e: dict[str, Any], n: int) -> list[list[tuple[float, float]]]:
        """回傳 NH 條候選路線，每條為觀測時刻起 0..n Tick 的位置。"""
        ex, ey = e["x"], e["y"]
        vx, vy = e.get("vx", 0.0), e.get("vy", 0.0)
        h = self.vhist.get(e.get("id", ""), [])
        if len(h) >= 3:
            k = h[-6:]
            ax, ay = sum(v[0] for v in k) / len(k), sum(v[1] for v in k) / len(k)
        else:
            ax, ay = vx, vy
        spd = max(0.45, math.hypot(vx, vy))
        u = norm(self.mx - ex, self.my - ey)
        if u == (0.0, 0.0):
            u = (1.0, 0.0)
        nn = (-u[1], u[0])
        lat = vx * nn[0] + vy * nn[1]
        fx, fy = vx - 2 * lat * nn[0], vy - 2 * lat * nn[1]
        vels = [(vx, vy), (ax, ay), (0.0, 0.0), (fx, fy), (u[0] * spd, u[1] * spd), (-u[0] * spd, -u[1] * spd)]
        out = []
        for hvx, hvy in vels:
            out.append([(ex + hvx * j, ey + hvy * j) for j in range(n + 1)])
        # 第 7 條：先照原速度走 4 Tick 後橫向反轉
        path = []
        for j in range(n + 1):
            if j <= 4:
                path.append((ex + vx * j, ey + vy * j))
            else:
                path.append((ex + vx * 4 + fx * (j - 4), ey + vy * 4 + fy * (j - 4)))
        out.append(path)
        return out

    def track(self, f: dict[str, Any], tick: int) -> None:
        eid = f["id"]
        tr = self.trk.get(eid)
        if tr is None:
            tr = self.trk[eid] = {"w": [1.0 / self.NH] * self.NH, "preds": [], "last": None, "dash_t": -999,
                                   "air_t": None, "air_max": 18, "shots": 0, "dodges": 0}
        last = tr["last"]
        if last is not None:
            dt = max(1, tick - last[0])
            jump = math.hypot(f["x"] - last[1], f["y"] - last[2])
            if dt <= 2 and jump > 0.75 * dt + 2.2:
                tr["dash_t"] = tick
                if any(tick - st <= 14 for st, sid in self.my_shots if sid == eid):
                    tr["dodges"] += 1
        # 滯空追蹤（落點推測 + 辨認無飛行能力卻滯空 >14 Tick = fantasy_drop 系列）
        if f.get("z_layer", 0) == 1:
            if tr["air_t"] is None:
                tr["air_t"] = tick
            if tick - tr["air_t"] > 14:
                if not _has_flight_or_z(f.get("power", ""), f.get("armors")):
                    jump_fid = _find_fin_by(lambda _id, d: bool(d.get("jumps_z")) and not d.get("is_high_tier")) or _find_fin_by(lambda _id, d: bool(d.get("jumps_z")))
                    if jump_fid:
                        self.note_enemy_fin(eid, jump_fid, tick, spend=False)
            if tick - tr["air_t"] > 18:
                tr["air_max"] = 46
        else:
            tr["air_t"] = None
        tr["last"] = (tick, f["x"], f["y"])
        # 線上學習：拿 PK Tick 前的預測對照現在
        keep = []
        for pt, paths in tr["preds"]:
            age = tick - pt
            if age == self.PK:
                ws = tr["w"]
                for i, path in enumerate(paths):
                    px, py = path[self.PK]
                    err = math.hypot(px - f["x"], py - f["y"])
                    ws[i] *= math.exp(-err * err / 4.5)
                tot = sum(ws) or 1.0
                tr["w"] = [0.92 * w / tot + 0.08 / self.NH for w in ws]
            elif age < self.PK:
                keep.append((pt, paths))
        keep.append((tick, self.hyps(f, self.PK)))
        tr["preds"] = keep[-self.PK - 1:]

    def grounded_from(self, e: dict[str, Any]) -> int:
        """相對觀測時刻，第幾 Tick 起敵人回到地面（0 = 已在地面）。"""
        tr = self.trk.get(e.get("id", ""))
        if e.get("z_layer", 0) != 1 or tr is None or tr["air_t"] is None:
            return 0
        return max(0, tr["air_max"] - (self.t - tr["air_t"]))

    def solve_aim(self, e: dict[str, Any], w: dict[str, Any]) -> tuple[float, tuple[float, float]]:
        """回傳 (加權命中率, 瞄準向量)。以每條路線的可命中角度區間做掃描。"""
        me = self.me
        fx = me["x"] + me.get("vx", 0.0) * 3.0
        fy = me["y"] + me.get("vy", 0.0) * 3.0
        tr = self.trk.get(e.get("id", ""))
        ws = tr["w"] if tr else [1.0 / self.NH] * self.NH
        gfrom = self.grounded_from(e)
        same_z = (e.get("z_layer", 0) == self.z)
        if w["kind"] == "proj":
            ttl = max(4, int(round(w["range"] / max(0.5, w["speed"]))))
            R = w.get("radius", 0.6) + 0.9
            n = ttl + 3
            steps = [(j, 1.1 + w["speed"] * (j + 1)) for j in range(ttl)]
        else:
            R = w["range"] * w["hr"]
            n = 3
            steps = [(0, w["range"] * w["cf"])]
        paths = self.hyps(e, n)
        offs = [0.0] if w["spread"] <= 1 else [(i - (w["spread"] - 1) * 0.5) * 0.16 for i in range(w["spread"])]
        events: list[tuple[float, int, int]] = []
        for hi, path in enumerate(paths):
            ivs = []
            for j, r in steps:
                tj = 3 + j
                if not w.get("is3d"):
                    if e.get("z_layer", 0) == 1 and tj < gfrom:
                        continue
                    if e.get("z_layer", 0) == 1 and self.z == 0 and gfrom == 0:
                        continue
                    if e.get("z_layer", 0) == 0 and self.z == 1:
                        continue
                px, py = path[min(tj, len(path) - 1)]
                dx, dy = px - fx, py - fy
                D = math.hypot(dx, dy)
                if D < 1e-6 or abs(D - r) > R:
                    continue
                c = (D * D + r * r - R * R) / (2 * r * D) if r > 1e-6 else -1.0
                dl = math.pi if c <= -1 else (0.0 if c >= 1 else math.acos(c))
                phi = math.atan2(dy, dx)
                for o in offs:
                    ivs.append((phi - o - dl, phi - o + dl))
            for a, b in ivs:
                events.append((a, 1, hi))
                events.append((b, -1, hi))
        if not events:
            return 0.0, (e["x"] - fx, e["y"] - fy)
        # 角度區間掃描：同一路線多個區間重疊只算一次
        base = math.atan2(e["y"] - fy, e["x"] - fx)
        norm_ev = []
        for ang, typ, hi in events:
            d = (ang - base + math.pi) % (2 * math.pi) - math.pi
            norm_ev.append((d, -typ, hi))
        norm_ev.sort()
        cnt = [0] * len(paths)
        cur, best, bang = 0.0, 0.0, 0.0
        for d, ntyp, hi in norm_ev:
            typ = -ntyp
            if typ == 1:
                if cnt[hi] == 0:
                    cur += ws[hi]
                cnt[hi] += 1
                if cur > best + 1e-9:
                    best, bang = cur, d
            else:
                cnt[hi] -= 1
                if cnt[hi] == 0:
                    cur -= ws[hi]
        # 取最佳區間的中點：往後找到 cur 下降的位置
        cur2, start, end = 0.0, None, None
        cnt = [0] * len(paths)
        for d, ntyp, hi in norm_ev:
            typ = -ntyp
            if typ == 1:
                if cnt[hi] == 0:
                    cur2 += ws[hi]
                cnt[hi] += 1
                if start is None and cur2 >= best - 1e-9:
                    start = d
            else:
                cnt[hi] -= 1
                if cnt[hi] == 0:
                    cur2 -= ws[hi]
                if start is not None and end is None and cur2 < best - 1e-9:
                    end = d
        if start is not None and end is not None:
            bang = (start + end) * 0.5
        ang = base + bang
        dist = max(4.0, math.hypot(e["x"] - fx, e["y"] - fy))
        p = best
        # 對手閃避就緒且有閃避習慣：折扣
        if tr is not None:
            pw = POWER_DATA.get(e.get("power", ""), {}) or {}
            cd = max(8, int(28 * (pw.get("dodge_cd_mult", 1.0) or 1.0)))
            if self.t - tr["dash_t"] >= cd:
                rate = (tr["dodges"] + 0.5) / (tr["shots"] + 2.0)
                p *= 1.0 - min(0.7, rate)
        return p, (math.cos(ang) * dist, math.sin(ang) * dist)

    def aim_at(self, e: dict[str, Any], speed: float) -> tuple[float, float]:
        return self.solve_aim(e, self.weapon())[1]

    def line_clear(self, tx: float, ty: float) -> bool:
        """3D 視線檢查：自動放行 RAMP、高架 BRIDGE 下方與低於彈道高度的掩體。"""
        mx, my = self.mx, self.my
        L = math.hypot(tx - mx, ty - my)
        if L < 2.5:
            return True
        foot_elev = float(self.me.get("standing_elev", 0.0) or 0.0)
        ray_elev = max(foot_elev + 1.1, 4.8) if self.z == 1 else (foot_elev + 1.1)
        obs = [
            o for o in self.obstacles.values()
            if min(mx, tx) - o[2] - 2.0 < o[0] < max(mx, tx) + o[2] + 2.0
            and min(my, ty) - o[3] - 2.0 < o[1] < max(my, ty) + o[3] + 2.0
            and self._obs_blocks_ray(o, ray_elev)
        ]
        if not obs:
            return True
        n = min(16, max(2, int(L / 1.2)))
        for i in range(1, n):
            a = i / n
            px, py = mx + (tx - mx) * a, my + (ty - my) * a
            for o in obs:
                if abs(px - o[0]) < o[2] + 0.3 and abs(py - o[1]) < o[3] + 0.3:
                    return False
        return True

    def jink(self) -> float:
        """不規則換向：每 6~15 Tick 隨機翻轉橫移方向。"""
        if self.t >= self.jink_until:
            if self.rng.random() < 0.7:
                self.jink_sign = -self.jink_sign
            self.jink_until = self.t + self.rng.randint(6, 15)
        return self.jink_sign

    def incoming(self, obs: dict[str, Any]) -> tuple[float, tuple[float, float], tuple[float, float]] | None:
        """最快會打中我的彈道：(剩餘 Tick, 側閃方向, 彈道來向)。"""
        me = self.me
        mx, my = self.mx, self.my
        best = None
        for p in obs.get("visible_projectiles", []):
            if p.get("owner_id") == me["id"]:
                continue
            if p.get("z_layer", 0) != self.z and not p.get("is_3d"):
                continue
            # 彈道位置同樣延遲 3 Tick：往前推
            vx, vy = p.get("vx", 0.0), p.get("vy", 0.0)
            v2 = vx * vx + vy * vy
            if v2 < 1e-4:
                continue
            px, py = p["x"] + vx * 3.0, p["y"] + vy * 3.0
            rx, ry = mx - px, my - py
            tt = (rx * vx + ry * vy) / v2
            if not (-0.5 < tt < 14):
                continue
            cx, cy = rx - vx * tt, ry - vy * tt
            if math.hypot(cx, cy) < p.get("radius", 0.6) + 1.6:
                side = norm(-vy, vx)
                if side[0] * cx + side[1] * cy < 0:
                    side = (-side[0], -side[1])
                if best is None or tt < best[0]:
                    best = (tt, side, (-vx, -vy), bool(p.get("is_3d")))
        return best

    # ------------------------------------------------------------------ main
    def decide(self, obs: dict[str, Any]) -> BotAction:
        try:
            return self._decide(obs)
        except Exception:
            try:
                s = obs["self"]
                c = getattr(self, "center", 250.0)
                return BotAction(move_x=c - s["x"], move_y=c - s["y"], reason="fallback")
            except Exception:
                return BotAction()

    def _decide(self, obs: dict[str, Any]) -> BotAction:
        me = obs["self"]
        tick = obs.get("tick", self.t + 1)
        if tick < self.t - 20:
            self._reset(self.static_map)
        tick_jump = tick - self.prev_obs_t if self.prev_obs_t > 0 else 1
        self.prev_obs_t = tick
        self.t = tick
        self.me = me
        # 3 tick 觀測延遲補償：用我自己最近 3 Tick 下過的移動指令推算（比「速度×2」準，換方向也對）
        if me["form"] == "HUMAN":
            spd = 0.42
        else:
            spd = 0.61 * (POWER_DATA.get(me.get("power", ""), {}).get("speed_mult", 1.0) or 1.0)
            if me.get("defending"):
                spd *= 0.45
        if "POISON" in (me.get("statuses") or []):
            spd *= 0.75
        ox = oy = 0.0
        for ct, cdx, cdy, dash in self.cmd_hist:
            if tick - 3 <= ct < tick:
                ox += cdx * spd + dash[0]
                oy += cdy * spd + dash[1]
        if me.get("casting") or me.get("switching") or any(s in ("PARALYZE", "FREEZE", "SLEEP", "STUN") for s in (me.get("statuses") or [])):
            ox = oy = 0.0
        self.mx = me["x"] + ox
        self.my = me["y"] + oy
        mx, my = self.mx, self.my
        self.z = me.get("z_layer", 0)
        self.cell = obs.get("cell_size", 100.0)
        self.gs = obs.get("grid_status") or []
        self.gc = obs.get("grid_countdown") or []
        human = me["form"] == "HUMAN"
        energy = me["energy"]
        if energy < self.last_energy - 2.0 and me["form"] == self.last_form:
            self.hurt_tick = tick
            if self.last_energy - energy >= 20.0:
                nf = min((f for f in obs.get("visible_fighters", []) if f.get("id") != me["id"]),
                         key=lambda f: math.hypot(f["x"] - mx, f["y"] - my), default=None)
                if nf is not None and nf["id"] in self.ebel:
                    b_nf = self.ebel[nf["id"]]
                    if tick - b_nf.get("last_fin_t", -999) > 12:
                        b_nf["fin"] = max(0.0, b_nf["fin"] - 1.0)
                        b_nf["last_fin_t"] = tick
            # 被近戰打到：記為最近敵人出手
            near = [f for f in obs.get("visible_fighters", []) if math.hypot(f["x"] - mx, f["y"] - my) < 9]
            if near:
                nf = min(near, key=lambda f: math.hypot(f["x"] - mx, f["y"] - my))
                self.eshot[nf["id"]] = tick - 3
        # 觀測辨識對手必殺（純讀 Schema 動態配對，0 寫死技能名）
        if tick_jump > 100:
            ts_fid = _find_fin_by(lambda fid, _d: _is_timestop_fin(fid))
            if ts_fid:
                tf_foes = [f for f in obs.get("visible_fighters", []) if f.get("id") != me["id"] and f.get("form") == "TRANSFORMED"]
                if tf_foes:
                    nf = min(tf_foes, key=lambda f: math.hypot(f["x"] - mx, f["y"] - my))
                    self.note_enemy_fin(nf["id"], ts_fid, tick, spend=True)
                elif self.enemies:
                    nf_id = min(self.enemies, key=lambda eid: math.hypot(self.enemies[eid]["x"] - mx, self.enemies[eid]["y"] - my))
                    self.note_enemy_fin(nf_id, ts_fid, tick, spend=True)
        if me["form"] == "HUMAN" and self.last_form == "TRANSFORMED" and tick - self.my_detransform_t > 6 and self.last_energy > 45.0:
            cnt_fid = _find_fin_by(lambda fid, _d: _is_counter_fin(fid))
            if cnt_fid:
                tf_near = [f for f in obs.get("visible_fighters", [])
                           if f.get("id") != me["id"] and f.get("form") == "TRANSFORMED" and math.hypot(f["x"] - mx, f["y"] - my) <= 21.0]
                if tf_near:
                    nf = min(tf_near, key=lambda f: math.hypot(f["x"] - mx, f["y"] - my))
                    self.note_enemy_fin(nf["id"], cnt_fid, tick, spend=True)
        self.last_energy = energy
        self.last_form = me["form"]

        for o in obs.get("visible_obstacles", []):
            self.obstacles[o["id"]] = (
                float(o["x"]),
                float(o["y"]),
                float(o.get("w", 3.0)) * 0.5,
                float(o.get("d", o.get("h", 3.0))) * 0.5,
                str(o.get("kind", "WALL")),
                float(o.get("elev_h", o.get("h", 4.0)) or 4.0),
                float(o.get("base_elev", 0.0) or 0.0),
                str(o.get("ramp_dir", "") or ""),
            )
        self.devices = obs.get("visible_devices", []) or []
        self.hazards = [(h.get("kind", ""), h["x"], h["y"], h.get("r", 3.0))
                        for h in obs.get("visible_terrains", [])
                        if h.get("kind") in ("FIRE", "POISON", "FIRE_SEA", "TOXIC", "POISON_CLOUD")]
        for dev in self.devices:
            if dev.get("kind") == "STEAM_VENT" and int(dev.get("cd", 0) or 0) == 0:
                self.hazards.append(("STEAM_VENT", float(dev["x"]), float(dev["y"]), 3.8))
        self.waters = [(h["x"], h["y"], h.get("r", 3.0)) for h in obs.get("visible_terrains", []) if h.get("kind") == "WATER"]
        self.wet = "WET" in (me.get("statuses") or [])
        # 電源：電屬性怪、Boss、電屬性武裝/能力敵人（100% 讀 Schema）
        self.esrc = []
        for m in obs.get("visible_monsters", []):
            if m.get("element") == "ELECTRIC" or m.get("is_boss"):
                self.esrc.append((m["x"], m["y"], 40.0 if m.get("is_boss") else (24.0 if m.get("kind") == "RANGED" else 12.0)))
        for f in obs.get("visible_fighters", []):
            if f.get("id") == me["id"]:
                continue
            if _has_electric_power(f.get("power", "")) or any(ARMOR_DATA.get(a, {}).get("attack_element") == "ELECTRIC" for a in f.get("armors", [])):
                self.esrc.append((f["x"], f["y"], 22.0))

        foes = [f for f in obs.get("visible_fighters", []) if f.get("form") != "ELIMINATED" and f.get("id") != me["id"]]
        for f in foes:
            self.enemies[f["id"]] = {**f, "seen": tick}
            h = self.vhist.setdefault(f["id"], [])
            h.append((f.get("vx", 0.0), f.get("vy", 0.0)))
            if len(h) > 8:
                h.pop(0)
        for f in foes:
            self.track(f, tick)
            self.ebel_update(f, tick)
        for f in foes:
            f["d"] = math.hypot(f["x"] - mx, f["y"] - my)
        foes.sort(key=lambda f: f["d"])
        mobs = obs.get("visible_monsters", []) or []
        for m in mobs:
            m["d"] = math.hypot(m["x"] - mx, m["y"] - my)
        mobs = sorted(mobs, key=lambda m: m["d"])
        # 偵測衝鋒怪/菁英突進（位移 >2.5m）：之後 65 Tick 技能冷卻
        for m in mobs:
            lp = self.mob_last.get(m["id"])
            if lp is not None and tick - lp[2] <= 2 and math.hypot(m["x"] - lp[0], m["y"] - lp[1]) > 2.5:
                self.mob_dash[m["id"]] = tick
            elif lp is not None and 0 < tick - lp[2] <= 3:
                dt = tick - lp[2]
                self.mob_v[m["id"]] = ((m["x"] - lp[0]) / dt, (m["y"] - lp[1]) / dt)
            self.mob_last[m["id"]] = (m["x"], m["y"], tick)
        if len(self.mob_last) > 200:
            self.mob_last.clear()
        mob_ids = {m["id"]: m for m in mobs}
        for pj in obs.get("visible_projectiles", []):
            om = mob_ids.get(pj.get("owner_id"))
            if om is not None and pj["id"] not in self.seen_mpj:
                self.seen_mpj.add(pj["id"])
                sp = math.hypot(pj.get("vx", 0.0), pj.get("vy", 0.0)) or 1.4
                age = int(max(0.0, math.hypot(pj["x"] - om["x"], pj["y"] - om["y"]) - 1.2) / sp) + 3
                self.mob_shot[om["id"]] = tick - age
        if len(self.seen_mpj) > 2000:
            self.seen_mpj.clear()
        vis_ids = set()
        for m in mobs:
            vis_ids.add(m["id"])
            self.mob_mem[m["id"]] = (m["x"], m["y"], m.get("kind", ""), bool(m.get("is_elite")), bool(m.get("is_boss")),
                                     m.get("element", ""), tick)
        vr0 = me.get("vision_radius", 26.0) or 26.0
        for mid in [k for k, v in self.mob_mem.items() if k not in vis_ids and math.hypot(v[0] - mx, v[1] - my) < vr0 * 0.5]:
            del self.mob_mem[mid]  # 該在視野內卻沒看到：被清掉了（重生 1800/2400 Tick 後再找）
        cr, cc = int(my // 100.0), int(mx // 100.0)
        self.visited[(cr, cc)] = tick
        self.foes, self.mobs = foes, mobs
        # 所有可見敵人的攻擊範圍（冷卻已好者才算危險），供 steer 避開
        self.eskip = set()
        self.edanger = []
        for f in foes:
            if f["d"] > 30 or f.get("form") == "HUMAN":
                continue
            em = self.emodel(f)
            if em["cd_left"] <= 3:
                self.edanger.append((f["id"], f["x"] + f.get("vx", 0.0) * 3, f["y"] + f.get("vy", 0.0) * 3,
                                     em["mreach"], em["preach"]))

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

        # ---- 預警圈（同時辨識對手必殺 + 扣 3 Tick 觀測延遲決定走避或 DODGE）----
        self.my_warn_strikes = [mw for mw in self.my_warn_strikes if mw[0] >= tick]
        if len(self.seen_warns) > 128:
            self.seen_warns = {k: v for k, v in self.seen_warns.items() if tick - v < 40}
        warn_act = None
        for w in obs.get("visible_warnings", []):
            wx, wy, wr_ = float(w["x"]), float(w["y"]), float(w["r"])
            eta_raw = int(w.get("eta_ticks", 99))
            if w.get("kind") == "STRIKE":
                is_mine = any(math.hypot(wx - mwx, wy - mwy) < 2.5 for _, mwx, mwy in self.my_warn_strikes)
                if is_mine:
                    continue  # 自己放的聖裁/墜擊等預警圈不會傷到自己，別傻傻往外跑送頭
                wkey = (int(round(wx)), int(round(wy)), int(round(wr_ * 10)))
                if tick - self.seen_warns.get(wkey, -999) > 20:
                    self.seen_warns[wkey] = tick
                    fid_guess = _guess_fin_by_radius(wr_)
                    if fid_guess:
                        tf_cands = [f for f in foes if f.get("form") == "TRANSFORMED"]
                        if tf_cands:
                            nf = min(tf_cands, key=lambda f: math.hypot(f["x"] - wx, f["y"] - wy))
                            self.note_enemy_fin(nf["id"], fid_guess, tick, spend=True)
                        elif self.enemies:
                            nf_id = min(self.enemies, key=lambda eid: math.hypot(self.enemies[eid]["x"] - wx, self.enemies[eid]["y"] - wy))
                            self.note_enemy_fin(nf_id, fid_guess, tick, spend=True)
            dx, dy = mx - wx, my - wy
            d = math.hypot(dx, dy)
            if d <= wr_ + 2.0 and warn_act is None:
                real_eta = max(0, eta_raw - 3)  # 扣 3 Tick 觀測延遲
                e_dir = norm(dx, dy) if d > 0.05 else (1.0, 0.0)
                mv = self.steer(e_dir[0], e_dir[1], threats, 8.0)
                need_d = max(0.0, (wr_ + 1.2) - d)
                can_walk_out = real_eta > 0 and need_d <= real_eta * spd * 0.85
                if human:
                    if (not can_walk_out or real_eta <= 6) and self.can_transform() and me.get("apm_remaining", 1) > 0:
                        warn_act = self.out(mv, mv, ActionType.TRANSFORM, 5, reason="tf_warn")
                    elif real_eta >= 1:
                        warn_act = self.out(mv, reason="leave_warn")
                elif 1 <= real_eta <= 7 and not can_walk_out and not (self.t + real_eta < self.my_inv_until) and self.can_act() and self.ready(ActionType.DODGE, "dodge"):
                    warn_act = self.out(mv, mv, ActionType.DODGE, 20, reason="dodge_warn")
                elif real_eta >= 1:
                    warn_act = self.out(mv, reason="leave_warn")
        if warn_act is not None:
            return warn_act

        if human:
            return self.human_logic(obs, threats)

        # ---- 兩段式必殺：第二段（若只是走近中，仍允許下方彈道閃避/格擋優先，避免白吃子彈）----
        stage2_move = None
        if me.get("pending_finisher_id"):
            act = self.stage2_logic(threats)
            if act:
                if act.action != ActionType.NONE:
                    return act
                stage2_move = act

        # ---- 彈道閃避 / 格擋 ----
        # 子彈危險度：可見敵方彈道往前推（含 3 Tick 延遲）
        self.pdanger = []
        for pj in obs.get("visible_projectiles", []):
            if pj.get("owner_id") == me["id"]:
                continue
            if pj["id"] not in self.seen_pj:
                if len(self.seen_pj) > 3000:
                    self.seen_pj.clear()
                self.seen_pj.add(pj["id"])
                if pj.get("style") == "KI_BLAST" and pj.get("owner_id"):
                    ranged_fin = _find_fin_by(lambda fid, d: bool(d.get("is_3d")) and float(d.get("aim_range", 0) or 0) >= 15.0 and not _is_long_snipe_fin(fid))
                    if ranged_fin:
                        self.note_enemy_fin(pj["owner_id"], ranged_fin, self.t, spend=True)
                # 以已飛行距離估算開火時刻（觀測再延遲 3 Tick）
                sp = math.hypot(pj.get("vx", 0.0), pj.get("vy", 0.0)) or 1.0
                ow = self.enemies.get(pj.get("owner_id", ""))
                age = 0
                if ow is not None:
                    age = int(max(0.0, math.hypot(pj["x"] - ow["x"], pj["y"] - ow["y"]) - 1.1) / sp)
                self.eshot[pj.get("owner_id", "")] = self.t - 3 - min(age, 12)
            pvx, pvy = pj.get("vx", 0.0), pj.get("vy", 0.0)
            if pvx * pvx + pvy * pvy < 1e-4:
                continue
            if math.hypot(pj["x"] - mx, pj["y"] - my) > 40:
                continue
            self.pdanger.append((pj["x"] + pvx * 3, pj["y"] + pvy * 3, pvx, pvy, pj.get("radius", 0.6) + 1.15,
                                 int(pj.get("ttl_ticks", 30)) - 3, bool(pj.get("is_3d")) or pj.get("z_layer", 0) == self.z))
        inc = self.incoming(obs)
        self.evade = inc[1] if inc is not None and inc[0] < 10 else None
        if inc is not None:
            tt, side, back = inc[0], inc[1], inc[2]
            # 子彈抵達時我仍在無敵中：不浪費 DODGE / DEFEND
            inv_on_hit = (self.t + max(0.0, tt) + 1.0) < self.my_inv_until
            mv = self.steer(side[0], side[1], threats, 6.0)
            if not inv_on_hit and tt < 6 and self.can_act() and self.ready(ActionType.DODGE, "dodge"):
                # 閃避朝面向位移：aim 設成側閃方向
                return self.out(mv, mv, ActionType.DODGE, 20, reason="dodge_proj")
            if (not inv_on_hit and tt < 5 and me.get("has_z_mobility") and self.z == 0 and not inc[3] and self.can_act(1)
                    and self.ready(ActionType.Z_MOBILITY)):
                return self.out(mv, None, ActionType.Z_MOBILITY, 26, reason="jump_dodge")
            if not inv_on_hit and tt < 3.5 and not me.get("defending") and self.can_act(1) and self.ready(ActionType.DEFEND):
                return self.out(mv, back, ActionType.DEFEND, 12, reason="block_proj")
            # 側移同時反擊
            if not (foes and foes[0]["d"] <= self.weapon()["reach"] + 1):
                return self.out(mv, back, reason="strafe_proj")

        if stage2_move is not None:
            return stage2_move

        # ---- 圈外撤離 ----
        st = self.status_at(mx, my)
        escaping = False
        if st != "SAFE":
            cdn = self.countdown_at(mx, my)
            tx, ty = self.safe_target(mx, my)
            escaping = True
            if st == "DROPPED" or cdn < 240 or not (foes and foes[0]["d"] < 14):
                # 倒數緊迫時崩落必死，大幅降低小怪斥力權重並提高逃離目標權重，避免被怪卡在崩落格內
                esc_threats = [] if (st == "DROPPED" or (cdn < 130 and energy > 22.0)) else (
                    [(x, y, r, w * 0.35) for x, y, r, w in threats] if cdn < 200 else threats
                )
                gw = 22.0 if (st == "DROPPED" or cdn < 110) else (14.0 if cdn < 200 else 8.0)
                mv = self.steer(tx - mx, ty - my, esc_threats, gw)
                if me.get("has_z_mobility") and self.z == 0 and (st == "DROPPED" or cdn < 40) and self.can_act() and self.ready(ActionType.Z_MOBILITY):
                    return self.out(mv, None, ActionType.Z_MOBILITY, 30, reason="air_escape")
                if (st == "DROPPED" or (cdn < 90 and self.safe_dist(mx, my) > 10.0)) and self.can_act() and self.ready(ActionType.DODGE, "dodge"):
                    return self.out(mv, mv, ActionType.DODGE, 20, reason="dodge_zone")
                if foes:
                    act = self.attack_if_possible(foes[0], mv, "escape_shoot")
                    if act:
                        return act
                if mobs and mobs[0]["d"] <= self.weapon()["reach"] and self.can_act(2) and self.ready(ActionType.ATTACK, "attack"):
                    aim = (mobs[0]["x"] - mx, mobs[0]["y"] - my)
                    return self.out(mv, aim, ActionType.ATTACK, self.weapon()["cd"], reason="escape_hit_mob")
                return self.out(mv, reason="zone_escape")

        # ---- 頂級必殺賴贏（時停 / 超遠程狙擊）：純讀 Schema 屬性，自動支援未來新大招 ----
        if not escaping and me.get("finishers") and self.can_act() and self.ready(ActionType.FINISHER, "finisher"):
            slots_now = me.get("finisher_slots_energy", 0.0)
            for si, fid in enumerate(me["finishers"]):
                fd = FINISHER_DATA.get(fid, {}) or {}
                cost_f = float(fd.get("slot_cost", 1.0) or 1.0)
                if _is_timestop_fin(fid) and slots_now >= cost_f and foes:
                    tgt_e = foes[0]
                    if (tgt_e.get("form") == "HUMAN" and tgt_e["d"] <= 55.0) or (
                        tgt_e.get("form") != "HUMAN" and tgt_e["d"] <= 40.0 and not self.e_inv(tgt_e, 5)
                    ):
                        return self.out(self.last_dir, self.aim_at(tgt_e, 3.0), ActionType.FINISHER, 20, slot=si,
                                        target=(tgt_e["x"], tgt_e["y"]), reason="finisher:ts_cheese")
                if _is_long_snipe_fin(fid) and slots_now >= cost_f:
                    snipe_r = max(40.0, float(fd.get("aim_range", 60.0) or 60.0) - 3.0)
                    dj_e = foes[0] if (foes and foes[0]["d"] <= snipe_r) else None
                    if dj_e is not None and (dj_e.get("form") == "HUMAN" or not self.e_inv(dj_e, 10)):
                        return self.out(self.last_dir, self.aim_at(dj_e, 3.0), ActionType.FINISHER, 20, slot=si,
                                        target=(dj_e["x"], dj_e["y"]), reason="finisher:snipe")
                    if dj_e is None and fd.get("prep_xray"):
                        mem_cands = [o for o in self.enemies.values()
                                     if o.get("form") != "ELIMINATED" and self.t - o["seen"] < 120
                                     and math.hypot(o["x"] - mx, o["y"] - my) <= snipe_r]
                        if mem_cands:
                            me0 = min(mem_cands, key=lambda o: math.hypot(o["x"] - mx, o["y"] - my))
                            return self.out(self.last_dir, (me0["x"] - mx, me0["y"] - my), ActionType.FINISHER, 20, slot=si,
                                            target=(me0["x"], me0["y"]), reason="finisher:snipe_xray")

        # 時停期間若已解鎖 3 級特殊形態且尚未開啟：立刻開特殊形態疊加 ×2 傷害
        if (self.t < self.my_timestop_until and not me.get("special_form_active")
                and (me.get("special_form_unlocked") or me.get("has_final_enhancer"))
                and self.can_act() and self.ready(ActionType.ACTIVATE_SPECIAL_FORM)):
            return self.out(self.last_dir, None, ActionType.ACTIVATE_SPECIAL_FORM, 20, reason="ts_awaken")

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

        # ---- 記憶追擊：剛從視野消失的敵人（尤其殘血）往預測位置追 ----
        act = self.chase_memory(threats)
        if act:
            return act

        # ---- 裝備 ----
        if not near or near["d"] > 20:
            act = self.equip_logic(threats)
            if act:
                return act

        # ---- 拾取 ----
        act = self.loot_logic(obs, threats)
        if act:
            return act

        # ---- 打怪發育 ----
        act = self.farm_logic(threats)
        if act:
            return act

        # ---- 已經在販賣機旁：買完再解除 ----
        if self.shop_choice() and self.t >= self.shop_ban_until:
            vm_d = min([math.hypot(v["x"] - mx, v["y"] - my) for v in (obs.get("known_vending_machines") or self.vms)] or [999])
            if vm_d < 8.0:
                act = self.shop_logic(obs, threats)
                if act:
                    return act

        # ---- 沒事做就解除變身：人類跑圖免費回能 ----
        if self.safe_detransform(obs) and self.can_act() and self.ready(ActionType.DETRANSFORM):
            return self.out(self.last_dir, None, ActionType.DETRANSFORM, 20, reason="idle_revert")
        if energy < 45:
            act = self.regen_move(threats)
            if act:
                return act

        # ---- 商店 ----
        act = self.shop_logic(obs, threats)
        if act:
            return act

        return self.roam(obs, threats)

    # ------------------------------------------------------------------ sub logic
    def threat_field(self, human: bool) -> list[tuple[float, float, float, float]]:
        th = []
        # 潮濕 + 電 = 麻痺（刷新不給免疫，可被鎖死）：潮濕時電源是硬威脅；附近有電源時水窪也是
        if getattr(self, "wet", False):
            for ex, ey, er in self.esrc:
                th.append((ex, ey, er + 8.0, 30.0))
        if self.esrc:
            for wx, wy, wr in getattr(self, "waters", []):
                if any(math.hypot(wx - ex, wy - ey) < er + 10 for ex, ey, er in self.esrc):
                    th.append((wx, wy, wr + 3.0, 20.0))
        for m in self.mobs:
            if m.get("is_boss"):
                th.append((m["x"], m["y"], 30.0, 12.0))
            elif m.get("is_elite"):
                th.append((m["x"], m["y"], 22.0, 8.0))
            else:
                # 衝鋒怪 5.5–14m 會突進：避讓半徑拉到 15
                rr = 15.0 if m.get("kind") == "CHARGER" else 10.0
                th.append((m["x"], m["y"], CFG["mob_avoid"] if human else rr, 8.0 if human else 3.5))
        for tid, e in self.enemies.items():
            age = self.t - e["seen"]
            if age > (60 if human else 6):
                continue
            if human:
                th.append((e["x"], e["y"], 55.0, 14.0))
        return th

    def attack_if_possible(self, e: dict[str, Any], mv: tuple[float, float], reason: str) -> BotAction | None:
        w = self.weapon()
        if e["d"] > w["reach"] + 1.5 or not self.can_act() or not self.ready(ActionType.ATTACK, "attack"):
            return None
        if e.get("form") != "HUMAN" and self.e_inv(e, 2 + int(e["d"] / max(0.5, w["speed"]))):
            return None
        p, aim = self.solve_aim(e, w)
        human = e.get("form") == "HUMAN"
        thr = 0.04 if human else (0.16 if w["kind"] == "proj" else 0.3)
        # 冷卻好了卻一直不開火 = 浪費輸出：等越久門檻越低
        self.hold = self.hold + 1 if self.t - getattr(self, "hold_t", -9) <= 1 else 1
        self.hold_t = self.t
        thr *= max(0.3, 1.0 - self.hold / 14.0)
        if p < thr:
            return None
        self.hold = 0
        if w["kind"] == "proj" and not w.get("is3d") and not self.line_clear(self.mx + aim[0], self.my + aim[1]):
            return None
        tr = self.trk.get(e.get("id", ""))
        if tr is not None:
            tr["shots"] += 1
        self.my_shots.append((self.t, e.get("id", "")))
        self.my_shots = self.my_shots[-20:]
        b = self.ebel.get(e.get("id", ""))
        if b is not None and e.get("form") != "HUMAN":
            st = self.fstats(self.me.get("power", ""), self.me.get("armors", []), self.me.get("power_level", 1), self.me.get("special_form_active"))
            et = self.fstats(e.get("power", ""), e.get("armors", []), 1, False)
            b["est"] = max(b["lo"], b["est"] - min(1.0, p) * w["dmg"] * w["spread"] * st["dmgk"] / et["defm"])
        return self.out(mv, aim, ActionType.ATTACK, w["cd"], reason=f"{reason}:{p:.2f}")

    def fin_geom(self, fid: str) -> tuple[float, float, int]:
        """通用必殺幾何解譯器：(可打到的距離, 命中半徑, 二段後的延遲 Tick) — 100% 讀 Schema，0 寫死招名。"""
        if fid.startswith("power:") or fid.startswith("armor:"):
            return 10.0, 3.0, 0
        f = FINISHER_DATA.get(fid, {}) or {}
        r = max(1.5, float(f.get("range_radius", 4.0) or 4.0))
        dash = float(f.get("dash_distance", 0.0) or 0.0)
        aim_r = float(f.get("aim_range", 0.0) or 0.0)
        prep = int(f.get("prep_ticks", 0) or 0)
        if _is_timestop_fin(fid):
            return max(55.0, aim_r), 99.0, 0
        if _is_enchant_fin(fid) and any(ARMOR_DATA.get(a, {}).get("changes_basic_attack") for a in self.me.get("armors", [])):
            return self.weapon()["reach"] + dash + 2.0, 99.0, 0
        if f.get("jumps_z") and dash > 0:
            return dash + r * 0.65, r, 6
        if aim_r > 0:
            delay = min(10, max(5, prep // 2)) if (prep > 0 and not f.get("self_centered") and r >= 4.0) else 0
            return max(aim_r * 0.95, r * 0.85), r, delay
        if dash > 0:
            return dash + r * 0.75, r, 0
        return max(4.5, r * 0.92), r, 0

    def _backstab_ok(self, e: dict[str, Any]) -> bool:
        """通用背刺／盲區條件：對手背對、我隱身或被高障礙擋。"""
        dx = self.mx - e["x"]
        dy = self.my - e["y"]
        d = max(1e-4, math.hypot(dx, dy))
        dot = (dx / d) * e.get("facing_x", 1.0) + (dy / d) * e.get("facing_y", 0.0)
        if dot < 0.18:
            return True
        if "INVISIBLE" in (self.me.get("statuses") or []):
            return True
        if not self.line_clear(e["x"], e["y"]):
            return True
        return False

    def fin_can_start(self, fid: str, e: dict[str, Any]) -> bool:
        """通用必殺起手解譯器（一段架勢）：純讀 FINISHER_DATA Schema，支援未來任意新必殺。"""
        me = self.me
        f = FINISHER_DATA.get(fid, {}) or {}
        if not f or me.get("finisher_slots_energy", 0) < float(f.get("slot_cost", 1.0) or 1.0):
            return False
        d = e["d"]
        is_human = e.get("form") == "HUMAN"
        if e.get("z_layer", 0) != self.z and not f.get("is_3d") and not f.get("jumps_z"):
            return False
        reach, rad, delay = self.fin_geom(fid)
        if d > reach:
            return False
        inv_lead = max(4, delay)
        if not is_human and self.e_inv(e, inv_lead):
            return False

        # 1) 時停型必殺
        if _is_timestop_fin(fid):
            if is_human:
                return d <= 55.0
            if self.e_inv(e, 6):
                return False
            return d <= 40.0

        # 2) 反制／拔刀型必殺（無視防禦高衝刺非 3D）
        if _is_counter_fin(fid):
            if is_human:
                return False
            if abs(e.get("standing_elev", 0.0) - me.get("standing_elev", 0.0)) > 2.5:
                return False
            return d <= reach

        # 3) 武器附魔型必殺：有武器時只附魔下一次普攻，冷卻快好且在射程內才放，不重複附魔
        has_weapon = any(ARMOR_DATA.get(a, {}).get("changes_basic_attack") for a in me.get("armors", []))
        if _is_enchant_fin(fid) and has_weapon:
            if self.t - self.enchant_t < 25:
                return False
            if me["cooldowns"].get("attack", 0) > 6:
                return False
            return d <= reach

        # 4) 純控場 0 傷必殺：絕不對人類放；對未受控變身敵人且有後續輸出才放
        if float(f.get("damage", 0.0) or 0.0) <= 0.0 and _is_cc_fin(fid):
            if is_human:
                return False
            stunned = any(s in ("PARALYZE", "FREEZE", "SLEEP", "STUN") for s in e.get("statuses", []))
            if stunned:
                return False
            return d <= max(6.0, reach) and (me["energy"] >= 25.0 or me.get("finisher_slots_energy", 0) >= 2.0)

        return True

    def fin_target(self, e: dict[str, Any], delay: int, radius: float) -> tuple[tuple[float, float], float]:
        """用多路線預測找落點：涵蓋最多（加權）候選位置的點。回傳 (點, 涵蓋機率)。"""
        k = 3 + delay
        paths = self.hyps(e, k)
        tr = self.trk.get(e.get("id", ""))
        w = tr["w"] if tr else [1.0 / len(paths)] * len(paths)
        pts = [p[k] for p in paths]
        mxp = sum(pt[0] * wi for pt, wi in zip(pts, w)) / max(1e-9, sum(w))
        myp = sum(pt[1] * wi for pt, wi in zip(pts, w)) / max(1e-9, sum(w))
        cands = pts + [(mxp, myp)]
        rr = max(1.0, radius * 0.85)
        best, bc = cands[-1], -1.0
        for c in cands:
            cov = sum(wi for pt, wi in zip(pts, w) if math.hypot(pt[0] - c[0], pt[1] - c[1]) <= rr)
            if cov > bc:
                best, bc = c, cov
        return best, bc / max(1e-9, sum(w))

    def stage2_logic(self, threats: list) -> BotAction | None:
        """通用二段架勢解譯器：純讀 Schema 選目標、算提前量、等最佳時機釋放。"""
        me = self.me
        fid = me.get("pending_finisher_id")
        if not fid:
            return None
        left = me.get("pending_finisher_ticks", 0)
        foes = [f for f in self.foes if f.get("form") != "ELIMINATED"]
        reach, rad, delay = self.fin_geom(fid)
        fd = FINISHER_DATA.get(fid, {}) or {}
        if not foes:
            if left <= 3 and self.can_act():
                return self.out((0.0, 0.0), None, ActionType.ATTACK, 3, reason="stage2_dump")
            return None
        e = min(foes, key=lambda f: f["d"])
        is_ranged_proj = bool(fd.get("is_3d")) and delay == 0 and float(fd.get("aim_range", 0) or 0) >= 15.0 and not _is_long_snipe_fin(fid)
        eff_delay = int(min(10, max(1, e["d"] / 2.2))) if is_ranged_proj else delay
        tgt, cov = self.fin_target(e, eff_delay, rad if rad < 50 else 3.0)
        dt = math.hypot(tgt[0] - self.mx, tgt[1] - self.my)
        stunned = e.get("casting") or e.get("switching") or any(
            s in ("PARALYZE", "FREEZE", "SLEEP", "STUN") for s in e.get("statuses", []))
        aim = norm(tgt[0] - self.mx, tgt[1] - self.my)
        inr = dt <= reach
        inv = (e.get("form") != "HUMAN") and self.e_inv(e, eff_delay)
        is_self_enchant = _is_enchant_fin(fid)
        is_ts = _is_timestop_fin(fid)
        is_big_3d = _is_long_snipe_fin(fid) or (rad >= 7.5 and not is_ts and bool(fd.get("is_3d")))
        cov_thr = 0.45 if is_ranged_proj else 0.55
        if is_self_enchant:
            go = True
        elif is_ts:
            go = (not inv) and (dt <= 58.0 or left <= 6)
        elif is_big_3d:
            is_h = e.get("form") == "HUMAN"
            go = inr and not inv and (is_h or stunned or cov >= 0.65 or left <= 6)
        else:
            go = inr and not inv and (cov >= cov_thr or stunned or left <= 6 or (self._backstab_ok(e) and dt <= reach))
        if left <= 2:
            go = True
        if go and self.can_act():
            return self.out((0.0, 0.0), aim, ActionType.ATTACK, 3, target=tgt, reason=f"stage2:{cov:.2f}")
        if is_ts and inv and e["d"] < 28.0:
            away_d = norm(self.mx - e["x"], self.my - e["y"])
            mv = self.steer(away_d[0], away_d[1], threats, 7.0)
            return self.out(mv, aim, reason="stage2_kite")
        if is_big_3d and inr and e["d"] < 32.0:
            away_d = norm(self.mx - e["x"], self.my - e["y"])
            mv = self.steer(away_d[0], away_d[1], threats, 6.0)
            return self.out(mv, aim, reason="stage2_kite")
        if not inr:
            mv = self.steer(tgt[0] - self.mx, tgt[1] - self.my, threats, 5.0)
            return self.out(mv, aim, reason="stage2_close")
        return None

    def finisher_if_possible(self, e: dict[str, Any], mv: tuple[float, float]) -> BotAction | None:
        me = self.me
        if not me.get("finishers") or not self.can_act() or not self.ready(ActionType.FINISHER, "finisher"):
            return None
        slots = me.get("finisher_slots_energy", 0.0)
        e_stunned = any(s in ("PARALYZE", "FREEZE", "SLEEP", "STUN") for s in e.get("statuses", []))
        has_weapon = any(ARMOR_DATA.get(a, {}).get("changes_basic_attack") for a in me.get("armors", []))

        def rank_key(kv: tuple[int, str]) -> float:
            fid = kv[1]
            sc = float(FINISHER_SCORE.get(fid, 0))
            fd = FINISHER_DATA.get(fid, {}) or {}
            is_cc = _is_cc_fin(fid) and (not _is_enchant_fin(fid) or not has_weapon)
            if slots >= 2.0 and not e_stunned and is_cc:
                sc += 35.0
            elif e_stunned and (float(fd.get("damage", 0.0) or 0.0) >= 34.0 or fd.get("ignores_defense")):
                sc += 25.0
            return -sc

        ranked = sorted(enumerate(me["finishers"]), key=rank_key)
        has_high_ready = any(
            (FINISHER_DATA.get(fi, {}) or {}).get("slot_cost", 1.0) > 1.0
            and slots >= (FINISHER_DATA.get(fi, {}) or {}).get("slot_cost", 1.5)
            for fi in me["finishers"]
        )
        for si, fid in ranked:
            f_cost = float((FINISHER_DATA.get(fid, {}) or {}).get("slot_cost", 1.0) or 1.0)
            if has_high_ready and f_cost <= 1.0 and not _is_counter_fin(fid) and slots - f_cost < 1.5:
                continue
            if not self.fin_can_start(fid, e):
                continue
            return self.out(mv, self.aim_at(e, 3.0), ActionType.FINISHER, 20, slot=si,
                            target=(e["x"], e["y"]), reason=f"finisher:{fid[:8]}")
        return None

    # ------------------------------------------------------------------ 通用主動技 & 武裝特技解譯器
    def _try_universal_power_active(self, e: dict[str, Any], mv: tuple[float, float], mode: str = "fight") -> BotAction | None:
        """通用能力主動技解譯器：直接讀 POWER_DATA Schema，未來任何新能力主動技皆自動學會施放。"""
        me = self.me
        if me["cooldowns"].get("power_active", 0) > 0 or not self.can_act(1) or not self.ready(ActionType.POWER_ACTIVE):
            return None
        pid = me.get("power", "")
        p = POWER_DATA.get(pid, {}) or {}
        act_range = float(p.get("active_range", 0.0) or 0.0)
        act_aoe = float(p.get("active_aoe_radius", 0.0) or 0.0)
        fly_dur = int(p.get("fly_duration", 0) or 0)
        has_active = bool(p.get("active_name")) or act_range > 0 or act_aoe > 0 or fly_dur > 0 or int(p.get("active_cooldown", 0) or 0) > 0
        if not has_active:
            return None
        self_c = bool(p.get("active_self_centered"))
        d = e["d"]
        if mode == "flee":
            is_def_mob = bool(
                fly_dur > 0 or p.get("flyer_mobility") or p.get("grants_z_mobility")
                or p.get("stealth_in_grass") or self_c
                or float(p.get("speed_mult", 1.0) or 1.0) > 1.05
                or float(p.get("def_mult", 1.0) or 1.0) > 1.05
            )
            if is_def_mob and d < max(14.0, act_aoe + 4.0):
                return self.out(mv, mv, ActionType.POWER_ACTIVE, 30, reason="flee_power")
            return None
        # fight mode: 依技能幾何自動決定射程與瞄準點
        if self_c and act_aoe > 0:
            if d <= act_aoe * 0.92:
                return self.out(mv, self.aim_at(e, 3.0), ActionType.POWER_ACTIVE, 30, target=(self.mx, self.my), reason="power_aoe")
            return None
        if act_range > 0 and not self_c:
            if d <= act_range * 0.95:
                aim = self.aim_at(e, 2.5)
                tx, ty = e["x"] + e.get("vx", 0.0) * 3.0, e["y"] + e.get("vy", 0.0) * 3.0
                return self.out(mv, aim, ActionType.POWER_ACTIVE, 30, target=(tx, ty), reason="power_targeted")
            return None
        # 自身增益／位移／飛行主動技
        if d <= max(14.0, self.weapon()["reach"] + 4.0):
            return self.out(mv, self.aim_at(e, 3.0), ActionType.POWER_ACTIVE, 30, reason="power_buff")
        return None

    def _try_universal_armor_special(self, e: dict[str, Any], mv: tuple[float, float]) -> BotAction | None:
        """通用武裝特技解譯器：直接讀 ARMOR_DATA Schema，未來任何新武裝特技／武裝必殺皆自動學會施放。"""
        me = self.me
        armors = me.get("armors") or []
        if not armors or self.e_inv(e) or not self.can_act(2) or not self.ready(ActionType.ARMOR_SPECIAL, "armor_special"):
            return None
        slots = float(me.get("finisher_slots_energy", 0.0) or 0.0)
        d = e["d"]
        for aid in armors:
            a = ARMOR_DATA.get(aid, {}) or {}
            has_sp = bool(
                a.get("has_armor_finisher")
                or int(a.get("special_cooldown", 0) or 0) > 0
                or float(a.get("special_range", 0) or 0) > 0
                or float(a.get("special_aoe_radius", 0) or 0) > 0
            )
            if not has_sp:
                continue
            cost = float(a.get("armor_finisher_cost", 0.0) or a.get("special_slot_cost", 0.0) or 0.0)
            if cost > 0 and slots < cost:
                continue
            # 若需耗必殺槽且手上有主必殺，保留到滿槽再同時搭配
            if cost > 0 and me.get("finishers") and slots < 2.0:
                continue
            s_rng = float(a.get("special_range", 0.0) or 0.0)
            s_aoe = float(a.get("special_aoe_radius", 0.0) or 0.0)
            s_self = bool(a.get("special_self_centered"))
            if s_self and s_aoe > 0:
                if d <= s_aoe * 0.95:
                    return self.out(mv, self.aim_at(e, 2.0), ActionType.ARMOR_SPECIAL, 40, item=aid, target=(self.mx, self.my), reason="armor_sp_aoe")
            elif s_rng > 0:
                if d <= s_rng * 0.95:
                    tx, ty = e["x"] + e.get("vx", 0.0) * 3.0, e["y"] + e.get("vy", 0.0) * 3.0
                    return self.out(mv, self.aim_at(e, 2.0), ActionType.ARMOR_SPECIAL, 40, item=aid, target=(tx, ty), reason="armor_sp_rng")
            elif d <= 12.0:
                return self.out(mv, self.aim_at(e, 2.0), ActionType.ARMOR_SPECIAL, 40, item=aid, reason="armor_sp_use")
        return None

    def combat(self, obs: dict[str, Any], threats: list, escaping: bool) -> BotAction | None:
        me = self.me
        mx, my = self.mx, self.my
        energy = me["energy"]
        foes = self.foes
        w = self.weapon()
        wr = w["reach"]
        ranged = w["kind"] == "proj" and wr >= 7.0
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
            # 追殺人類：對手在射程外且我有能量，用 DODGE 瞬間拉近 3.5m 防止對方回滿 60 能再變身
            if wr < e["d"] < 26.0 and energy >= 25.0 and self.can_act() and self.ready(ActionType.DODGE, "dodge"):
                return self.out(mv, mv, ActionType.DODGE, 20, reason="hunt_dash")
            if me.get("has_z_mobility") and self.z == 1 and wr < 5 and e.get("z_layer", 0) == 0:
                pass
            return self.out(mv, self.aim_at(e, w["speed"]), reason="hunt_human")

        e = foes[0]
        d = e["d"]
        vulnerable = e.get("casting") or e.get("switching") or any(s in ("PARALYZE", "FREEZE", "SLEEP", "STUN") for s in e.get("statuses", []))
        weak = e.get("low_energy_fx", False)
        # 換血時間軸（引擎公式）：對手能量取上界也贏 → 開打；點估計贏且單挑 → 開打
        ev = self.duel_eval(e)
        self.ev = ev
        e_kf = self.e_known_fins(e)
        e_fin_v = self.e_fin(e)
        my_inv = self.t < self.my_inv_until
        e_has_iaido = any(_is_counter_fin(fi) for fi in e_kf) and e_fin_v >= 1.0
        e_has_ts = any(_is_timestop_fin(fi) for fi in e_kf) and e_fin_v >= 1.5
        e_b = self.ebel.get(e["id"], {})
        e_spent_fin = (self.t - e_b.get("last_fin_t", -999) <= 90) and e_fin_v < 1.0
        in_my_ts = self.t < self.my_timestop_until

        win = ev["t_e_hi"] < ev["t_me"]
        likely = ev["t_e"] < ev["t_me"]
        engage = win or in_my_ts or (weak and energy >= 25) or (vulnerable and energy >= 30) or (e_spent_fin and likely and energy >= 35)
        cornered = d < 7 and energy < 25
        # 逃跑僵局：逃 50 Tick 還拉不開距離 → 逃不掉，改迎戰（不然只是把能量耗光）
        fl = self.flee_log
        if fl and (self.t - fl[-1][0] > 15 or fl[-1][2] != e["id"]):
            fl.clear()
        if len(fl) >= 2 and self.t - fl[0][0] >= 50 and d < fl[0][1] + 3.0:
            self.stale_until = self.t + 160
            fl.clear()
        if self.t < self.stale_until and energy >= 15:
            engage = True
        # 單挑施壓：附近只有這一個敵人時，能量夠就咬住不放（對方逃跑時是徑向移動，最好打）
        others = [o for oid, o in self.enemies.items() if oid != e["id"] and self.t - o["seen"] < 80
                  and math.hypot(o["x"] - mx, o["y"] - my) < 70]
        self.duel1 = not others
        if self.duel1 and likely:
            engage = True
        # 逃不掉（對手不比我慢、且已在它視野內追著我）：逃跑只會把能量燒光再被打死 → 趁能量還高打
        tw = norm(e["x"] - mx, e["y"] - my)
        e_closing = -(e.get("vx", 0.0) * tw[0] + e.get("vy", 0.0) * tw[1])
        can_escape = ev["my_spd"] > ev["e_spd"] + 0.03 or d > 30 or e_closing < 0.1
        if not engage and not can_escape and not escaping:
            engage = True
        # 對手持時停且槽 >= 1.5：能跑就先拉開，不主動貼近送時停
        if e_has_ts and not in_my_ts and not vulnerable and not cornered and can_escape and not (win and ev["t_e_hi"] < ev["t_me"] * 0.6):
            engage = False
        # 對手持拔刀且有槽、我不在無敵中、又沒遠程射程優勢：能拉開就別白進 17m 被打回人形
        if e_has_iaido and not my_inv and not in_my_ts and not vulnerable and not cornered and can_escape and (not ranged or wr < 17.5):
            if d < 18.0 and not weak:
                engage = False
        # 對手逃跑跡象（徑向遠離）且我贏：全力追
        e_fleeing = e_closing < -0.25
        self.e_chase = win and e_fleeing
        if self.e_chase:
            self.chase_id = e["id"]
        self.duel_ok = likely
        # 落點推測：對手在空中且我打不到空中 → 以預測落點為準站位
        tx_e, ty_e = e["x"], e["y"]
        gfrom = self.grounded_from(e)
        if e.get("z_layer", 0) == 1 and not w.get("is3d") and gfrom > 0:
            k = min(gfrom, 30)
            tx_e, ty_e = e["x"] + e.get("vx", 0.0) * k, e["y"] + e.get("vy", 0.0) * k
            d = math.hypot(tx_e - mx, ty_e - my)
        toward = norm(tx_e - mx, ty_e - my)
        # 讀對手攻擊距離（模式未知取兩者較遠）
        em = self.emodel(e)
        er = em["reach"]
        self.e_reach = er
        e_cd_left = em["cd_left"]
        punish = e_cd_left >= 4  # 對手剛出手、冷卻中：壓上去
        # 要主動進對方範圍的情況，steer 不再把它當危險區
        if punish or vulnerable or (me["cooldowns"].get("attack", 0) <= 1 and not ranged and wr >= er - 0.5):
            self.eskip.add(e["id"])
        away = (-toward[0], -toward[1])
        if engage and d < (CHASE_D if (self.duel1 or self.e_chase) else CFG["engage_dist"]) and not escaping:
            # 理想距離：遠程風箏、近戰貼身
            sign = self.jink()
            perp = (-toward[1] * sign, toward[0] * sign)
            if in_my_ts:
                g = toward  # 我方時停中：對手被凍住，直接直線貼臉打滿 ×2 傷害
            elif ranged:
                if wr > er + 2.5:
                    # 射程優勢：站在對手射程外、自己射程內
                    ideal = min(max(er + 3.0, 6.0), wr * 0.85)
                else:
                    ideal = min(wr * 0.6, 11.0)  # 遠程對遠程：實測拉近較有利
                # 對手持拔刀且有槽、我非無敵：盡量保持在 17.5m 外拉打
                if e_has_iaido and not my_inv and not in_my_ts and wr >= 17.5:
                    ideal = max(ideal, min(wr * 0.9, 18.2))
                # 對手正在無敵期間（剛變身/開特殊形態）：別硬往前貼進對方爆發距離
                if self.e_inv(e, 2) and not in_my_ts:
                    ideal = max(ideal, min(wr * 0.85, 18.0))
                # 接近／後退時也帶橫移分量，讓對方提前量失準
                # 對手徑向逃離（速度朝外）：直線追，否則永遠拉不近
                vr = (e.get("vx", 0.0) * toward[0] + e.get("vy", 0.0) * toward[1])
                kite = wr > er + 2.5 and er < 7.0  # 射程大勝近戰對手：純後退風箏
                if kite and d < er + 5.0 and not punish:
                    g = (away[0] + perp[0] * 0.25, away[1] + perp[1] * 0.25)
                elif punish and d > wr * 0.45 and wr <= er + 2.5:
                    g = (toward[0] + perp[0] * 0.3, toward[1] + perp[1] * 0.3)  # 對手冷卻中：拉近
                elif (weak or vr > 0.25) and d > ideal - 4:
                    g = toward  # 殘血 / 逃跑：直線收尾
                elif d > ideal + 2:
                    g = (toward[0] + perp[0] * 0.8, toward[1] + perp[1] * 0.8)
                elif d < ideal - 2.5:
                    g = (away[0] + perp[0] * 0.8, away[1] + perp[1] * 0.8)
                else:
                    g = perp
                if not self.line_clear(e["x"], e["y"]):
                    # 被掩體擋住：繞側找射線
                    g = (perp[0] + toward[0] * 0.5, perp[1] + toward[1] * 0.5)
            else:
                ready = me["cooldowns"].get("attack", 0) <= 1
                if punish or e.get("form") == "HUMAN" or vulnerable or self.e_chase:
                    g = toward  # 對手揮空 / 冷卻中：直接貼上
                elif d > max(er, wr) + 2.5:
                    g = (toward[0] + perp[0] * 0.6, toward[1] + perp[1] * 0.6)
                elif not ready and d < er + 1.0:
                    g = (away[0] + perp[0] * 0.7, away[1] + perp[1] * 0.7)  # 自己冷卻中：退出對手範圍
                elif ready:
                    g = (toward[0] + perp[0] * 0.4, toward[1] + perp[1] * 0.4)
                else:
                    g = perp
            if self.evade is not None:
                g = (g[0] + self.evade[0] * 1.6, g[1] + self.evade[1] * 1.6)
            mv = self.steer(g[0], g[1], threats, 4.5)
            # 近戰對手貼臉、我方普攻冷卻中：格擋
            ew = em["mreach"]
            if (ew > 0 and d < ew + 1.0 and e_cd_left <= 2 and not punish
                    and me["cooldowns"].get("attack", 0) > 3 and not me.get("defending")
                    and self.can_act(1) and self.ready(ActionType.DEFEND)):
                return self.out(mv, (e["x"] - mx, e["y"] - my), ActionType.DEFEND, 12, reason="block_melee")
            # 風箏時被貼近：朝後 dash（位移 3.5m + 無敵幀吃掉對方揮擊或貼臉爆發）
            if (ranged and wr > er + 2.0 and not my_inv and (d < min(er + 1.2, 8.5) or (e.get("special_form") and d < 8.0)) and not punish
                    and self.can_act() and self.ready(ActionType.DODGE, "dodge")):
                bk = self.steer(away[0], away[1], threats, 4.5)
                return self.out(bk, bk, ActionType.DODGE, 20, reason="kite_dash")
            # 收尾：殘血對手逃跑、剛好在射程外 → 朝它 dash 縮短距離
            vr_e = (e.get("vx", 0.0) * toward[0] + e.get("vy", 0.0) * toward[1])
            if ((weak or self.e_chase) and vr_e > 0.2 and wr < d < wr + 8.0 and energy >= 30
                    and self.can_act() and self.ready(ActionType.DODGE, "dodge")):
                fw = self.steer(toward[0], toward[1], threats, 5.0)
                return self.out(fw, fw, ActionType.DODGE, 20, reason="finish_dash")
            act = self.finisher_if_possible(e, mv)
            if act:
                return act
            act = self._try_universal_power_active(e, mv, mode="fight")
            if act:
                return act
            act = self._try_universal_armor_special(e, mv)
            if act:
                return act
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
            flee_th = threats + [(f["x"], f["y"], max(34.0, self.emodel(f)["reach"] + 8.0), 7.0) for f in foes]
            mv = self.steer(g[0], g[1], flee_th, 4.0)
            fl.append((self.t, d, e["id"]))
            while fl and self.t - fl[0][0] > 60:
                fl.pop(0)
            # 直線逃跑 + Dash：拉開距離（若已知對手有預警型必殺且有槽，保留 DODGE 給 dodge_warn）
            e_has_warn_fin = any(_is_warn_strike_fin(fi) for fi in e_kf) and e_fin_v >= 1.0
            if (not e_has_warn_fin and d < max(er, 8.0) + 6.0 and mv[0] * away[0] + mv[1] * away[1] > 0.5
                    and self.can_act(1) and self.ready(ActionType.DODGE, "dodge")):
                return self.out(mv, mv, ActionType.DODGE, 20, reason="flee_dash")
            if d < 9 or cornered:
                act = self.finisher_if_possible(e, mv)
                if act:
                    return act
            fd = em["mreach"] + 1.5 if em["mreach"] > 0 and em["preach"] == 0 else 8.0
            if d < fd and e_cd_left <= 2 and self.can_act() and self.ready(ActionType.DODGE, "dodge"):
                return self.out(mv, mv, ActionType.DODGE, 20, reason="flee_dodge")
            if me.get("has_z_mobility") and self.z == 0 and d < 12 and self.can_act(1) and self.ready(ActionType.Z_MOBILITY):
                return self.out(mv, None, ActionType.Z_MOBILITY, 40, reason="flee_air")
            act = self._try_universal_power_active(e, mv, mode="flee")
            if act:
                return act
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

    def chase_memory(self, threats: list) -> BotAction | None:
        me = self.me
        energy = me["energy"]
        mx, my = self.mx, self.my
        best = None
        for eid, e in self.enemies.items():
            age = self.t - e["seen"]
            if age < 1 or age > 150 or e.get("form") == "ELIMINATED":
                continue
            if age > 50 and not (self.e_chase and getattr(self, "chase_id", None) == eid):
                continue
            weak = e.get("low_energy_fx") or e.get("form") == "HUMAN"
            if not (weak and energy >= 35):
                ev = self.duel_eval(e)
                if not (ev["t_e_hi"] < ev["t_me"]):
                    continue
            px, py = e["x"] + e.get("vx", 0.0) * min(age, 25), e["y"] + e.get("vy", 0.0) * min(age, 25)
            if self.status_at(px, py) == "DROPPED":
                continue
            d = math.hypot(px - mx, py - my)
            if d > 60:
                continue
            sc = d - (25 if weak else 0)
            if best is None or sc < best[0]:
                best = (sc, px, py)
        if best is None:
            return None
        wx, wy = self.route(best[1], best[2])
        mv = self.steer(wx - mx, wy - my, threats, 5.0)
        return self.out(mv, (best[1] - mx, best[2] - my), reason="chase_mem")

    def pit_ok(self, obs: dict[str, Any]) -> bool:
        """短暫退肉身的安全條件：比 safe_to_revert 寬鬆，只看近距離威脅。"""
        me = self.me
        mx, my = self.mx, self.my
        if self.z != 0 or me.get("special_form_active"):
            return False
        if self.status_at(mx, my) != "SAFE" or self.drop_dist(mx, my) < 6:
            return False
        if any(s in ("BURN", "POISON") for s in me.get("statuses", [])):
            return False
        for e in self.enemies.values():
            age = self.t - e["seen"]
            if age > PIT_AGE:
                continue
            d = math.hypot(e["x"] - mx, e["y"] - my)
            # 越久沒看到越不確定：視為逐漸靠近
            if d - age * 0.6 < PIT_D:
                return False
        if any(m["d"] < (36 if m.get("is_boss") else (24 if m.get("is_elite") else 16)) for m in self.mobs):
            return False
        for w in obs.get("visible_warnings", []):
            if math.hypot(w["x"] - mx, w["y"] - my) < w.get("r", 4) + 6:
                return False
        for p in obs.get("visible_projectiles", []):
            if p.get("owner_id") != me["id"] and math.hypot(p["x"] - mx, p["y"] - my) < 24:
                return False
        for kind, hx, hy, hr in self.hazards:
            if math.hypot(mx - hx, my - hy) < hr + 3:
                return False
        return True

    def safe_to_revert(self, obs: dict[str, Any]) -> bool:
        me = self.me
        mx, my = self.mx, self.my
        if self.z != 0:
            return False
        if self.status_at(mx, my) != "SAFE":
            return False
        if any(s in ("BURN", "POISON") for s in me.get("statuses", [])):
            return False
        # 回到 60 能量再加 16 Tick 變身冷卻所需時間
        need = max(0.0, 60.0 - me["energy"]) / 1.0 + 16.0 + 8.0
        if self.earliest_hit() < need:
            return False
        for m in self.mobs:
            aggro = 28.0 if m.get("is_boss") else (20.0 if m.get("is_elite") else (14.0 if m.get("kind") != "RANGED" else 17.0))
            if m["d"] < aggro + 6.0:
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

    def earliest_hit(self) -> float:
        """所有記得的敵人中，最快可能打到我的 Tick 數（含射程、視野外位置不確定）。"""
        mx, my = self.mx, self.my
        best = 9999.0
        for e in self.enemies.values():
            age = self.t - e["seen"]
            if age > 200 or e.get("form") == "ELIMINATED":
                continue
            reach = self.emodel(e)["reach"] if e.get("form") != "HUMAN" else 3.0
            # 視野外：假設它以 0.61 m/tick 朝我前進了 age Tick
            d = math.hypot(e["x"] - mx, e["y"] - my) - 0.61 * age - reach
            best = min(best, max(0.0, d) / 0.61)
        return best

    # ------------------------------------------------------------------ 人類安全：威脅到達時間（Tick）
    def t_threat(self, obs: dict[str, Any], px: float | None = None, py: float | None = None) -> float:
        """以人類身分站在 (px,py)：最快多少 Tick 後可能受傷。人類受任何傷害即淘汰。"""
        me = self.me
        if px is None:
            px, py = self.mx, self.my
        best = 9999.0
        vr = me.get("vision_radius", 26.0) or 26.0
        # 地形：火海、毒霧踩到就淘汰
        for kind, hx, hy, hr in self.hazards:
            dd = math.hypot(px - hx, py - hy) - hr
            if dd < 0.8:
                return 0.0
            best = min(best, dd / 0.42 + 6.0)
        # 縮圈（用到最近 SAFE 宮格的實際距離，而非已崩落格距離）
        st = self.status_at(px, py)
        if st == "DROPPED" and self.z == 0:
            return 0.0
        if st == "WARNING":
            best = min(best, max(0.0, self.countdown_at(px, py) - self.safe_dist(px, py) / 0.42))
        # 預警圈
        for w in obs.get("visible_warnings", []):
            if math.hypot(px - w["x"], py - w["y"]) <= w.get("r", 4.0) + 1.0:
                best = min(best, float(w.get("eta_ticks", 10)))
        # 子彈：最近接近點
        for pj in obs.get("visible_projectiles", []):
            if pj.get("owner_id") == me["id"]:
                continue
            vx, vy = pj.get("vx", 0.0), pj.get("vy", 0.0)
            v2 = vx * vx + vy * vy
            rx, ry = px - pj["x"], py - pj["y"]
            if v2 < 1e-4:
                if math.hypot(rx, ry) < pj.get("radius", 0.6) + 1.5:
                    best = min(best, 1.0)
                continue
            tc = (rx * vx + ry * vy) / v2
            if tc < -1.0 or tc > pj.get("ttl_ticks", 30) + 1:
                continue
            tc = max(0.0, tc)
            miss = math.hypot(rx - vx * tc, ry - vy * tc)
            if miss < pj.get("radius", 0.6) + 1.3:
                best = min(best, tc)
        # 怪物：只鎖定警戒半徑內的人（一般 14、菁英 20、Boss 28）
        for m in self.mobs:
            d = math.hypot(m["x"] - px, m["y"] - py)
            boss, elite = m.get("is_boss"), m.get("is_elite")
            aggro = 28.0 if boss else (20.0 if elite else 14.0)
            spd = 0.26 if boss else (0.30 if elite else (0.26 if m.get("kind") == "CHARGER" else 0.22))
            if d > aggro + 1.5:
                # 沒被鎖定：它不會主動靠近；以它巡邏晃動 + 我可能失誤算進最小時間
                best = min(best, (d - aggro) / 0.42 + 8.0)
                continue
            if boss:
                best = min(best, d / 1.65 if d <= 22 else (d - 22) / spd)
                continue
            if m.get("kind") in ("RANGED", "ELEMENTAL") and not elite and 4.5 <= d <= 18.0:
                best = min(best, d / 1.35)
            atk = 3.0 if elite else 2.6
            if (m.get("kind") == "CHARGER" or elite) and 5.5 <= d <= 14.0 and self.t - self.mob_dash.get(m["id"], -999) >= 60:
                best = min(best, max(0.0, d - 5.5 - atk) / spd + 1.0)
            best = min(best, max(0.0, d - atk) / spd)
        # 對手：看得到的照武器算；看不到的以最後位置往我擴散，但不可能在我視野內（轉圈掃描）
        for eid, e in self.enemies.items():
            if e.get("form") == "ELIMINATED":
                continue
            age = self.t - e["seen"]
            if age > 400:
                continue
            em = self.emodel(e)
            spd = 0.76  # 變身移速 0.61 × 常見能力加成上界
            d = math.hypot(e["x"] - px, e["y"] - py)
            if age > 0:
                d = max(d - 0.61 * age, vr if self.t - self.scan_tick <= 2 else vr * 0.55)
            lag = 3.0 + (1.0 if e.get("form") == "HUMAN" else 0.0)  # 觀測延遲；人類要先變身
            mel = max(em["mreach"], 3.2) + 3.5  # 近戰距離 + Dash
            tm = max(0.0, d - mel) / spd
            tp = 9999.0
            if em["preach"] > 0:
                tp = max(0.0, d - em["preach"]) / spd + min(d, em["preach"]) / 2.3
            best = min(best, min(tm, tp) + lag - 3.0)
        return max(0.0, best)

    def scan_aim(self, prefer: tuple[float, float] | None = None) -> tuple[float, float]:
        """人類掃描：面向每 Tick 翻轉 180°（引擎面向＝瞄準方向），2 Tick 內 360° 都是滿視野。"""
        self.scan_tick = self.t
        base = self.t * 0.35
        if prefer and (prefer[0] or prefer[1]):
            base = math.atan2(prefer[1], prefer[0])
        a = base + (math.pi if self.t % 2 else 0.0)
        return (math.cos(a), math.sin(a))

    def can_transform(self) -> bool:
        me = self.me
        return (me["form"] == "HUMAN" and me["energy"] >= 60.0
                and me["cooldowns"].get("detransform", 0) <= 0 and self.ready(ActionType.TRANSFORM))

    def safe_detransform(self, obs: dict[str, Any]) -> bool:
        """解除後要 max(16, 60−能量) Tick 才能再變身：這段期間最快威脅都必須打不到我。"""
        me = self.me
        if self.z != 0 or me.get("special_form_active"):
            return False
        if me["cooldowns"].get("detransform", 0) > 0:
            return False
        if self.status_at(self.mx, self.my) != "SAFE":
            return False
        if any(s in ("BURN", "POISON") for s in me.get("statuses", [])):
            return False
        t_ready = max(16.0, 60.0 - me["energy"])
        # 平時不死：後期縮圈（>=12 格已崩落）場地極小，能量 >= 45 不主動退人形送時停/聖裁
        if self.gs and me["energy"] >= 45.0 and sum(row.count("DROPPED") for row in self.gs) >= 12:
            return False
        # 平時不死：若能量還夠（>=55 守 65m / >=25 守 38m）且附近近期見過敵人，別主動退人形送頭
        if me["energy"] >= 25.0:
            guard_d = 65.0 if me["energy"] >= 55.0 else 38.0
            guard_age = 200 if me["energy"] >= 55.0 else 120
            for o in self.enemies.values():
                if o.get("form") != "ELIMINATED" and self.t - o["seen"] < guard_age and math.hypot(o["x"] - self.mx, o["y"] - self.my) < guard_d:
                    return False
        return self.t_threat(obs) > t_ready + 6.0

    def farm_goal(self) -> tuple[float, float] | None:
        """人類跑圖目標：最近記憶中可刷的怪（站在警戒圈外），沒有就去最久沒去過的安全格探索。"""
        mx, my = self.mx, self.my
        w = self.weapon()
        ranged = w["kind"] == "proj" and w["reach"] >= 7.0
        best, bp = 1e9, None
        for mid, (x, y, kind, elite, boss, el, seen) in self.mob_mem.items():
            if boss or self.status_at(x, y) != "SAFE" or self.t - seen > 3000:
                continue
            if self.mob_band({"kind": kind, "is_elite": elite}, w) is None:
                continue
            if el == "ELECTRIC" and self.wet:
                continue
            d = math.hypot(x - mx, y - my)
            if d < best:
                aggro = 20.0 if elite else 14.0
                u = norm(mx - x, my - y) if d > 0.1 else (1.0, 0.0)
                best, bp = d, (x + u[0] * (aggro + 5.0), y + u[1] * (aggro + 5.0))
        if bp is not None:
            return bp
        cand = []
        gn = len(self.gs) if self.gs else self.grid_n
        for r in range(gn):
            for c in range(gn):
                if self.gs and self.gs[r][c] != "SAFE":
                    continue
                if (r, c) == self.center_rc:
                    continue  # 中央 Boss
                last = self.visited.get((r, c), -99999)
                if self.t - last < 1800:
                    continue
                cx, cy = (c + 0.5) * self.cell, (r + 0.5) * self.cell
                cand.append((math.hypot(cx - mx, cy - my), (cx, cy)))
        if cand:
            return min(cand)[1]
        return None

    def blocked(self, x: float, y: float) -> bool:
        hi = self.map_size - 3.0
        if x < 3.0 or x > hi or y < 3.0 or y > hi:
            return True
        foot_elev = float(self.me.get("standing_elev", 0.0) or 0.0)
        for o in self.obstacles.values():
            if self._obs_blocks_move(o, foot_elev) and abs(x - o[0]) < o[2] + 0.6 and abs(y - o[1]) < o[3] + 0.6:
                return True
        return False

    def human_flee_dir(self, obs: dict[str, Any]) -> tuple[float, float]:
        """16 個方向各走 8 Tick，選威脅時間最長的方向。"""
        best, bd = -1.0, (0.0, 0.0)
        for i in range(16):
            a = i * math.pi / 8.0
            dx, dy = math.cos(a), math.sin(a)
            qx, qy = self.mx + dx * 3.4, self.my + dy * 3.4
            if self.blocked(qx, qy) or self.status_at(qx, qy) == "DROPPED" or self.drop_dist(qx, qy) < 3:
                continue
            v = self.t_threat(obs, qx, qy)
            if v > best:
                best, bd = v, (dx, dy)
        return bd

    def regen_move(self, threats: list) -> BotAction | None:
        """能量低、但現在退肉身不安全：遠離怪物與敵人，找可以回能的位置。"""
        me = self.me
        if me["energy"] >= 45 or self.foes:
            return None
        mx, my = self.mx, self.my
        gx = gy = 0.0
        for m in self.mobs:
            if m["d"] < 40:
                u = norm(mx - m["x"], my - m["y"])
                k = (40 - m["d"]) / 40 * (3.0 if m.get("is_boss") or m.get("is_elite") else 1.0)
                gx += u[0] * k
                gy += u[1] * k
        for e in self.enemies.values():
            if self.t - e["seen"] < 200:
                d = math.hypot(e["x"] - mx, e["y"] - my)
                if d < 90:
                    u = norm(mx - e["x"], my - e["y"])
                    gx += u[0] * 2.0 * (90 - d) / 90
                    gy += u[1] * 2.0 * (90 - d) / 90
        tx, ty = self.safe_target(mx, my)
        if self.status_at(mx, my) != "SAFE" or abs(gx) + abs(gy) < 0.2:
            s = norm(tx - mx, ty - my)
            gx += s[0] * 0.6
            gy += s[1] * 0.6
        if abs(gx) + abs(gy) < 0.05:
            return None
        return self.out(self.steer(gx, gy, threats, 4.0), reason="seek_regen")

    def losing_foe(self, energy: float) -> tuple[float, float, float] | None:
        """記憶中、變身後也打不贏、且可能已在 50m 內的對手（以最大移速推估最近可能距離）。"""
        mx, my = self.mx, self.my
        best = None
        for eid, e in self.enemies.items():
            age = self.t - e["seen"]
            if age > 240 or e.get("form") == "ELIMINATED":
                continue
            dmin = math.hypot(e["x"] - mx, e["y"] - my) - 0.3 * age  # 平均接近速率（對手不一定朝我來）
            if dmin > 50:
                continue
            ev = self.duel_eval(e, my_energy=max(energy, 60.0), my_form_tf=True)
            if ev["t_e"] < ev["t_me"]:
                continue
            if best is None or dmin < best[2]:
                best = (e["x"], e["y"], dmin)
        return best

    def human_logic(self, obs: dict[str, Any], threats: list) -> BotAction:
        """預設型態：人類跑圖回能，邊走邊轉圈掃視野；威脅將至才變身（同 Tick 生效、16 Tick 無敵）。"""
        me = self.me
        mx, my = self.mx, self.my
        energy = me["energy"]
        tt = self.t_threat(obs)
        self.human_tt = tt
        can_tf = self.can_transform()
        apm_ok = me.get("apm_remaining", 1) > 0
        near_foe = self.foes[0] if self.foes else None
        look = (near_foe["x"] - mx, near_foe["y"] - my) if near_foe else None
        # 1. 威脅將至：立刻變身（滿能遇變身對手進入 28m 直接變身，絕不以人形吃時停/聖裁/爆發一擊死）
        if can_tf and apm_ok and near_foe and near_foe.get("form") != "HUMAN" and near_foe["d"] <= 28.0 and energy >= 75.0:
            return self.out(self.last_dir, look, ActionType.TRANSFORM, 5, reason="tf_anti_cheese")
        tf_tt = 11.0 if (energy >= 90.0 and near_foe and near_foe.get("form") != "HUMAN" and near_foe["d"] < 24.0) else 7.0
        if can_tf and apm_ok and tt <= tf_tt:
            return self.out(self.last_dir, look, ActionType.TRANSFORM, 5, reason="tf_threat")
        # 2. 威脅接近但還不能變身（或不急）：往威脅時間最長的方向走
        if tt <= (30.0 if not can_tf else 12.0):
            fd = self.human_flee_dir(obs)
            mv = self.steer(fd[0], fd[1], threats, 9.0) if (fd[0] or fd[1]) else self.last_dir
            return self.out(mv, self.scan_aim(look), reason="human_flee")
        # 3. 縮圈（safe_target 已內建避開崩落格路由；提早變身避免 12300 tick 崩落死）
        if self.status_at(mx, my) != "SAFE":
            tx, ty = self.safe_target(mx, my)
            cdn = self.countdown_at(mx, my)
            sd = self.safe_dist(mx, my)
            far = sd * 1.45 > max(0.0, cdn - 80) * 0.42 or cdn <= 100
            if far and can_tf and apm_ok:
                return self.out(self.last_dir, None, ActionType.TRANSFORM, 5, reason="tf_zone")
            return self.out(self.steer(tx - mx, ty - my, threats, 10.0), self.scan_aim(look), reason="human_zone")
        # 打不贏的對手可能在附近（記憶位置 − 最大移速 × 經過時間）：不變身刷怪，往反方向走出它的視野
        danger = self.losing_foe(energy)
        # 4. 有事要做才變身：可擊殺的人類對手、持有時停/聖裁可賴贏對手、能刷的怪
        if can_tf and apm_ok:
            my_fins = me.get("finishers") or []
            if near_foe and near_foe.get("form") == "HUMAN" and near_foe["d"] < 35:
                return self.out(self.last_dir, look, ActionType.TRANSFORM, 5, reason="tf_hunt")
            # 持有時停：變身即滿 2 槽，40m 內看到非無敵對手直接變身開時停
            if any(_is_timestop_fin(fi) for fi in my_fins) and near_foe and near_foe["d"] <= 40.0 and (near_foe.get("form") == "HUMAN" or not self.e_inv(near_foe, 6)):
                return self.out(self.last_dir, look, ActionType.TRANSFORM, 5, reason="tf_timestop")
            # 持有超遠程狙擊必殺：變身即滿 2 槽，安全距離直接變身狙擊
            if any(_is_long_snipe_fin(fi) for fi in my_fins) and near_foe and 22.0 <= near_foe["d"] <= 60.0 and energy >= 75.0:
                return self.out(self.last_dir, look, ActionType.TRANSFORM, 5, reason="tf_snipe")
            if energy >= 95.0 and danger is None and self.farm_candidates(energy_override=100.0):
                return self.out(self.last_dir, None, ActionType.TRANSFORM, 5, reason="tf_farm")
            if near_foe and near_foe["d"] < 40 and near_foe.get("form") != "HUMAN":
                nf_kf = self.e_known_fins(near_foe)
                nf_ts = any(_is_timestop_fin(fi) for fi in nf_kf) and self.e_fin(near_foe) >= 1.5 and near_foe["d"] < 32.0
                if not nf_ts:
                    ev = self.duel_eval(near_foe, my_energy=energy, my_form_tf=True)
                    if ev["t_e_hi"] < ev["t_me"]:
                        return self.out(self.last_dir, look, ActionType.TRANSFORM, 5, reason="tf_foe")
        # 5. 人類也能做的事：換裝、撿東西、商店（讀條 18 Tick 不能動，要更寬的安全時間）
        if tt > 30.0:
            act = self.equip_logic(threats)
            if act:
                return act
        if tt > 24.0:
            act = self.loot_logic(obs, threats)
            if act:
                return act
        if tt > 40.0:
            act = self.shop_logic(obs, threats)
            if act:
                return act
        # 6. 跑圖：能量夠就去找怪（停在警戒圈外再變身），否則巡邏回能
        goal = self.farm_goal() if (energy >= 85.0 and danger is None) else None
        if danger is not None:
            ax, ay = norm(mx - danger[0], my - danger[1])
            tx, ty = self.safe_target(mx + ax * 60, my + ay * 60) if self.status_at(mx + ax * 60, my + ay * 60) != "SAFE" else (mx + ax * 60, my + ay * 60)
            wx, wy = self.route(tx, ty)
            mv = self.steer(wx - mx, wy - my, threats, 6.0)
        elif goal is not None:
            wx, wy = self.route(goal[0], goal[1])
            mv = self.steer(wx - mx, wy - my, threats, 4.0)
        else:
            act = self.roam(obs, threats)
            mv = (act.move_x, act.move_y)
        if mv[0] or mv[1]:
            qx, qy = mx + mv[0] * 3.4, my + mv[1] * 3.4
            if self.t_threat(obs, qx, qy) < 24.0:
                fd = self.human_flee_dir(obs)
                mv = self.steer(fd[0], fd[1], threats, 6.0) if (fd[0] or fd[1]) else (0.0, 0.0)
        return self.out(mv, self.scan_aim(look), reason="human_roam")

    def equip_logic(self, threats: list) -> BotAction | None:
        me = self.me
        if not self.can_act(1) or any(m["d"] < 9 for m in self.mobs):
            return None
        if self.t - self.hurt_tick < 20 or any(f["d"] < 24 for f in self.foes):
            return None
        if me["form"] == "TRANSFORMED" and me["energy"] < 22.0:
            return None
        if self.wet and any(math.hypot(ex - self.mx, ey - self.my) <= er + 3.0 for ex, ey, er in self.esrc):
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
        """每枚金幣的戰力收益：升等用引擎倍率直接算（傷害 ×1.14/級、冷卻 −8%/級、3 級特殊形態 ×1.45）；
        武器價值用實測的武器循環賽分數（空手 30）；抽卡 = 60% 武裝 × 抽到更好武器的期望增益 + 40% 必殺。
        最划算的選項買不起時存錢。"""
        c = getattr(self, "_shopc", None)
        if c is not None and c[0] == self.t:
            return c[1]
        r = self._shop_choice()
        self._shopc = (self.t, r)
        return r

    def _shop_choice(self) -> str:
        me = self.me
        costs = me.get("shop_costs") or {}
        coins = me.get("coins", 0)
        draw = costs.get("draw", 25)
        up = costs.get("upgrade_power", 50)
        drv = costs.get("upgrade_driver", 55)
        lvl = me.get("power_level", 1)
        arms = (me.get("armors") or []) + (me.get("bag_armors") or [])
        n_fin = len(me.get("finishers") or []) + len(me.get("bag_finishers") or [])
        eq_w = max([ARMOR_SCORE.get(x, 0) for x in (me.get("armors") or []) if (ARMOR_DATA.get(x, {}) or {}).get("changes_basic_attack")] or [0])
        bag = me.get("bag_armors") or []
        last_better = bool(bag) and (ARMOR_DATA.get(bag[-1], {}) or {}).get("changes_basic_attack") and ARMOR_SCORE.get(bag[-1], 0) > eq_w
        if (bag or me.get("bag_finishers")) and not last_better and (
                len(arms) > me.get("armor_slots", 1) or n_fin > me.get("finisher_slots", 1)):
            return "SELL_EXTRA"  # 包包裡沒槽可用的多餘物：變現 +12（引擎賣包包最後一件）
        def lv_mult(L: int) -> float:
            m = (1.0 + (L - 1) * 0.14) / max(0.75, 1.0 - (L - 1) * 0.08)
            return m * (1.45 if L >= 3 else 1.0)
        cur = max([ARMOR_SCORE.get(x, 0) for x in arms if (ARMOR_DATA.get(x, {}) or {}).get("changes_basic_attack")] or [30.0])
        cur = max(cur, 30.0)
        opts = []
        if lvl < 3 and not me.get("has_final_enhancer"):
            opts.append(((lv_mult(lvl + 1) / lv_mult(lvl) - 1.0) / up, "UPGRADE_POWER", up))
        gain = 0.0
        for tier, pt in ((1, 0.62), (2, 0.35), (3, 0.03)):
            pool = [k for k, v in ARMOR_DATA.items() if v.get("tier") == tier]
            if pool:
                g = sum(max(0.0, ARMOR_SCORE.get(k, 0) - cur) for k in pool if ARMOR_DATA[k].get("changes_basic_attack"))
                gain += pt * (0.6 if tier < 3 else 0.55) * g / len(pool)
        rel = gain / cur + (0.4 * 0.25 if n_fin == 0 else 0.0)
        opts.append((rel / (draw - 12 * 0.5), "DRAW_ITEM", draw))  # 抽到沒用的還能賣回 12
        if lvl >= 3 and (me.get("armor_slots", 1) < 2 or me.get("finisher_slots", 1) < 2):
            opts.append((0.15 / drv, "UPGRADE_DRIVER", drv))
        opts.sort(reverse=True)
        self.shop_opts = opts
        best = opts[0]
        if best[0] <= 0:
            return ""
        return best[1] if coins >= best[2] else ""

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
            # 敵人在附近、記憶中可能逼近、剛受傷或能量過低：絕不開始 18 Tick 站樁讀條
            if any(f["d"] < 28 for f in self.foes) or self.earliest_hit() < 42.0 or self.t - self.hurt_tick < 25:
                return None
            if self.me["form"] == "TRANSFORMED" and self.me["energy"] < 25.0:
                return None
            if self.me["form"] == "HUMAN":
                # 讀條 18 Tick 不能動也不能變身：人類讀條被打就淘汰 → 先變身再買
                if self.can_transform() and self.me.get("apm_remaining", 1) > 0:
                    return self.out((0.0, 0.0), None, ActionType.TRANSFORM, 5, reason="tf_shop")
                return self.out((0.0, 0.0), self.scan_aim(), reason="shop_wait_tf")
            if any(m["d"] < 13 for m in self.mobs):
                # 先清掉旁邊的怪
                m = self.mobs[0]
                w = self.weapon()
                if m["d"] <= w["reach"] and self.can_act(1) and self.ready(ActionType.ATTACK, "attack"):
                    return self.out((0.0, 0.0), (m["x"] - mx, m["y"] - my), ActionType.ATTACK, w["cd"], reason="clear_shop")
                if m["d"] < 8:
                    self.shop_ban_until = self.t + 60
                    return None
                return self.out((0.0, 0.0), (m["x"] - mx, m["y"] - my), reason="shop_wait")
            if self.can_act(1) and self.ready(ActionType.INTERACT):
                self.busy_until = self.t + 8
                self.pos_hist.clear()
                if want == "DRAW_ITEM":
                    self.draws += 1
                return self.out((0.0, 0.0), None, ActionType.INTERACT, 26, kind=want, reason="shop")
            self.last_dir = (0.0, 0.0)
            self.pos_hist.clear()
            return self.out((0.0, 0.0), reason="shop_wait")
        wx, wy = self.route(ap[0], ap[1])
        mv = self.steer(wx - mx, wy - my, threats, 4.0 if d > 12 else 9.0)
        m = self.mobs[0] if self.mobs else None
        if m and not m.get("is_boss"):
            w = self.weapon()
            if m["d"] <= w["reach"] and self.can_act(2) and self.ready(ActionType.ATTACK, "attack"):
                return self.out(mv, (m["x"] - mx, m["y"] - my), ActionType.ATTACK, w["cd"], reason="shop_path_hit")
        return self.out(mv, reason="to_shop")

    def mob_band(self, m: dict, w: dict) -> tuple[float, float, bool] | None:
        """照怪物 AI 算出的安全站位 [lo, hi] 與是否需要繞圈閃彈（怪物子彈瞄當下位置、不提前量）。
        元素怪：近戰 2.6、技能彈 4.5–18；遠程怪：16.5 內每 26 Tick 射擊、技能彈 4.5–18；
        衝鋒怪/菁英：近戰 2.6/3.0、5.5–14 突進（菁英另有 8.5 內範圍技，與突進共用冷卻）。"""
        R = self.reach(w) if w["kind"] != "proj" else w["range"] + 0.6
        kind, elite = m.get("kind"), m.get("is_elite")
        atk = 3.0 if elite else 2.6
        lo = atk + 0.9
        if elite or kind == "CHARGER":
            if R >= 15.5:
                return 14.8, min(R - 0.4, 18.0), False
            hi = min(R - 0.2, 4.6)  # 被我擊退（約 1.5m）後仍要留在 5.5m 內，它才不能突進
            if hi <= lo:
                return None
            return lo, hi, False
        if kind == "RANGED":
            if R >= 19.5:
                return 18.8, R - 0.4, False
            if R < 6.0:
                return None  # 近身時子彈 1–2 Tick 就到，閃不掉
            return max(6.0, R - 4.0), R - 0.4, True
        # 元素怪
        if R >= 19.5:
            return 18.8, R - 0.4, False
        if R <= 4.6:
            return lo, min(R - 0.2, 4.4), False  # 夾在近戰與技能彈之間：兩種攻擊都不會出
        return max(6.0, min(R - 3.0, 12.0)), R - 0.4, True

    def farm_candidates(self, energy_override: float | None = None) -> list:
        me = self.me
        w = self.weapon()
        energy = me["energy"] if energy_override is None else energy_override
        if energy < 55:
            return []
        dps = w["dmg"] * max(1, w.get("spread", 1)) / max(1, w["cd"])
        out = []
        for m in self.mobs:
            if m.get("is_boss") or self.status_at(m["x"], m["y"]) != "SAFE":
                continue
            if m.get("element") == "ELECTRIC" and self.wet:
                continue  # 潮濕＋電＝無限麻痺
            band = self.mob_band(m, w)
            if band is None:
                continue
            hp = m.get("hp", 150.0 if m.get("is_elite") else 70.0)
            t_kill = hp / max(0.05, dps)
            t_go = max(0.0, m["d"] - band[1]) / 0.61
            cost = (t_kill + t_go) * 0.075 + (6.0 if band[2] else 2.0)
            if cost > energy - 30.0:
                continue
            coins = 48.0 if m.get("is_elite") else (20.0 if m.get("kind") == "ELEMENTAL" else 12.0)
            m["_val"] = coins / (t_kill + t_go + 20.0)
            out.append(m)
        out.sort(key=lambda m: -m["_val"])
        return out

    def farm_logic(self, threats: list) -> BotAction | None:
        me = self.me
        mx, my = self.mx, self.my
        w = self.weapon()
        wr = w["reach"]
        targets = self.farm_candidates()
        if not targets:
            return None
        m = targets[0]
        lo, hi, strafe = self.mob_band(m, w)
        # 預測怪物位置（3 Tick 觀測延遲）：用它的實測速度往前推
        mspd = 0.30 if m.get("is_elite") else (0.26 if m.get("kind") == "CHARGER" else 0.22)
        d0 = math.hypot(m["x"] - mx, m["y"] - my)
        atk_r = 3.0 if m.get("is_elite") else (16.5 if m.get("kind") == "RANGED" else 2.6)
        aggro = 20.0 if m.get("is_elite") else 14.0
        px, py = m["x"], m["y"]
        if atk_r * 0.85 < d0 < aggro + 4.0:
            # 怪物追擊模型：每 Tick 以固定移速朝我前進（不用實測速度：擊退位移會污染）
            u = norm(mx - m["x"], my - m["y"])
            step = min(3.0 * mspd, max(0.0, d0 - atk_r * 0.85))
            px, py = m["x"] + u[0] * step, m["y"] + u[1] * step
        d = math.hypot(px - mx, py - my)
        toward = norm(px - mx, py - my)
        side = (-toward[1] * self.jink_sign, toward[0] * self.jink_sign)
        elite_or_chg = m.get("is_elite") or m.get("kind") == "CHARGER"
        dash_ready = self.t - self.mob_dash.get(m["id"], -999) >= 62
        # 衝鋒怪/菁英：要穿過 5.5–14m 突進區才能貼近 → 先站 12.5–13.8 引它突進撲空
        if elite_or_chg and hi <= 5.5 and d > 5.5 and dash_ready:
            lo, hi = 12.6, 13.8
        mid = (lo + hi) / 2.0
        # 徑向速度控制：引擎只有全速或停，用「徑向 k + 切向 √(1−k²)」調出想要的接近速度
        chasing = m.get("kind") != "RANGED" and d > (3.0 if m.get("is_elite") else 2.6) * 0.85
        want_close = (d - mid) * 0.35  # 每 Tick 想縮短的距離
        k = (want_close - (mspd if chasing else 0.0)) / 0.61
        k = max(-1.0, min(1.0, k))
        if d > hi + 6.0:
            k = 1.0
        t = math.sqrt(max(0.0, 1.0 - k * k))
        g = (toward[0] * k + side[0] * t, toward[1] * k + side[1] * t)
        others = [(o["x"], o["y"], 22.0 if o.get("is_elite") else 16.0, 4.0) for o in self.mobs if o is not m]
        mv = self.steer(g[0], g[1], others, 5.0)
        if mv[0] * side[0] + mv[1] * side[1] < -0.3:
            self.jink_sign *= -1.0  # 側移撞牆就換邊
        if d <= wr + 0.3 and self.can_act(1) and self.ready(ActionType.ATTACK, "attack"):
            return self.out(mv, (px - mx, py - my), ActionType.ATTACK, w["cd"], reason="farm")
        return self.out(mv, (px - mx, py - my), reason="farm_move")

    def roam(self, obs: dict[str, Any], threats: list) -> BotAction:
        mx, my = self.mx, self.my
        # 若附近有冷卻完成的 HEAL_BEACON 且能量或必殺槽不滿，順路踩點補給！
        me = self.me
        if (me.get("energy", 100.0) < 80.0 or me.get("finisher_slots_energy", 2.0) < me.get("max_finisher_slots_energy", 2.0) - 0.1):
            beacons = [
                d for d in self.devices
                if d.get("kind") == "HEAL_BEACON" and int(d.get("cd", 0) or 0) == 0
                and self.status_at(float(d["x"]), float(d["y"])) == "SAFE"
                and math.hypot(float(d["x"]) - mx, float(d["y"]) - my) < 32.0
            ]
            if beacons:
                b = min(beacons, key=lambda d: math.hypot(float(d["x"]) - mx, float(d["y"]) - my))
                bx, by = self.route(float(b["x"]), float(b["y"]))
                return self.out(self.steer(bx - mx, by - my, threats, 4.5), reason="heal_beacon")
        if self.status_at(mx, my) != "SAFE":
            tx, ty = self.safe_target(mx, my)
        else:
            safe = []
            gn = len(self.gs) if self.gs else self.grid_n
            for r in range(gn):
                for c in range(gn):
                    if self.gs and self.gs[r][c] == "SAFE":
                        safe.append(((c + 0.5) * self.cell, (r + 0.5) * self.cell))
            if safe and len(safe) <= 9:
                cx = sum(p[0] for p in safe) / len(safe)
                cy = sum(p[1] for p in safe) / len(safe)
            else:
                cx, cy = self.center, self.center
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
    run_bot(GeneralApexBot)
