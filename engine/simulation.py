from __future__ import annotations

import math
import random
from collections import deque
from dataclasses import dataclass
from typing import Any, Callable

from engine.map_5x5 import ArenaMap, CELL_SIZE, GRID_N, MAP_SIZE, ZONE_LAYOUT, generate_arena_map
from engine.models import (
    ActionType,
    Airdrop,
    AttackMode,
    BotAction,
    Device,
    Driver,
    Element,
    Fighter,
    FormState,
    LootDrop,
    Monster,
    Obstacle,
    Projectile,
    StatusType,
    TerrainPatch,
    ZLayer,
)
from engine.pools import (
    ARMOR_POOL,
    FINISHER_POOL,
    POWER_POOL,
    get_drawable_armors,
    get_drawable_finishers,
    get_starter_powers,
)

TICK_RATE = 20
HUMAN_DELAY_TICKS = 3  # 150ms 模擬人腦延遲
RETRANSFORM_THRESHOLD = 60.0  # 解除變身後須回復至 60% 方可再度變身
BASE_VISION = 36.0
AIR_VISION = 52.0
MAX_MATCH_TICKS = 18000  # 15 分鐘 (20 Tick/s)

HIGH_TIER_ARMORS = [aid for aid, a in ARMOR_POOL.items() if a.tier >= 3]
HIGH_TIER_FINISHERS = [fid for fid, f in FINISHER_POOL.items() if f.is_high_tier]
NON_NONE_ELEMENTS = [Element.FIRE, Element.WATER, Element.ELECTRIC, Element.WIND, Element.ICE]


@dataclass
class SimEvent:
    tick: int
    kind: str
    message: str
    x: float = 0.0
    y: float = 0.0
    color: str = "#ffffff"


class GameSimulation:
    def __init__(
        self,
        num_fighters: int = 6,
        schedule_mode: str = "COMPACT",
        seed: int = 42,
        human_delay_ticks: int = HUMAN_DELAY_TICKS,
        bot_factories: list[tuple[str, Callable[[dict[str, Any]], BotAction]]] | None = None,
    ) -> None:
        self.rng = random.Random(seed)
        self.tick = 0
        self.schedule_mode = schedule_mode
        self.human_delay_ticks = max(0, human_delay_ticks)
        self.arena: ArenaMap = generate_arena_map(schedule_mode=schedule_mode, seed=seed)

        self.fighters: list[Fighter] = []
        self.fighter_by_id: dict[str, Fighter] = {}
        self.bot_callbacks: dict[str, Callable[[dict[str, Any]], BotAction]] = {}
        self.obs_queues: dict[str, deque[dict[str, Any]]] = {}
        self.human_action_override: dict[str, BotAction] = {}

        self.projectiles: list[Projectile] = []
        self.loot_drops: list[LootDrop] = []
        self.airdrops: list[Airdrop] = []
        self.events: deque[SimEvent] = deque(maxlen=60)
        self.vfx_queue: list[dict[str, Any]] = []

        self.boss_spawned = False
        self.boss_spawn_tick = 4800  # 固定第 4 分鐘刷新，整局只刷一次
        self.next_airdrop_tick = 2400  # 第 2 分鐘起每 90 秒一次空投
        self.collapse_phase = 0
        self.collapse_interval_ticks = 1800 if schedule_mode == "STANDARD" else 1200  # 90s / 60s 一波
        self.collapse_warning_ticks = 300  # 15 秒廣播倒數
        self.next_collapse_tick = 1800
        self.eliminated_counter = 0
        self.winner_id: str | None = None
        self.time_freeze_owner: str | None = None
        self.time_freeze_ticks = 0

        self._id_seq = 0
        self._init_fighters(num_fighters, bot_factories)

    def _next_id(self, prefix: str) -> str:
        self._id_seq += 1
        return f"{prefix}_{self._id_seq}"

    def _find_safe_spawn(self, x: float, y: float) -> tuple[float, float]:
        x = max(6.0, min(MAP_SIZE - 6.0, x))
        y = max(6.0, min(MAP_SIZE - 6.0, y))
        if not self._is_blocked(x, y, ZLayer.GROUND):
            return x, y
        for radius in (4.0, 8.0, 14.0, 20.0):
            for deg in range(0, 360, 45):
                rad = math.radians(deg)
                cx = max(6.0, min(MAP_SIZE - 6.0, x + math.cos(rad) * radius))
                cy = max(6.0, min(MAP_SIZE - 6.0, y + math.sin(rad) * radius))
                if not self._is_blocked(cx, cy, ZLayer.GROUND):
                    return cx, cy
        return x, y

    def _init_fighters(
        self,
        num_fighters: int,
        bot_factories: list[tuple[str, Callable[[dict[str, Any]], BotAction]]] | None,
    ) -> None:
        starter_powers = get_starter_powers()
        starter_armors = get_drawable_armors(include_high=False)
        starter_finishers = get_drawable_finishers(include_high=False)
        for i in range(num_fighters):
            angle = (2 * math.pi * i) / max(1, num_fighters)
            sx = MAP_SIZE * 0.5 + math.cos(angle) * (MAP_SIZE * 0.36)
            sy = MAP_SIZE * 0.5 + math.sin(angle) * (MAP_SIZE * 0.36)
            sx, sy = self._find_safe_spawn(sx, sy)

            if bot_factories and i < len(bot_factories):
                bname, cb = bot_factories[i]
            else:
                bname, cb = f"Bot-{i + 1}", (lambda _obs: BotAction())

            fid = f"f_{i + 1}"
            p_choice = self.rng.choice(starter_powers)
            a_choice = self.rng.choice(starter_armors)
            f_choice = self.rng.choice(starter_finishers)

            fighter = Fighter(
                id=fid,
                name=bname,
                x=sx,
                y=sy,
                driver=Driver(
                    equipped_power=p_choice,
                    equipped_armors=[a_choice],
                    equipped_finishers=[f_choice],
                ),
            )
            self.fighters.append(fighter)
            self.fighter_by_id[fid] = fighter
            self.bot_callbacks[fid] = cb
            self.obs_queues[fid] = deque()

    def add_event(self, kind: str, message: str, x: float = 250.0, y: float = 250.0, color: str = "#ffffff") -> None:
        self.events.append(SimEvent(tick=self.tick, kind=kind, message=message, x=x, y=y, color=color))

    def set_human_control(self, fighter_id: str | None) -> None:
        for f in self.fighters:
            f.is_human_controlled = (f.id == fighter_id)

    def submit_human_action(self, fighter_id: str, action: BotAction) -> None:
        self.human_action_override[fighter_id] = action

    def is_finished(self) -> bool:
        alive = sum(1 for f in self.fighters if f.form != FormState.ELIMINATED)
        return alive <= 1 or self.tick >= MAX_MATCH_TICKS

    def step(self) -> None:
        if self.is_finished():
            return
        self.tick += 1
        if self.vfx_queue:
            kept_vfx = []
            for v in self.vfx_queue:
                if v["ttl"] > 1:
                    v["ttl"] -= 1
                    kept_vfx.append(v)
            self.vfx_queue = kept_vfx

        # 處理時間暫停規則（例如神之御數）
        if self.time_freeze_ticks > 0:
            self.time_freeze_ticks -= 1
            if self.time_freeze_ticks == 0:
                self.time_freeze_owner = None

        # 1. 更新 N 宮格縮圈、Boss 刷新、定時空投與地形裝置
        if self.time_freeze_ticks == 0:
            self._update_collapse()
            self._update_boss_and_airdrops()
            self._update_terrains_and_devices()

        # 2. 收集每個存活角色的觀測與指令（含模擬人腦延遲）
        actions: dict[str, BotAction] = {}
        for f in self.fighters:
            if f.form == FormState.ELIMINATED:
                continue
            if self.time_freeze_ticks > 0 and f.id != self.time_freeze_owner:
                actions[f.id] = BotAction()
                continue

            if f.is_human_controlled:
                actions[f.id] = self.human_action_override.pop(f.id, BotAction())
            else:
                obs = self.build_observation(f)
                q = self.obs_queues[f.id]
                q.append(obs)
                if len(q) > self.human_delay_ticks:
                    delayed_obs = q.popleft()
                    try:
                        actions[f.id] = self.bot_callbacks[f.id](delayed_obs)
                    except Exception:
                        actions[f.id] = BotAction()
                else:
                    actions[f.id] = BotAction()

        # 3. 更新參賽者狀態、能量循環、移動與動作執行
        for f in self.fighters:
            if f.form == FormState.ELIMINATED:
                continue
            if self.time_freeze_ticks > 0 and f.id != self.time_freeze_owner:
                continue
            f.survived_ticks += 1
            self._update_fighter_tick(f, actions.get(f.id, BotAction()))

        # 4. 更新飛行道具與碰撞推擠
        self._update_projectiles()
        self._resolve_fighter_collisions()

        # 5. 更新 PvE 怪物行動
        if self.time_freeze_ticks == 0:
            self._update_monsters()

        # 6. 檢查勝負
        alive = [f for f in self.fighters if f.form != FormState.ELIMINATED]
        if len(alive) == 1:
            self.winner_id = alive[0].id

    # ------------------------------------------------------------------
    # 統計計算、碰撞幾何與數值輔助
    # ------------------------------------------------------------------
    def _armor_stats(self, f: Fighter) -> dict[str, float]:
        armors = [ARMOR_POOL[aid] for aid in f.driver.equipped_armors if aid in ARMOR_POOL]
        if not armors:
            return {"atk_bonus": 0.0, "def_bonus": 0.0, "speed_bonus": 0.0}
        # 多槽位裝備時，能力額外倍率採平均計算
        n = len(armors)
        return {
            "atk_bonus": sum(a.atk_bonus for a in armors) / n,
            "def_bonus": sum(a.def_bonus for a in armors) / n,
            "speed_bonus": sum(a.speed_bonus for a in armors) / n,
        }

    def _effective_power_mult(self, f: Fighter) -> float:
        base = 1.0 + (f.driver.power_level - 1) * 0.14
        if f.driver.special_form_active:
            p = POWER_POOL[f.driver.equipped_power]
            return base * p.special_form_power_mult
        return base

    def _cooldown_scale(self, f: Fighter) -> float:
        p = POWER_POOL[f.driver.equipped_power]
        lvl_scale = max(0.75, 1.0 - (f.driver.power_level - 1) * 0.08)
        return p.cooldown_mult * lvl_scale

    def _primary_weapon_armor(self, f: Fighter) -> str | None:
        for aid in f.driver.equipped_armors:
            if aid in ARMOR_POOL and ARMOR_POOL[aid].changes_basic_attack:
                return aid
        return None

    def _has_z_mobility(self, f: Fighter) -> bool:
        p = POWER_POOL[f.driver.equipped_power]
        if p.grants_z_mobility:
            return True
        return any(ARMOR_POOL[aid].grants_z_mobility for aid in f.driver.equipped_armors if aid in ARMOR_POOL)

    def _vision_radius(self, f: Fighter) -> float:
        p = POWER_POOL[f.driver.equipped_power]
        base = AIR_VISION if f.z_layer == ZLayer.AIR else BASE_VISION
        return base + p.vision_bonus

    def _has_xray(self, f: Fighter) -> float:
        p = POWER_POOL[f.driver.equipped_power]
        xray = p.xray_radius * (1.5 if f.driver.special_form_active else 1.0)
        if p.id == "silent_eagle" and f.driver.special_form_active and f.z_layer == ZLayer.AIR:
            xray = max(xray, self._vision_radius(f))
        if any(ARMOR_POOL[aid].grants_xray for aid in f.driver.equipped_armors if aid in ARMOR_POOL):
            xray = max(xray, self._vision_radius(f))
        return xray

    def _is_stealthed(self, f: Fighter) -> bool:
        if f.stealth_ticks > 0:
            return True
        p = POWER_POOL[f.driver.equipped_power]
        if p.stealth_in_grass and f.z_layer == ZLayer.GROUND:
            for ter in self.arena.terrains:
                if ter.kind == "GRASS":
                    dx = f.x - ter.x
                    dy = f.y - ter.y
                    if dx * dx + dy * dy <= ter.radius * ter.radius:
                        return True
        return False

    def _is_blocked(self, px: float, py: float, z_layer: ZLayer, ignore_low: bool = False) -> bool:
        skip_low = ignore_low or (z_layer == ZLayer.AIR)
        for obs in self.arena.obstacles:
            if skip_low and not obs.is_high:
                continue
            if abs(px - obs.x) <= obs.width * 0.5 + 0.7 and abs(py - obs.y) <= obs.height * 0.5 + 0.7:
                return True
        return False

    def _displace_fighter(
        self,
        f: Fighter,
        dx: float,
        dy: float,
        ignore_low: bool = False,
        slide: bool = True,
    ) -> bool:
        """安全位移輔助：分段碰撞檢測，防止任何突進/閃避/擊退穿牆卡死，並回傳是否撞牆。"""
        dist = math.hypot(dx, dy)
        if dist < 1e-4:
            return False
        steps = max(1, int(math.ceil(dist / 0.6)))
        sx = dx / steps
        sy = dy / steps
        hit_wall = False
        for _ in range(steps):
            cand_x = max(2.0, min(MAP_SIZE - 2.0, f.x + sx))
            cand_y = max(2.0, min(MAP_SIZE - 2.0, f.y + sy))
            if slide:
                moved_any = False
                if not self._is_blocked(cand_x, f.y, f.z_layer, ignore_low=ignore_low):
                    f.x = cand_x
                    moved_any = True
                else:
                    hit_wall = True
                if not self._is_blocked(f.x, cand_y, f.z_layer, ignore_low=ignore_low):
                    f.y = cand_y
                    moved_any = True
                else:
                    hit_wall = True
                if not moved_any:
                    break
            else:
                if self._is_blocked(cand_x, cand_y, f.z_layer, ignore_low=ignore_low):
                    hit_wall = True
                    break
                f.x = cand_x
                f.y = cand_y
        return hit_wall

    def _line_blocked_by_obstacle(self, x1: float, y1: float, x2: float, y2: float, high_only: bool = True) -> bool:
        min_x = min(x1, x2)
        max_x = max(x1, x2)
        min_y = min(y1, y2)
        max_y = max(y1, y2)
        candidates = []
        for obs in self.arena.obstacles:
            if high_only and not obs.is_high:
                continue
            hw = obs.width * 0.5
            hh = obs.height * 0.5
            if obs.x + hw < min_x or obs.x - hw > max_x or obs.y + hh < min_y or obs.y - hh > max_y:
                continue
            candidates.append(obs)
        if not candidates:
            return False

        steps = 8
        for s in range(1, steps):
            t = s / steps
            px = x1 + (x2 - x1) * t
            py = y1 + (y2 - y1) * t
            for obs in candidates:
                if abs(px - obs.x) <= obs.width * 0.5 and abs(py - obs.y) <= obs.height * 0.5:
                    return True
        return False

    def _damage_obstacles_in_area(
        self,
        cx: float,
        cy: float,
        radius: float,
        dmg: float,
        destruct_mult: float = 1.0,
        force_destroy: bool = False,
    ) -> None:
        if dmg <= 0.0 and not force_destroy:
            return
        removed = []
        for obs in self.arena.obstacles:
            if not obs.destructible:
                continue
            near_x = max(obs.x - obs.width * 0.5, min(cx, obs.x + obs.width * 0.5))
            near_y = max(obs.y - obs.height * 0.5, min(cy, obs.y + obs.height * 0.5))
            dx = cx - near_x
            dy = cy - near_y
            if dx * dx + dy * dy <= radius * radius:
                obs.hp = 0.0 if force_destroy else (obs.hp - dmg * destruct_mult)
                if obs.hp <= 0.0:
                    removed.append(obs)
        for obs in removed:
            self.arena.obstacles.remove(obs)
            self.add_event("DESTRUCT", "可破壞掩體遭擊碎！", obs.x, obs.y, "#cbd5e1")

    # ------------------------------------------------------------------
    # 受限視野觀測輸出（含掩體與地形，供 AI Bot 進行戰術與避障決策）
    # ------------------------------------------------------------------
    def build_observation(self, f: Fighter) -> dict[str, Any]:
        vis_r = self._vision_radius(f)
        vis_r2 = vis_r * vis_r
        xray_r = self._has_xray(f)

        visible_fighters = []
        for other in self.fighters:
            if other.id == f.id or other.form == FormState.ELIMINATED:
                continue
            dx = other.x - f.x
            dy = other.y - f.y
            d2 = dx * dx + dy * dy
            if d2 > vis_r2:
                continue
            d = math.sqrt(d2)
            # 隱身檢查：草叢潛行或光學迷彩可避開常規視野（透視可看穿）
            if self._is_stealthed(other) and d > xray_r:
                if other.stealth_ticks > 0 or d > 8.0:
                    continue
            blocked = self._line_blocked_by_obstacle(f.x, f.y, other.x, other.y, high_only=True)
            if blocked and d > xray_r:
                continue
            low_fx = other.is_low_energy_fx
            if other.driver.equipped_power == "invisible" and other.driver.special_form_active and other.stealth_ticks > 0:
                low_fx = False
            visible_fighters.append({
                "id": other.id,
                "name": other.name,
                "x": round(other.x, 2),
                "y": round(other.y, 2),
                "z_layer": int(other.z_layer),
                "form": other.form.value,
                "low_energy_fx": low_fx,
                "switching": other.switching_ticks > 0,
                "defending": other.defend_ticks > 0,
                "armors": list(other.driver.equipped_armors),
                "power": other.driver.equipped_power,
                "special_form": other.driver.special_form_active,
                "statuses": [s.value for s in other.statuses.keys()],
            })

        visible_monsters = []
        for m in self.arena.monsters:
            if m.hp <= 0:
                continue
            dx = m.x - f.x
            dy = m.y - f.y
            if dx * dx + dy * dy <= vis_r2:
                visible_monsters.append({
                    "id": m.id,
                    "is_boss": m.is_boss,
                    "x": round(m.x, 2),
                    "y": round(m.y, 2),
                    "hp": round(m.hp, 1),
                    "max_hp": m.max_hp,
                })

        visible_drops = [
            {"id": d.id, "kind": d.kind, "item_id": d.item_id, "x": round(d.x, 2), "y": round(d.y, 2)}
            for d in self.loot_drops
            if (d.x - f.x) ** 2 + (d.y - f.y) ** 2 <= vis_r2
        ]
        visible_devices = [
            {"id": dev.id, "kind": dev.kind, "x": round(dev.x, 2), "y": round(dev.y, 2), "triggered": dev.triggered}
            for dev in self.arena.devices
            if (dev.x - f.x) ** 2 + (dev.y - f.y) ** 2 <= vis_r2
        ]
        vm_r2 = (vis_r * 1.4) ** 2
        visible_vms = [
            {"id": vm.id, "x": round(vm.x, 2), "y": round(vm.y, 2)}
            for vm in self.arena.vending_machines
            if (vm.x - f.x) ** 2 + (vm.y - f.y) ** 2 <= vm_r2
        ]
        visible_obstacles = [
            {
                "id": o.id,
                "x": round(o.x, 2),
                "y": round(o.y, 2),
                "w": o.width,
                "h": o.height,
                "is_high": o.is_high,
                "destructible": o.destructible,
                "hp": round(o.hp, 1),
            }
            for o in self.arena.obstacles
            if (o.x - f.x) ** 2 + (o.y - f.y) ** 2 <= (vis_r + max(o.width, o.height) * 0.5) ** 2
        ]
        visible_terrains = [
            {"id": t.id, "kind": t.kind, "x": round(t.x, 2), "y": round(t.y, 2), "r": t.radius}
            for t in self.arena.terrains
            if (t.x - f.x) ** 2 + (t.y - f.y) ** 2 <= (vis_r + t.radius) ** 2
        ]

        return {
            "tick": self.tick,
            "map_size": MAP_SIZE,
            "cell_size": CELL_SIZE,
            "self": {
                "id": f.id,
                "x": round(f.x, 2),
                "y": round(f.y, 2),
                "z_layer": int(f.z_layer),
                "form": f.form.value,
                "energy": round(f.energy, 2),
                "max_energy": f.max_energy,
                "finisher_slots_energy": round(f.finisher_slots_energy, 2),
                "max_finisher_slots_energy": f.max_finisher_slots_energy,
                "coins": f.coins,
                "attack_mode": f.attack_mode.value,
                "power": f.driver.equipped_power,
                "power_level": f.driver.power_level,
                "special_form_unlocked": f.driver.special_form_unlocked,
                "special_form_active": f.driver.special_form_active,
                "armors": list(f.driver.equipped_armors),
                "finishers": list(f.driver.equipped_finishers),
                "armor_slots": f.driver.armor_slots,
                "finisher_slots": f.driver.finisher_slots,
                "bag_powers": list(f.bag_powers),
                "bag_armors": list(f.bag_armors),
                "bag_finishers": list(f.bag_finishers),
                "has_final_enhancer": f.has_final_enhancer,
                "has_z_mobility": self._has_z_mobility(f),
                "enchant_charges": f.enchant_charges,
                "defending": f.defend_ticks > 0,
                "stealthed": self._is_stealthed(f),
                "statuses": [s.value for s in f.statuses.keys()],
                "cooldowns": {
                    "attack": f.attack_cd,
                    "dodge": f.dodge_cd,
                    "power_active": f.power_active_cd,
                    "finisher": f.finisher_cd,
                    "armor_special": f.armor_special_cd,
                },
            },
            "visible_fighters": visible_fighters,
            "visible_monsters": visible_monsters,
            "visible_drops": visible_drops,
            "visible_devices": visible_devices,
            "visible_vending_machines": visible_vms,
            "visible_obstacles": visible_obstacles,
            "visible_terrains": visible_terrains,
            "airdrops": [
                {"id": a.id, "x": a.x, "y": a.y, "eta_ticks": a.eta_ticks, "landed": a.landed}
                for a in self.airdrops
            ],
            "grid_status": [list(row) for row in self.arena.grid_status],
            "grid_countdown": [list(row) for row in self.arena.grid_countdown],
        }

    # ------------------------------------------------------------------
    # 參賽者 Tick 更新與動作執行
    # ------------------------------------------------------------------
    def _update_fighter_tick(self, f: Fighter, act: BotAction) -> None:
        # 記錄 2 秒歷史快照（供時間之力回溯使用）
        if f.driver.equipped_power == "time_power":
            f.history_ring.append((f.x, f.y, f.energy))
            if len(f.history_ring) > 40:
                f.history_ring.pop(0)

        # 1. 冷卻與無敵/狀態計時倒數
        for attr in (
            "invuln_ticks",
            "defend_ticks",
            "stealth_ticks",
            "super_armor_ticks",
            "overdrive_ticks",
            "dodge_cd",
            "attack_cd",
            "power_active_cd",
            "finisher_cd",
            "armor_special_cd",
        ):
            val = getattr(f, attr)
            if val > 0:
                setattr(f, attr, val - 1)

        # Z 軸滯空倒數（落地時若重疊於矮掩體上則安全推出，避免卡死）
        if f.z_layer == ZLayer.AIR:
            if f.z_air_timer > 0:
                f.z_air_timer -= 1
            if f.z_air_timer <= 0:
                f.z_layer = ZLayer.GROUND
                if self._is_blocked(f.x, f.y, ZLayer.GROUND):
                    f.x, f.y = self._find_safe_spawn(f.x, f.y)

        # 2. 異常狀態更新（含聖潔盔甲自動淨化）
        self._process_statuses(f)

        # 3. 變身與肉身能量循環
        p_def = POWER_POOL[f.driver.equipped_power]
        if f.form == FormState.TRANSFORMED:
            drain = (1.5 / TICK_RATE) * p_def.drain_mult
            if p_def.id == "water_dragon" and StatusType.WET in f.statuses:
                drain *= 0.8
            if f.overdrive_ticks > 0:
                drain *= 1.35
            if f.driver.special_form_active:
                drain *= p_def.special_form_drain_mult
            if StatusType.BURN in f.statuses:
                drain *= 1.65
            f.energy = max(0.0, f.energy - drain)
            # 必殺槽微幅緩回（電路/引擎特殊形態加速）
            fin_regen = 0.0025 if p_def.id in ("circuit", "engine_core") else 0.0008
            if f.finisher_slots_energy < f.max_finisher_slots_energy:
                f.finisher_slots_energy = min(f.max_finisher_slots_energy, f.finisher_slots_energy + fin_regen)
            if f.energy <= 0.0:
                self._force_revert_to_human(f, "能量耗盡")
        elif f.form == FormState.HUMAN:
            regen = (20.0 / TICK_RATE) * p_def.human_regen_mult
            f.energy = min(f.max_energy, f.energy + regen)

        # 檢查所在宮格是否已掉落
        r, c = self.arena.cell_of(f.x, f.y)
        if self.arena.grid_status[r][c] == "DROPPED" and f.z_layer == ZLayer.GROUND:
            self._eliminate_fighter(f, None, "宮格崩落淘汰")
            return

        # 若處於麻痺、凍結、睡眠、暈眩則無法執行自主操作
        if any(s in f.statuses for s in (StatusType.PARALYZE, StatusType.FREEZE, StatusType.SLEEP, StatusType.STUN)):
            f.switching_ticks = 0
            f.pending_switch_action = None
            return

        # 4. 處理正在進行中的切換 Armor 讀條
        if f.switching_ticks > 0:
            f.switching_ticks -= 1
            if f.switching_ticks == 0 and f.pending_switch_action:
                self._complete_switch_armor(f, f.pending_switch_action)
                f.pending_switch_action = None
            return

        # 5. 移動計算
        if act.aim_x != 0.0 or act.aim_y != 0.0:
            alen = math.hypot(act.aim_x, act.aim_y)
            f.facing_x = act.aim_x / alen
            f.facing_y = act.aim_y / alen

        prev_x, prev_y = f.x, f.y
        self._move_fighter(f, act.move_x, act.move_y)
        if math.hypot(act.move_x, act.move_y) > 0.1 and math.hypot(f.x - prev_x, f.y - prev_y) < 0.05:
            f.stuck_move_ticks += 1

        # 記錄動作分布
        aname = act.action.value
        f.action_counts[aname] = f.action_counts.get(aname, 0) + 1

        # 6. 地形接觸判定（水窪潮濕、火海灼燒、毒霧中毒）
        self._apply_terrain_effects(f)

        # 7. 執行主動指令
        self._execute_action(f, act)

    def _apply_status(self, f: Fighter, status: StatusType, duration: int) -> None:
        p_def = POWER_POOL[f.driver.equipped_power]
        # 完美獅子特殊形態免疫低階控場
        if p_def.id == "perfect_lion" and f.driver.special_form_active and status in (StatusType.POISON, StatusType.STUN):
            return
        # 聖潔盔甲自動淨化（消耗 0.5 必殺槽）
        if (
            status in (StatusType.PARALYZE, StatusType.FREEZE, StatusType.SLEEP, StatusType.POISON, StatusType.STUN)
            and "holy_armor" in f.driver.equipped_armors
            and f.finisher_slots_energy >= 0.5
        ):
            f.finisher_slots_energy -= 0.5
            self.add_event("CLEANSE", f"{f.name} 聖潔盔甲淨化了 {status.value}！", f.x, f.y, "#fef08a")
            return
        adj_dur = max(1, int(duration * p_def.status_dur_mult))
        f.statuses[status] = max(f.statuses.get(status, 0), adj_dur)

    def _process_statuses(self, f: Fighter) -> None:
        expired = []
        for s, t in f.statuses.items():
            if t <= 1:
                expired.append(s)
            else:
                f.statuses[s] = t - 1
        for s in expired:
            del f.statuses[s]

        # 中毒獨立作用：緩速與延長冷卻
        if StatusType.POISON in f.statuses and self.tick % 4 == 0:
            if f.finisher_cd > 0:
                f.finisher_cd += 1
            if f.armor_special_cd > 0:
                f.armor_special_cd += 1

    def _move_fighter(self, f: Fighter, mx: float, my: float) -> None:
        mag = math.hypot(mx, my)
        if mag < 1e-4:
            return
        nx, ny = mx / mag, my / mag
        p_def = POWER_POOL[f.driver.equipped_power]
        a_stats = self._armor_stats(f)

        base_speed = 11.5 / TICK_RATE
        mult = p_def.speed_mult + a_stats["speed_bonus"]
        if f.z_layer == ZLayer.AIR:
            mult *= 1.25 if p_def.id == "fire_bird" else 1.20
        if f.form == FormState.HUMAN:
            mult *= 1.15
        if f.defend_ticks > 0:
            mult *= 0.45
        if f.overdrive_ticks > 0:
            mult *= 1.30
        if p_def.id == "water_dragon" and StatusType.WET in f.statuses:
            mult *= 1.18
        if p_def.id == "forest_cat" and self._is_stealthed(f):
            mult *= 1.18
        if StatusType.POISON in f.statuses:
            mult *= 0.72

        step_dist = base_speed * mult
        self._displace_fighter(f, nx * step_dist, ny * step_dist, slide=True)

    def _apply_terrain_effects(self, f: Fighter) -> None:
        if f.z_layer == ZLayer.AIR:
            return
        for ter in self.arena.terrains:
            dx = f.x - ter.x
            dy = f.y - ter.y
            if dx * dx + dy * dy <= ter.radius * ter.radius:
                if ter.kind == "WATER":
                    self._apply_status(f, StatusType.WET, 60)
                elif ter.kind == "FIRE":
                    self._apply_status(f, StatusType.BURN, 50)
                    self._apply_damage(f, 0.35, None, Element.FIRE)
                elif ter.kind == "POISON_CLOUD":
                    self._apply_status(f, StatusType.POISON, 60)
                    self._apply_damage(f, 0.25, None, Element.NONE)

    def _execute_action(self, f: Fighter, act: BotAction) -> None:
        atype = act.action
        if atype == ActionType.NONE:
            return

        if atype == ActionType.TRANSFORM:
            if f.form == FormState.HUMAN and f.energy >= RETRANSFORM_THRESHOLD:
                f.form = FormState.TRANSFORMED
                f.invuln_ticks = 16  # 變身無敵保護
                f.finisher_slots_energy = f.max_finisher_slots_energy  # 變身回滿必殺槽
                self.add_event("TRANSFORM", f"{f.name} 變身成功（無敵保護）", f.x, f.y, "#38bdf8")
            return

        if atype == ActionType.ACTIVATE_SPECIAL_FORM:
            if f.form == FormState.TRANSFORMED and f.driver.special_form_unlocked and not f.driver.special_form_active:
                f.driver.special_form_active = True
                f.invuln_ticks = 18  # 強化型態視同變身，有無敵
                self.add_event("SPECIAL_FORM", f"{f.name} 解鎖特殊形態！", f.x, f.y, "#facc15")
            return

        if atype == ActionType.SWAP_POWER:
            if act.item_id in f.bag_powers and act.item_id in POWER_POOL:
                f.bag_powers.remove(act.item_id)
                f.bag_powers.append(f.driver.equipped_power)
                f.driver.equipped_power = act.item_id
                f.driver.power_level = 1
                f.driver.special_form_unlocked = False
                f.driver.special_form_active = False
                # 更換 Power 強制解除變身退回肉身
                if f.form == FormState.TRANSFORMED:
                    self._force_revert_to_human(f, "更換 Power 解除變身")
            return

        if atype == ActionType.INTERACT:
            self._handle_interact(f, act)
            return

        if f.form != FormState.TRANSFORMED:
            return

        cd_scale = self._cooldown_scale(f)

        if atype == ActionType.DEFEND:
            f.defend_ticks = 10
            return

        if atype == ActionType.DODGE and f.dodge_cd == 0:
            p_def = POWER_POOL[f.driver.equipped_power]
            f.invuln_ticks = 9 if p_def.id in ("forest_cat", "mind_read") else 7
            f.dodge_cd = max(8, int(28 * p_def.dodge_cd_mult * cd_scale))
            self._displace_fighter(f, f.facing_x * 3.5, f.facing_y * 3.5, slide=True)

        elif atype == ActionType.SWITCH_ATTACK_MODE:
            order = [AttackMode.BASIC, AttackMode.ARMOR, AttackMode.POWER]
            idx = order.index(f.attack_mode)
            f.attack_mode = order[(idx + 1) % 3]

        elif atype == ActionType.SWAP_ARMOR:
            if act.item_id in f.bag_armors and act.item_id in ARMOR_POOL:
                f.switching_ticks = 6  # 切換讀條，期間被打會中斷並暈眩
                f.pending_switch_action = {"slot": act.slot_index, "item_id": act.item_id}

        elif atype == ActionType.SWAP_FINISHER:
            if act.item_id in f.bag_finishers and act.item_id in FINISHER_POOL:
                slot = max(0, min(f.driver.finisher_slots - 1, act.slot_index))
                if slot < len(f.driver.equipped_finishers):
                    old = f.driver.equipped_finishers[slot]
                    f.driver.equipped_finishers[slot] = act.item_id
                    f.bag_finishers.remove(act.item_id)
                    f.bag_finishers.append(old)
                else:
                    f.driver.equipped_finishers.append(act.item_id)
                    f.bag_finishers.remove(act.item_id)

        elif atype == ActionType.Z_MOBILITY:
            if self._has_z_mobility(f):
                f.z_layer = ZLayer.AIR
                f.z_air_timer = 65 if f.driver.equipped_power == "silent_eagle" else 55

        elif atype == ActionType.POWER_ACTIVE and f.power_active_cd == 0:
            self._trigger_power_active(f)

        elif atype == ActionType.ARMOR_SPECIAL and f.armor_special_cd == 0:
            self._trigger_armor_special(f)

        elif atype == ActionType.ATTACK and f.attack_cd == 0:
            f.stealth_ticks = 0
            self._perform_attack(f)

        elif atype == ActionType.FINISHER and f.finisher_cd == 0:
            f.stealth_ticks = 0
            self._perform_finisher(f, act.slot_index)

    def _complete_switch_armor(self, f: Fighter, payload: dict[str, Any]) -> None:
        item_id = payload["item_id"]
        slot = max(0, min(f.driver.armor_slots - 1, int(payload.get("slot", 0))))
        if item_id not in f.bag_armors:
            return
        f.bag_armors.remove(item_id)
        if slot < len(f.driver.equipped_armors):
            old = f.driver.equipped_armors[slot]
            f.driver.equipped_armors[slot] = item_id
            f.bag_armors.append(old)
        else:
            f.driver.equipped_armors.append(item_id)

    def _trigger_power_active(self, f: Fighter) -> None:
        p = POWER_POOL[f.driver.equipped_power]
        f.power_active_cd = max(20, int(p.active_cooldown * self._cooldown_scale(f)))

        if p.id == "fire_bird":
            f.z_layer = ZLayer.AIR
            f.z_air_timer = 70 if f.driver.special_form_active else 60
            self.arena.terrains.append(TerrainPatch(self._next_id("ter"), "FIRE", f.x, f.y, 2.8, ttl_ticks=80))
        elif p.id == "wood_turtle":
            f.super_armor_ticks = 45
            f.defend_ticks = 45
            for other in self.fighters:
                if other.id != f.id and other.form != FormState.ELIMINATED:
                    if math.hypot(other.x - f.x, other.y - f.y) <= 5.5:
                        self._add_sleep_progress(other, 55.0)
        elif p.id == "earth_dragon":
            wx = max(3.0, min(MAP_SIZE - 3.0, f.x + f.facing_x * 3.5))
            wy = max(3.0, min(MAP_SIZE - 3.0, f.y + f.facing_y * 3.5))
            new_obs = Obstacle(self._next_id("obs"), wx, wy, 4.0, 2.5, is_high=False, destructible=True, hp=80.0)
            self.arena.obstacles.append(new_obs)
            # 確保岩壁隆起不會把任何角色卡在掩體內部
            for other in self.fighters:
                if other.form != FormState.ELIMINATED and other.z_layer == ZLayer.GROUND:
                    if abs(other.x - new_obs.x) <= new_obs.width * 0.5 + 0.7 and abs(other.y - new_obs.y) <= new_obs.height * 0.5 + 0.7:
                        other.x, other.y = self._find_safe_spawn(other.x, other.y)
        elif p.id == "metal_lion":
            self._aoe_hit(f, f.x, f.y, 6.0, 12.0, Element.NONE, push_force=4.0, is_3d=False, ignores_defense=True)
            for other in self.fighters:
                if other.id != f.id and other.form != FormState.ELIMINATED and math.hypot(other.x - f.x, other.y - f.y) <= 6.0:
                    if other.switching_ticks > 0:
                        other.switching_ticks = 0
                        other.pending_switch_action = None
                        self._apply_status(other, StatusType.STUN, 35)
        elif p.id == "water_dragon":
            self._displace_fighter(f, f.facing_x * 5.5, f.facing_y * 5.5, slide=True)
            self.arena.terrains.append(TerrainPatch(self._next_id("ter"), "WATER", f.x, f.y, 4.5, ttl_ticks=140))
        elif p.id == "invisible":
            f.stealth_ticks = 80
        elif p.id == "stretch":
            self._aoe_hit(f, f.x + f.facing_x * 4.5, f.y + f.facing_y * 4.5, 3.5, 11.0, Element.NONE, push_force=-3.5, is_3d=True)
        elif p.id == "giant_strength":
            self._aoe_hit(f, f.x + f.facing_x * 2.5, f.y + f.facing_y * 2.5, 4.5, 15.0, Element.NONE, push_force=9.0, is_3d=False, destruct_mult=2.5)
        elif p.id == "mind_read":
            for other in self.fighters:
                if other.id != f.id and other.form != FormState.ELIMINATED:
                    if math.hypot(other.x - f.x, other.y - f.y) <= 14.0:
                        self._add_sleep_progress(other, 45.0)
        elif p.id == "blink":
            self._displace_fighter(f, f.facing_x * 9.0, f.facing_y * 9.0, ignore_low=True, slide=True)
            if f.driver.special_form_active:
                f.crit_next_hit = True
        elif p.id == "telekinesis":
            tx = f.x + f.facing_x * 5.0
            ty = f.y + f.facing_y * 5.0
            self._aoe_hit(f, tx, ty, 5.5, 10.0, Element.WIND, push_force=5.5, is_3d=True)
            if f.driver.special_form_active:
                for other in self.fighters:
                    if other.id != f.id and math.hypot(other.x - tx, other.y - ty) <= 5.5:
                        other.z_layer = ZLayer.GROUND
                        other.z_air_timer = 0
        elif p.id == "motor":
            f.overdrive_ticks = 60
        elif p.id == "engine_core":
            if f.coins >= 10:
                f.coins -= 10
                f.energy = min(f.max_energy, f.energy + 30.0)
            else:
                f.energy = min(f.max_energy, f.energy + 15.0)
        elif p.id == "iron_shell":
            f.super_armor_ticks = 50
            f.defend_ticks = 30
        elif p.id == "circuit":
            self._aoe_hit(f, f.x, f.y, 5.5, 11.0, Element.ELECTRIC, push_force=1.5, is_3d=False)
        elif p.id == "forest_cat":
            self._displace_fighter(f, f.facing_x * 5.0, f.facing_y * 5.0, slide=True)
            f.invuln_ticks = max(f.invuln_ticks, 10)
            f.crit_next_hit = True
        elif p.id == "killer_rabbit":
            f.z_layer = ZLayer.AIR
            f.z_air_timer = 30
            self._displace_fighter(f, f.facing_x * 4.5, f.facing_y * 4.5, ignore_low=True, slide=True)
        elif p.id == "silent_eagle":
            if f.finisher_slots_energy >= 0.5:
                f.finisher_slots_energy -= 0.5
                f.z_layer = ZLayer.AIR
                f.z_air_timer = 130 if f.driver.special_form_active else 95
        elif p.id == "deadly_snake":
            self._displace_fighter(f, f.facing_x * 4.5, f.facing_y * 4.5, slide=True)
            self._aoe_hit(f, f.x, f.y, 3.0, 10.0, Element.NONE, push_force=1.0, is_3d=False, status=StatusType.POISON, status_dur=100)
        elif p.id == "bloody_wolf":
            self._displace_fighter(f, f.facing_x * 6.0, f.facing_y * 6.0, slide=True)
            self._aoe_hit(f, f.x, f.y, 3.5, 16.0, Element.NONE, push_force=2.5, is_3d=False)
        elif p.id == "time_power":
            if f.history_ring:
                hx, hy, he = f.history_ring[0]
                if not self._is_blocked(hx, hy, f.z_layer):
                    f.x, f.y = hx, hy
                f.energy = max(f.energy, he)
        elif p.id == "perfect_lion":
            f.statuses.clear()
            self._aoe_hit(f, f.x, f.y, 6.0, 14.0, Element.WIND, push_force=7.0, is_3d=True)
        elif p.id == "chaos_qilin":
            elem = self.rng.choice(NON_NONE_ELEMENTS)
            tx = f.x + f.facing_x * 6.0
            ty = f.y + f.facing_y * 6.0
            self._aoe_hit(f, tx, ty, 5.5, 16.0, elem, push_force=3.5, is_3d=True)
        elif p.id == "absolute_iron":
            self._displace_fighter(f, f.facing_x * 6.5, f.facing_y * 6.5, slide=True)
            self._aoe_hit(f, f.x, f.y, 3.8, 16.0, Element.NONE, push_force=7.0, is_3d=False, destruct_mult=3.0)

    def _trigger_armor_special(self, f: Fighter) -> None:
        cd_scale = self._cooldown_scale(f)
        armors = f.driver.equipped_armors

        if "immortal_rock_shield" in armors and f.finisher_slots_energy >= 0.5:
            f.finisher_slots_energy -= 0.5
            f.invuln_ticks = 24
            f.armor_special_cd = int(80 * cd_scale)
            return
        if "blink_boots" in armors and f.finisher_slots_energy >= 0.5:
            f.finisher_slots_energy -= 0.5
            self._displace_fighter(f, f.facing_x * 8.0, f.facing_y * 8.0, ignore_low=True, slide=True)
            f.armor_special_cd = int(55 * cd_scale)
            return
        if "reflect_cloak" in armors and f.finisher_slots_energy >= 1.0:
            f.finisher_slots_energy -= 1.0
            f.armor_special_cd = int(90 * cd_scale)
            self._aoe_hit(f, f.x, f.y, 5.0, 18.0, Element.WIND, push_force=7.0, is_3d=True)
            return
        if "finisher_sword" in armors and f.finisher_slots_energy >= 1.0:
            f.finisher_slots_energy -= 1.0
            f.armor_special_cd = int(70 * cd_scale)
            self._aoe_hit(f, f.x + f.facing_x * 3.5, f.y + f.facing_y * 3.5, 4.5, 24.0, Element.WIND, push_force=3.5, is_3d=False)
            return
        if "reaper_scythe" in armors and f.finisher_slots_energy >= 1.0:
            f.finisher_slots_energy -= 1.0
            f.armor_special_cd = int(85 * cd_scale)
            for other in self.fighters:
                if other.id != f.id and other.form == FormState.TRANSFORMED and math.hypot(other.x - f.x, other.y - f.y) <= 5.0:
                    if other.is_low_energy_fx:
                        self._force_revert_to_human(other, "必殺鐮刀死神處決")
                    else:
                        self._apply_damage(other, 26.0, f, Element.NONE, push_force=2.0, src_x=f.x, src_y=f.y)
                        f.energy = min(f.max_energy, f.energy + 12.0)
            return
        if "triple_cannon" in armors and f.finisher_slots_energy >= 1.0:
            f.finisher_slots_energy -= 1.0
            f.armor_special_cd = int(95 * cd_scale)
            for offset in (-0.18, 0.0, 0.18):
                ca, sa = math.cos(offset), math.sin(offset)
                vx = f.facing_x * ca - f.facing_y * sa
                vy = f.facing_x * sa + f.facing_y * ca
                self._spawn_projectile(f, 18.0 * self._effective_power_mult(f), Element.FIRE, True, push=3.5, dir_override=(vx, vy))
            return
        if "creation_gauntlet" in armors and f.finisher_slots_energy >= 1.0:
            f.finisher_slots_energy -= 1.0
            f.armor_special_cd = int(90 * cd_scale)
            tx = f.x + f.facing_x * 4.5
            ty = f.y + f.facing_y * 4.5
            self._aoe_hit(f, tx, ty, 4.8, 22.0, Element.NONE, push_force=5.5, is_3d=False, status=StatusType.SLEEP, status_dur=55, destruct_mult=2.5)
            return

    def _perform_attack(self, f: Fighter) -> None:
        p_def = POWER_POOL[f.driver.equipped_power]
        a_stats = self._armor_stats(f)
        power_mult = self._effective_power_mult(f)
        cd_scale = self._cooldown_scale(f)
        if f.overdrive_ticks > 0:
            cd_scale *= 0.72

        mode = f.attack_mode
        weapon_id = self._primary_weapon_armor(f)
        if mode == AttackMode.POWER and not p_def.has_special_attack:
            mode = AttackMode.ARMOR if weapon_id else AttackMode.BASIC
        if mode == AttackMode.ARMOR and not weapon_id:
            mode = AttackMode.BASIC

        enchant_mult = 1.6 if f.enchant_charges > 0 and mode == AttackMode.ARMOR else 1.0
        if enchant_mult > 1.0:
            f.enchant_charges -= 1

        crit_mult = 1.45 if f.crit_next_hit else 1.0
        f.crit_next_hit = False

        # 混沌麒麟被動：攻擊隨機附帶五大元素之一
        extra_elem = self.rng.choice(NON_NONE_ELEMENTS) if p_def.id == "chaos_qilin" else Element.NONE
        if p_def.id == "fire_bird" and f.driver.special_form_active:
            extra_elem = Element.FIRE
        elif p_def.id == "water_dragon":
            extra_elem = Element.WATER

        if mode == AttackMode.POWER:
            f.attack_cd = max(4, int(10 * cd_scale))
            dmg = p_def.special_attack_damage * p_def.atk_mult * power_mult * crit_mult
            elem = p_def.special_attack_element if p_def.special_attack_element != Element.NONE else extra_elem
            if p_def.special_attack_range >= 5.0:
                self._spawn_projectile(f, dmg, elem, p_def.special_attack_3d, push=2.0 * p_def.push_mult)
            else:
                self._melee_hit(f, p_def.special_attack_range + p_def.melee_range_bonus, dmg, elem, push=2.5 * p_def.push_mult)
        elif mode == AttackMode.ARMOR and weapon_id:
            w = ARMOR_POOL[weapon_id]
            f.attack_cd = max(4, int(w.attack_cooldown * cd_scale))
            dmg = w.attack_damage * (p_def.atk_mult + a_stats["atk_bonus"]) * power_mult * enchant_mult * crit_mult
            elem = w.attack_element if w.attack_element != Element.NONE else extra_elem
            if w.attack_range >= 6.0:
                self._spawn_projectile(
                    f,
                    dmg,
                    elem,
                    w.is_3d_ranged,
                    push=w.push_force * p_def.push_mult,
                    sleep_build=w.sleep_build,
                    poison_build=w.poison_build,
                )
            else:
                self._melee_hit(
                    f,
                    w.attack_range + p_def.melee_range_bonus,
                    dmg,
                    elem,
                    push=w.push_force * p_def.push_mult,
                    is_3d=w.is_3d_ranged,
                    destruct_mult=w.destruct_mult,
                    pull_z_down=w.pull_z_down,
                    sleep_build=w.sleep_build,
                    poison_build=w.poison_build,
                )
        else:
            f.attack_cd = max(4, int(9 * cd_scale))
            dmg = 7.5 * (p_def.atk_mult + a_stats["atk_bonus"]) * power_mult * crit_mult
            self._melee_hit(f, 2.5 + p_def.melee_range_bonus, dmg, extra_elem, push=1.5 * p_def.push_mult)

    def _perform_finisher(self, f: Fighter, slot_idx: int) -> None:
        if not f.driver.equipped_finishers:
            return
        idx = max(0, min(len(f.driver.equipped_finishers) - 1, slot_idx))
        fid = f.driver.equipped_finishers[idx]
        fin = FINISHER_POOL.get(fid)
        if not fin or f.finisher_slots_energy < fin.slot_cost:
            return

        f.finisher_slots_energy -= fin.slot_cost
        f.finisher_cd = max(20, int(fin.cooldown * self._cooldown_scale(f)))
        p_mult = self._effective_power_mult(f)

        # 規則技：神之御數（時間暫停 12.3 秒）
        if fin.freeze_time_ticks > 0:
            self.time_freeze_owner = f.id
            self.time_freeze_ticks = fin.freeze_time_ticks
            self.add_event("TIME_FREEZE", f"{f.name} 施放「{fin.name}」時間暫停 12.3 秒！", f.x, f.y, "#a855f7")
            return

        # 規則奇襲：暗殺心法（瞬移至附近敵人身後）
        if fin.id == "assassin_art":
            target = None
            best_d = 18.0
            for other in self.fighters:
                if other.id != f.id and other.form != FormState.ELIMINATED:
                    d = math.hypot(other.x - f.x, other.y - f.y)
                    if d < best_d:
                        best_d = d
                        target = other
            if target:
                bx = target.x - target.facing_x * 1.8
                by = target.y - target.facing_y * 1.8
                if not self._is_blocked(bx, by, f.z_layer):
                    f.x, f.y = bx, by
                self._apply_damage(target, fin.damage * p_mult, f, Element.NONE, push_force=1.5, src_x=f.x, src_y=f.y)
                self.add_event("FINISHER", f"{f.name} 發動「{fin.name}」背刺奇襲！", target.x, target.y, "#f43f5e")
                return

        if fin.is_enchant and self._primary_weapon_armor(f):
            f.enchant_charges += 1

        if fin.jumps_z:
            f.z_layer = ZLayer.AIR
            f.z_air_timer = 20

        if fin.dash_distance > 0.0:
            self._displace_fighter(
                f,
                f.facing_x * fin.dash_distance,
                f.facing_y * fin.dash_distance,
                ignore_low=fin.jumps_z,
                slide=True,
            )

        # 氣功拳：無前搖大型高推擠彈道
        if fin.id == "ki_fist":
            self._spawn_projectile(f, fin.damage * p_mult, fin.element, True, push=fin.push_force, radius=1.5)
            self.add_event("FINISHER", f"{f.name} 施放「{fin.name}」！", f.x, f.y, "#38bdf8")
            return

        # 聖裁：遠距超大範圍光柱
        cast_offset = 14.0 if fin.id == "divine_judgment" else (fin.range_radius * 0.6)
        tx = max(2.0, min(MAP_SIZE - 2.0, f.x + f.facing_x * cast_offset))
        ty = max(2.0, min(MAP_SIZE - 2.0, f.y + f.facing_y * cast_offset))

        if fin.id == "venom_throw":
            self.arena.terrains.append(TerrainPatch(self._next_id("ter"), "POISON_CLOUD", tx, ty, fin.range_radius, ttl_ticks=120))

        self.vfx_queue.append({
            "kind": "RING",
            "x": tx,
            "y": ty,
            "z": int(f.z_layer),
            "r": fin.range_radius,
            "color": "#facc15" if fin.element == Element.ELECTRIC else ("#38bdf8" if fin.element in (Element.WATER, Element.ICE) else "#f43f5e"),
            "ttl": 10,
            "max_ttl": 10,
        })
        self._aoe_hit(
            f,
            tx,
            ty,
            fin.range_radius,
            fin.damage * p_mult,
            fin.element,
            push_force=fin.push_force,
            is_3d=fin.is_3d or fin.jumps_z,
            status=fin.applies_status,
            status_dur=fin.status_duration,
            ignores_defense=fin.ignores_defense,
            force_destroy_obstacles=fin.destruct_obstacles,
        )
        self.add_event("FINISHER", f"{f.name} 施放「{fin.name}」！", tx, ty, "#f43f5e")

    def _spawn_projectile(
        self,
        owner: Fighter,
        damage: float,
        element: Element,
        is_3d: bool,
        push: float = 1.0,
        sleep_build: float = 0.0,
        poison_build: float = 0.0,
        radius: float = 0.6,
        dir_override: tuple[float, float] | None = None,
    ) -> None:
        speed = 1.6
        fx, fy = dir_override if dir_override else (owner.facing_x, owner.facing_y)
        self.projectiles.append(
            Projectile(
                id=self._next_id("proj"),
                owner_id=owner.id,
                x=owner.x + fx * 1.1,
                y=owner.y + fy * 1.1,
                z_layer=owner.z_layer,
                vx=fx * speed,
                vy=fy * speed,
                is_3d=is_3d,
                damage=damage,
                element=element,
                push_force=push,
                sleep_build=sleep_build,
                poison_build=poison_build,
                radius=radius,
            )
        )

    def _melee_hit(
        self,
        attacker: Fighter,
        rng_radius: float,
        dmg: float,
        element: Element,
        push: float,
        is_3d: bool = False,
        destruct_mult: float = 1.0,
        pull_z_down: bool = False,
        sleep_build: float = 0.0,
        poison_build: float = 0.0,
    ) -> None:
        hx = attacker.x + attacker.facing_x * (rng_radius * 0.55)
        hy = attacker.y + attacker.facing_y * (rng_radius * 0.55)
        self.vfx_queue.append({
            "kind": "SLASH",
            "x": attacker.x,
            "y": attacker.y,
            "tx": hx,
            "ty": hy,
            "z": int(attacker.z_layer),
            "r": rng_radius,
            "element": element.value,
            "ttl": 6,
            "max_ttl": 6,
        })
        self._aoe_hit(
            attacker,
            hx,
            hy,
            rng_radius * 0.75,
            dmg,
            element,
            push_force=push,
            is_3d=is_3d,
            destruct_mult=destruct_mult,
            pull_z_down=pull_z_down,
            sleep_build=sleep_build,
            poison_build=poison_build,
        )

    def _aoe_hit(
        self,
        attacker: Fighter | None,
        cx: float,
        cy: float,
        radius: float,
        dmg: float,
        element: Element,
        push_force: float = 1.5,
        is_3d: bool = False,
        status: StatusType | None = None,
        status_dur: int = 40,
        ignores_defense: bool = False,
        destruct_mult: float = 1.0,
        force_destroy_obstacles: bool = False,
        pull_z_down: bool = False,
        sleep_build: float = 0.0,
        poison_build: float = 0.0,
    ) -> None:
        # 1. 元素與地形互動 + 可破壞掩體傷害
        self._trigger_element_on_area(cx, cy, radius, element)
        self._damage_obstacles_in_area(cx, cy, radius, dmg, destruct_mult=destruct_mult, force_destroy=force_destroy_obstacles)

        # 風元素增強推擠
        eff_push = push_force + (1.5 if element == Element.WIND else 0.0)
        r2 = radius * radius

        # 2. 命中其他參賽者
        for target in self.fighters:
            if attacker and target.id == attacker.id:
                continue
            if target.form == FormState.ELIMINATED:
                continue
            dx = target.x - cx
            dy = target.y - cy
            if dx * dx + dy * dy > r2:
                continue
            # Z 軸高空規避平面/近身攻擊
            if target.z_layer == ZLayer.AIR and not is_3d and (not attacker or attacker.z_layer == ZLayer.GROUND):
                continue
            if pull_z_down and target.z_layer == ZLayer.AIR:
                target.z_layer = ZLayer.GROUND
                target.z_air_timer = 0
            self._apply_damage(
                target,
                dmg,
                attacker,
                element,
                push_force=eff_push,
                src_x=cx,
                src_y=cy,
                ignores_defense=ignores_defense,
            )
            if sleep_build > 0.0:
                self._add_sleep_progress(target, sleep_build)
            if poison_build > 0.0:
                self._apply_status(target, StatusType.POISON, 80)
            if status:
                if status == StatusType.SLEEP:
                    self._add_sleep_progress(target, 100.0)
                else:
                    self._apply_status(target, status, status_dur)

        # 3. 命中怪物
        mr2 = (radius + 1.0) ** 2
        for m in self.arena.monsters:
            if m.hp <= 0:
                continue
            if (m.x - cx) ** 2 + (m.y - cy) ** 2 <= mr2:
                m.hp -= dmg
                if m.hp <= 0:
                    self._on_monster_killed(m, attacker)

    def _trigger_element_on_area(self, cx: float, cy: float, radius: float, element: Element) -> None:
        if element == Element.FIRE:
            for ter in list(self.arena.terrains):
                if math.hypot(ter.x - cx, ter.y - cy) <= radius + ter.radius:
                    if ter.kind == "GRASS":
                        ter.kind = "FIRE"
                        ter.ttl_ticks = 120
                    elif ter.kind == "WATER":
                        self.arena.terrains.remove(ter)
                        self.add_event("EVAPORATE", "水火蒸發爆發！", ter.x, ter.y, "#fde047")
            for dev in self.arena.devices:
                if dev.kind == "CAR" and not dev.triggered and math.hypot(dev.x - cx, dev.y - cy) <= radius + dev.radius:
                    dev.triggered = True
                    dev.fuse_ticks = 12  # 短引信後爆炸

        elif element == Element.ELECTRIC:
            # 導通水窪與電線，觸發範圍麻痺
            for ter in self.arena.terrains:
                if ter.kind == "WATER" and math.hypot(ter.x - cx, ter.y - cy) <= radius + ter.radius:
                    for f in self.fighters:
                        if f.form == FormState.TRANSFORMED and f.z_layer == ZLayer.GROUND:
                            if math.hypot(f.x - ter.x, f.y - ter.y) <= ter.radius:
                                self._apply_status(f, StatusType.PARALYZE, 35)
            for dev in self.arena.devices:
                if dev.kind == "WIRE" and math.hypot(dev.x - cx, dev.y - cy) <= radius + dev.radius:
                    self._conduct_wire(dev)

        elif element == Element.WATER:
            # 水遇火滅火並蒸發
            for ter in list(self.arena.terrains):
                if ter.kind == "FIRE" and math.hypot(ter.x - cx, ter.y - cy) <= radius + ter.radius:
                    self.arena.terrains.remove(ter)
                    self.add_event("EVAPORATE", "水熄火海觸發蒸發！", ter.x, ter.y, "#fde047")
            self.arena.terrains.append(TerrainPatch(self._next_id("ter"), "WATER", cx, cy, 3.0, ttl_ticks=140))

        elif element == Element.ICE:
            # 冰凍水窪成為冰面
            for ter in self.arena.terrains:
                if ter.kind == "WATER" and math.hypot(ter.x - cx, ter.y - cy) <= radius + ter.radius:
                    ter.kind = "ICE"
                    ter.ttl_ticks = 140

        # 破壞消防栓噴出水地形
        if element != Element.NONE or radius >= 2.0:
            for dev in self.arena.devices:
                if dev.kind == "HYDRANT" and not dev.triggered and math.hypot(dev.x - cx, dev.y - cy) <= radius + 1.2:
                    dev.triggered = True
                    self.arena.terrains.append(TerrainPatch(self._next_id("ter"), "WATER", dev.x, dev.y, 4.8, ttl_ticks=220))
                    self.add_event("HYDRANT", "消防栓破裂噴出大量水窪！", dev.x, dev.y, "#38bdf8")

    def _conduct_wire(self, start_wire: Device) -> None:
        visited = {start_wire.id}
        queue = [start_wire]
        dev_map = {d.id: d for d in self.arena.devices}
        while queue:
            cur = queue.pop(0)
            for f in self.fighters:
                if f.form == FormState.TRANSFORMED and f.z_layer == ZLayer.GROUND:
                    if math.hypot(f.x - cur.x, f.y - cur.y) <= cur.radius + 1.5:
                        self._apply_status(f, StatusType.PARALYZE, 40)
            for nid in cur.linked_ids:
                if nid not in visited and nid in dev_map:
                    visited.add(nid)
                    queue.append(dev_map[nid])

    def _add_sleep_progress(self, target: Fighter, amount: float) -> None:
        if target.form != FormState.TRANSFORMED:
            return
        target.sleep_progress += amount
        if target.sleep_progress >= 100.0:
            target.sleep_progress = 0.0
            self._apply_status(target, StatusType.SLEEP, 65)

    def _apply_damage(
        self,
        target: Fighter,
        raw_dmg: float,
        attacker: Fighter | None,
        element: Element,
        push_force: float = 0.0,
        src_x: float = 0.0,
        src_y: float = 0.0,
        ignores_defense: bool = False,
    ) -> None:
        if target.invuln_ticks > 0 or target.form == FormState.ELIMINATED:
            return

        # 肉身狀態遭到任何攻擊即淘汰
        if target.form == FormState.HUMAN:
            self._eliminate_fighter(target, attacker, "肉身受擊淘汰")
            return

        # 受擊顯形
        target.stealth_ticks = 0

        # 切換 Armor 期間被打斷並進入暈眩（霸體可防一次打斷）
        if target.switching_ticks > 0 and target.super_armor_ticks == 0:
            target.switching_ticks = 0
            target.pending_switch_action = None
            self._apply_status(target, StatusType.STUN, 30)
            self.add_event("INTERRUPT", f"{target.name} 切換被打斷並暈眩！", target.x, target.y, "#fb923c")

        dmg = raw_dmg
        # 時間暫停（神之御數）期間傷害翻倍
        if attacker and self.time_freeze_ticks > 0 and attacker.id == self.time_freeze_owner:
            dmg *= 2.0

        # 睡眠驚醒首擊加傷
        if StatusType.SLEEP in target.statuses:
            del target.statuses[StatusType.SLEEP]
            dmg *= 1.9 if (attacker and attacker.driver.equipped_power == "deadly_snake") else 1.6

        # 碎冰額外扣能
        if StatusType.FREEZE in target.statuses and dmg > 1.0:
            del target.statuses[StatusType.FREEZE]
            dmg *= 1.65 if (attacker and attacker.driver.equipped_power == "earth_dragon" and attacker.driver.special_form_active) else 1.45

        # 防禦減傷計算（含 DEFEND 格擋與破防判定）
        p_def = POWER_POOL[target.driver.equipped_power]
        a_stats = self._armor_stats(target)
        def_mult = max(0.4, p_def.def_mult + a_stats["def_bonus"])
        if StatusType.BURN in target.statuses:
            def_mult *= 0.85

        atk_ignores = ignores_defense or (
            attacker is not None and attacker.driver.equipped_power == "metal_lion" and attacker.driver.special_form_active
        )
        if target.defend_ticks > 0 and not atk_ignores:
            def_mult *= 1.80
            if p_def.id == "iron_shell" and target.driver.special_form_active and attacker:
                self._displace_fighter(attacker, (attacker.x - target.x) * 0.8, (attacker.y - target.y) * 0.8, slide=True)
        elif target.defend_ticks > 0 and attacker and attacker.driver.equipped_power == "metal_lion":
            dmg *= 1.35

        final_dmg = dmg if atk_ignores else (dmg / def_mult)
        target.energy = max(0.0, target.energy - final_dmg)
        if attacker:
            attacker.damage_dealt += final_dmg
            attacker.hits_landed += 1

        # 元素附帶異常
        if element == Element.FIRE:
            self._apply_status(target, StatusType.BURN, 60)
        elif element == Element.WATER:
            self._apply_status(target, StatusType.WET, 60)
        elif element == Element.ELECTRIC and StatusType.WET in target.statuses:
            self._apply_status(target, StatusType.PARALYZE, 35)
        elif element == Element.ICE:
            self._apply_status(target, StatusType.FREEZE, 28)

        # 致命蛇特殊形態攻擊附毒與睡眠
        if attacker and attacker.driver.equipped_power == "deadly_snake" and attacker.driver.special_form_active:
            self._apply_status(target, StatusType.POISON, 70)
            self._add_sleep_progress(target, 18.0)

        # 碰撞推擠位移（安全碰撞檢測 + 撞牆暈眩判定）
        if abs(push_force) > 0.1 and p_def.id != "absolute_iron" and target.super_armor_ticks == 0:
            dx = target.x - src_x
            dy = target.y - src_y
            dist = math.hypot(dx, dy)
            if dist > 1e-4:
                hit_wall = self._displace_fighter(
                    target,
                    (dx / dist) * push_force,
                    (dy / dist) * push_force,
                    slide=False,
                )
                if hit_wall and push_force >= 3.5:
                    wall_dmg = 8.0 if (attacker and attacker.driver.equipped_power == "giant_strength") else 4.0
                    target.energy = max(0.0, target.energy - wall_dmg)
                    self._apply_status(target, StatusType.STUN, 20)
                    self.add_event("WALL_SLAM", f"{target.name} 被推擠撞牆暈眩！", target.x, target.y, "#fb923c")

        if target.energy <= 0.0:
            self._force_revert_to_human(target, "受擊能量歸零")

    def _force_revert_to_human(self, f: Fighter, reason: str) -> None:
        f.form = FormState.HUMAN
        f.energy = 0.0
        f.z_layer = ZLayer.GROUND
        f.driver.special_form_active = False
        # 閃現被動：進入肉身重置瞬移冷卻
        if f.driver.equipped_power == "blink":
            f.dodge_cd = 0
        self.add_event("REVERT", f"{f.name} 退回肉身（{reason}）", f.x, f.y, "#ef4444")

    def _eliminate_fighter(self, target: Fighter, killer: Fighter | None, reason: str) -> None:
        target.form = FormState.ELIMINATED
        self.eliminated_counter += 1
        target.elimination_order = self.eliminated_counter

        # 勝者獲得對方所有持有物（變身器與金幣不掉落）
        if killer and killer.form != FormState.ELIMINATED:
            killer.kills += 1
            killer.bag_powers.append(target.driver.equipped_power)
            killer.bag_powers.extend(target.bag_powers)
            killer.bag_armors.extend(target.driver.equipped_armors)
            killer.bag_armors.extend(target.bag_armors)
            killer.bag_finishers.extend(target.driver.equipped_finishers)
            killer.bag_finishers.extend(target.bag_finishers)
            # 血腥狼特殊形態淘汰回能
            if killer.driver.equipped_power == "bloody_wolf" and killer.driver.special_form_active:
                killer.energy = min(killer.max_energy, killer.energy + 35.0)
                killer.finisher_slots_energy = min(killer.max_finisher_slots_energy, killer.finisher_slots_energy + 0.5)
        else:
            self.loot_drops.append(LootDrop(self._next_id("drop"), "POWER", target.driver.equipped_power, target.x, target.y))
            for aid in target.driver.equipped_armors:
                self.loot_drops.append(LootDrop(self._next_id("drop"), "ARMOR", aid, target.x + 0.8, target.y))

        self.add_event("ELIMINATED", f"{target.name} 遭淘汰（{reason}）", target.x, target.y, "#dc2626")

    # ------------------------------------------------------------------
    # 飛行道具、碰撞推擠、怪物、交換所、空投與縮圈
    # ------------------------------------------------------------------
    def _update_projectiles(self) -> None:
        alive_projs: list[Projectile] = []
        for p in self.projectiles:
            p.ttl_ticks -= 1
            if p.ttl_ticks <= 0:
                continue
            p.x += p.vx
            p.y += p.vy
            if not (0.0 <= p.x <= MAP_SIZE and 0.0 <= p.y <= MAP_SIZE):
                continue

            # 掩體阻擋判定（若為可破壞掩體則扣血）
            hit_obs = False
            for obs in list(self.arena.obstacles):
                if abs(p.x - obs.x) <= obs.width * 0.5 and abs(p.y - obs.y) <= obs.height * 0.5:
                    if obs.is_high or not p.is_3d:
                        hit_obs = True
                        if obs.destructible:
                            obs.hp -= p.damage
                            if obs.hp <= 0.0:
                                self.arena.obstacles.remove(obs)
                                self.add_event("DESTRUCT", "可破壞掩體遭擊碎！", obs.x, obs.y, "#cbd5e1")
                        break
            if hit_obs:
                continue

            hit_target = False
            for f in self.fighters:
                if f.id == p.owner_id or f.form == FormState.ELIMINATED:
                    continue
                if f.z_layer == ZLayer.AIR and not p.is_3d:
                    continue
                hit_r = p.radius + 0.9
                if (f.x - p.x) ** 2 + (f.y - p.y) ** 2 <= hit_r * hit_r:
                    if "reflect_cloak" in f.driver.equipped_armors and f.form == FormState.TRANSFORMED:
                        hit_target = True  # 反射斗篷：飛行道具無效
                        break
                    owner = self.fighter_by_id.get(p.owner_id)
                    self._apply_damage(f, p.damage, owner, p.element, push_force=p.push_force, src_x=p.x, src_y=p.y)
                    if p.sleep_build > 0:
                        self._add_sleep_progress(f, p.sleep_build)
                    if p.poison_build > 0:
                        self._apply_status(f, StatusType.POISON, 80)
                    hit_target = True
                    break

            if hit_target:
                continue

            for m in self.arena.monsters:
                mr = p.radius + 1.2
                if m.hp > 0 and (m.x - p.x) ** 2 + (m.y - p.y) ** 2 <= mr * mr:
                    m.hp -= p.damage
                    if m.hp <= 0:
                        owner = self.fighter_by_id.get(p.owner_id)
                        self._on_monster_killed(m, owner)
                    hit_target = True
                    break

            if not hit_target:
                alive_projs.append(p)

        self.projectiles = alive_projs

    def _resolve_fighter_collisions(self) -> None:
        n = len(self.fighters)
        for i in range(n):
            a = self.fighters[i]
            if a.form == FormState.ELIMINATED:
                continue
            for j in range(i + 1, n):
                b = self.fighters[j]
                if b.form == FormState.ELIMINATED or a.z_layer != b.z_layer:
                    continue
                dx = b.x - a.x
                dy = b.y - a.y
                dist = math.hypot(dx, dy)
                min_dist = 1.6
                if 1e-4 < dist < min_dist:
                    overlap = (min_dist - dist) * 0.5
                    nx, ny = dx / dist, dy / dist
                    self._displace_fighter(a, -nx * overlap, -ny * overlap, slide=True)
                    self._displace_fighter(b, nx * overlap, ny * overlap, slide=True)

    def _on_monster_killed(self, m: Monster, killer: Fighter | None) -> None:
        # 怪物只掉落資源與 Armor / Finisher（不掉落 Power）
        if killer:
            killer.coins += m.reward_coins
            if killer.driver.equipped_power == "engine_core" and killer.driver.special_form_active:
                killer.energy = min(killer.max_energy, killer.energy + 12.0)
        if m.is_boss:
            high_a = self.rng.choice(HIGH_TIER_ARMORS)
            high_f = self.rng.choice(HIGH_TIER_FINISHERS)
            self.loot_drops.append(LootDrop(self._next_id("drop"), "FINAL_ENHANCER", "final_enhancer", m.x, m.y))
            self.loot_drops.append(LootDrop(self._next_id("drop"), "ARMOR", high_a, m.x - 1.5, m.y))
            self.loot_drops.append(LootDrop(self._next_id("drop"), "FINISHER", high_f, m.x + 1.5, m.y))
            self.add_event("BOSS_KILL", "中央 Boss 遭擊破，掉落最終強化器與高階裝備！", m.x, m.y, "#a855f7")
        else:
            m.respawn_ticks = 300
            if self.rng.random() < 0.65:
                aid = self.rng.choice(get_drawable_armors(include_high=False))
                self.loot_drops.append(LootDrop(self._next_id("drop"), "ARMOR", aid, m.x, m.y))
            else:
                fid = self.rng.choice(get_drawable_finishers(include_high=False))
                self.loot_drops.append(LootDrop(self._next_id("drop"), "FINISHER", fid, m.x, m.y))

    def _update_monsters(self) -> None:
        for m in self.arena.monsters:
            if m.hp <= 0:
                if not m.is_boss and m.respawn_ticks > 0:
                    m.respawn_ticks -= 1
                    if m.respawn_ticks == 0:
                        m.hp = m.max_hp
                continue
            # 怪物攻擊極近距離目標
            if self.tick % 20 == 0:
                atk_r = 3.5 if m.is_boss else 2.2
                atk_r2 = atk_r * atk_r
                for f in self.fighters:
                    if f.form != FormState.ELIMINATED and f.z_layer == ZLayer.GROUND:
                        if (f.x - m.x) ** 2 + (f.y - m.y) ** 2 <= atk_r2:
                            self._apply_damage(f, m.atk, None, Element.NONE)

    def _handle_interact(self, f: Fighter, act: BotAction) -> None:
        kind = act.interact_kind
        # 撿取掉落物（念力/伸縮擴大拾取半徑）
        if kind == "PICKUP":
            pickup_r = 3.0 + POWER_POOL[f.driver.equipped_power].pickup_radius_bonus
            for d in list(self.loot_drops):
                if math.hypot(d.x - f.x, d.y - f.y) <= pickup_r:
                    self.loot_drops.remove(d)
                    if d.kind == "POWER":
                        f.bag_powers.append(d.item_id)
                    elif d.kind == "ARMOR":
                        f.bag_armors.append(d.item_id)
                    elif d.kind == "FINISHER":
                        f.bag_finishers.append(d.item_id)
                    elif d.kind == "FINAL_ENHANCER":
                        f.has_final_enhancer = True
                        f.driver.power_level = f.driver.max_power_level
                        f.driver.special_form_unlocked = True
                    return
            return

        # 販賣機交換所互動
        near_vm = any(math.hypot(vm.x - f.x, vm.y - f.y) <= 4.0 for vm in self.arena.vending_machines)
        if not near_vm:
            return

        if kind == "DRAW_ITEM" and f.coins >= 20:
            f.coins -= 20
            if self.rng.random() < 0.6:
                f.bag_armors.append(self.rng.choice(get_drawable_armors(include_high=False)))
            else:
                f.bag_finishers.append(self.rng.choice(get_drawable_finishers(include_high=False)))
        elif kind == "SELL_EXTRA":
            if f.bag_armors:
                f.bag_armors.pop()
                f.coins += 12
            elif f.bag_finishers:
                f.bag_finishers.pop()
                f.coins += 12
        elif kind == "UPGRADE_POWER" and f.coins >= 30 and f.driver.power_level < f.driver.max_power_level:
            f.coins -= 30
            f.driver.power_level += 1
            if f.driver.power_level >= f.driver.max_power_level:
                f.driver.special_form_unlocked = True
        elif kind == "UPGRADE_DRIVER" and f.coins >= 40 and (f.driver.armor_slots < 3 or f.driver.finisher_slots < 3):
            f.coins -= 40
            if f.driver.armor_slots < 3 and (f.driver.finisher_slots >= 3 or self.rng.random() < 0.5):
                f.driver.armor_slots += 1
            elif f.driver.finisher_slots < 3:
                f.driver.finisher_slots += 1

    def _update_terrains_and_devices(self) -> None:
        kept_terrains = []
        for t in self.arena.terrains:
            if t.ttl_ticks > 0:
                t.ttl_ticks -= 1
                if t.ttl_ticks == 0:
                    continue
            kept_terrains.append(t)
        self.arena.terrains = kept_terrains

        for dev in self.arena.devices:
            if dev.kind == "CAR" and dev.triggered and dev.fuse_ticks > 0:
                dev.fuse_ticks -= 1
                if dev.fuse_ticks == 0:
                    self._aoe_hit(None, dev.x, dev.y, 6.0, 28.0, Element.FIRE, push_force=6.5, is_3d=True, destruct_mult=2.0)
                    self.add_event("CAR_BOOM", "汽車爆炸引發大範圍擊退！", dev.x, dev.y, "#f97316")

    def _update_boss_and_airdrops(self) -> None:
        if not self.boss_spawned and self.tick >= self.boss_spawn_tick:
            self.boss_spawned = True
            cx, cy = self.arena.cell_center(2, 2)
            self.arena.monsters.append(
                Monster(id="boss_center", is_boss=True, x=cx, y=cy, hp=140.0, max_hp=140.0, atk=12.0, reward_coins=80)
            )
            self.add_event("BOSS_SPAWN", "中央廣場 Boss 現身！（整局僅刷一次）", cx, cy, "#a855f7")

        if self.tick >= self.next_airdrop_tick:
            self.next_airdrop_tick += 1800  # 每 90 秒一次空投
            safe = self.arena.safe_cells(exclude_warning=True)
            if not safe:
                safe = self.arena.safe_cells(exclude_warning=False)
            if safe:
                r, c = self.rng.choice(safe)
                ax, ay = self.arena.cell_center(r, c)
                high_a = self.rng.choice(HIGH_TIER_ARMORS)
                high_f = self.rng.choice(HIGH_TIER_FINISHERS)
                drop = Airdrop(
                    id=self._next_id("air"),
                    x=ax,
                    y=ay,
                    eta_ticks=120,
                    items=[("FINAL_ENHANCER", "final_enhancer"), ("ARMOR", high_a), ("FINISHER", high_f)],
                )
                self.airdrops.append(drop)
                self.add_event("AIRDROP", f"全圖廣播：空投將於 ({round(ax)}, {round(ay)}) 落下！", ax, ay, "#22d3ee")

        for a in self.airdrops:
            if not a.landed:
                a.eta_ticks -= 1
                if a.eta_ticks <= 0:
                    a.landed = True
                    for idx, (kind, iid) in enumerate(a.items):
                        self.loot_drops.append(LootDrop(self._next_id("drop"), kind, iid, a.x + (idx - 1) * 1.2, a.y))

    def _update_collapse(self) -> None:
        for r in range(GRID_N):
            for c in range(GRID_N):
                if self.arena.grid_status[r][c] == "WARNING":
                    self.arena.grid_countdown[r][c] -= 1
                    if self.arena.grid_countdown[r][c] <= 0:
                        self.arena.grid_status[r][c] = "DROPPED"

        if self.tick >= self.next_collapse_tick and self.collapse_phase < len(self.arena.collapse_schedule):
            cells = self.arena.collapse_schedule[self.collapse_phase]
            for r, c in cells:
                self.arena.grid_status[r][c] = "WARNING"
                self.arena.grid_countdown[r][c] = self.collapse_warning_ticks
            self.collapse_phase += 1
            self.next_collapse_tick += self.collapse_interval_ticks
            self.add_event("COLLAPSE_WARN", f"第 {self.collapse_phase} 波宮格封鎖預告（{len(cells)} 格倒數中）", 250.0, 250.0, "#facc15")

    # ------------------------------------------------------------------
    # 觀察窗快照與結算輸出
    # ------------------------------------------------------------------
    def get_render_snapshot(self) -> dict[str, Any]:
        return {
            "tick": self.tick,
            "finished": self.is_finished(),
            "winner_id": self.winner_id,
            "time_freeze_ticks": self.time_freeze_ticks,
            "map_size": MAP_SIZE,
            "cell_size": CELL_SIZE,
            "grid_status": self.arena.grid_status,
            "grid_countdown": self.arena.grid_countdown,
            "zone_layout": ZONE_LAYOUT,
            "vfx": list(self.vfx_queue),
            "fighters": [
                {
                    "id": f.id,
                    "name": f.name,
                    "is_human": f.is_human_controlled,
                    "x": round(f.x, 2),
                    "y": round(f.y, 2),
                    "z_layer": int(f.z_layer),
                    "facing_x": round(f.facing_x, 2),
                    "facing_y": round(f.facing_y, 2),
                    "form": f.form.value,
                    "energy": round(f.energy, 1),
                    "max_energy": f.max_energy,
                    "low_energy_fx": f.is_low_energy_fx,
                    "invuln": f.invuln_ticks > 0,
                    "defending": f.defend_ticks > 0,
                    "stealthed": self._is_stealthed(f),
                    "switching": f.switching_ticks > 0,
                    "finisher_slots_energy": round(f.finisher_slots_energy, 2),
                    "coins": f.coins,
                    "power": POWER_POOL[f.driver.equipped_power].name,
                    "power_id": f.driver.equipped_power,
                    "power_level": f.driver.power_level,
                    "special_form": f.driver.special_form_active,
                    "armors": [ARMOR_POOL[a].name for a in f.driver.equipped_armors if a in ARMOR_POOL],
                    "armor_ids": list(f.driver.equipped_armors),
                    "finishers": [FINISHER_POOL[x].name for x in f.driver.equipped_finishers if x in FINISHER_POOL],
                    "statuses": [s.value for s in f.statuses.keys()],
                    "kills": f.kills,
                }
                for f in self.fighters
            ],
            "obstacles": [
                {
                    "id": o.id,
                    "x": o.x,
                    "y": o.y,
                    "w": o.width,
                    "h": o.height,
                    "is_high": o.is_high,
                    "destructible": o.destructible,
                    "hp": round(o.hp, 1),
                }
                for o in self.arena.obstacles
            ],
            "devices": [
                {"id": d.id, "kind": d.kind, "x": d.x, "y": d.y, "triggered": d.triggered}
                for d in self.arena.devices
            ],
            "terrains": [
                {"id": t.id, "kind": t.kind, "x": t.x, "y": t.y, "r": t.radius}
                for t in self.arena.terrains
            ],
            "vending_machines": [
                {"id": vm.id, "x": vm.x, "y": vm.y}
                for vm in self.arena.vending_machines
            ],
            "monsters": [
                {"id": m.id, "is_boss": m.is_boss, "x": m.x, "y": m.y, "hp": m.hp, "max_hp": m.max_hp}
                for m in self.arena.monsters if m.hp > 0
            ],
            "drops": [
                {"id": d.id, "kind": d.kind, "item_id": d.item_id, "x": d.x, "y": d.y}
                for d in self.loot_drops
            ],
            "airdrops": [
                {"id": a.id, "x": a.x, "y": a.y, "eta": a.eta_ticks, "landed": a.landed}
                for a in self.airdrops
            ],
            "projectiles": [
                {"id": p.id, "x": p.x, "y": p.y, "z": int(p.z_layer), "element": p.element.value}
                for p in self.projectiles
            ],
            "events": [
                {"tick": e.tick, "kind": e.kind, "message": e.message, "color": e.color}
                for e in list(self.events)[-10:]
            ],
        }

    def get_match_summary(self) -> list[dict[str, Any]]:
        return [
            {
                "id": f.id,
                "name": f.name,
                "won": f.id == self.winner_id,
                "kills": f.kills,
                "damage_dealt": round(f.damage_dealt, 1),
                "survived_ticks": f.survived_ticks,
                "final_form": f.form.value,
                "coins": f.coins,
                "stuck_ticks": f.stuck_move_ticks,
                "hits": f.hits_landed,
                "actions": dict(f.action_counts),
            }
            for f in self.fighters
        ]
