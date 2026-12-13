from __future__ import annotations

import math
import random
import zlib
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
MAX_ACTIONS_PER_SEC = 6  # 操作頻率上限（每秒最多 6 次主動技能/切換/互動指令）
RETRANSFORM_THRESHOLD = 60.0  # 解除變身後須回復至 60% 方可再度變身
BASE_VISION = 26.0
AIR_VISION = 38.0
REAR_VISION_RATIO = 0.55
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
        skip_draft_ids: set[str] | None = None,
    ) -> None:
        self.seed = int(seed)
        self.skip_draft_ids: set[str] = set(skip_draft_ids or ())
        self.action_recorder: Any = None
        self.rng = random.Random(seed)
        self.tick = 0
        self.schedule_mode = schedule_mode
        self.human_delay_ticks = max(0, human_delay_ticks)
        self.arena: ArenaMap = generate_arena_map(schedule_mode=schedule_mode, seed=seed)

        self.fighters: list[Fighter] = []
        self.fighter_by_id: dict[str, Fighter] = {}
        self.bot_callbacks: dict[str, Callable[[dict[str, Any]], BotAction]] = {}
        self.obs_queues: dict[str, deque[dict[str, Any]]] = {}
        self.human_move_state: dict[str, tuple[float, float, float, float, int]] = {}
        self.human_action_queue: dict[str, deque[BotAction]] = {}

        self.projectiles: list[Projectile] = []
        self.loot_drops: list[LootDrop] = []
        self.airdrops: list[Airdrop] = []
        self.events: deque[SimEvent] = deque(maxlen=60)
        self.vfx_queue: deque[dict[str, Any]] = deque(maxlen=80)

        self.boss_spawned = False
        # 10-15 分鐘完整節奏（STANDARD）：第 7 分鐘刷 BOSS、第 3 分鐘起每 2 分鐘空投、每 2 分鐘縮一波圈（5 波 10 分鐘進中央死鬥）
        # COMPACT 快速驗證模式：縮短為 2.5-3.5 分鐘，便於自動化測試與高速 Bot 評測
        is_std = (schedule_mode == "STANDARD")
        self.boss_spawn_tick = 8400 if is_std else 2400
        self.next_airdrop_tick = 3600 if is_std else 1400
        self.airdrop_interval_ticks = 2400 if is_std else 1400
        self.collapse_phase = 0
        self.collapse_interval_ticks = 2400 if is_std else 1200  # 120s / 60s 一波
        self.collapse_warning_ticks = 300  # 15 秒廣播倒數
        self.next_collapse_tick = 2400 if is_std else 1200
        self.eliminated_counter = 0
        self.winner_id: str | None = None
        self.time_freeze_owner: str | None = None
        self.time_freeze_ticks = 0
        self.draft_options: dict[str, list[str]] = {}
        self.pending_strikes: list[dict[str, Any]] = []

        self._id_seq = 0
        self._vfx_seq = 0
        self._obs_grid: dict[tuple[int, int], list[Obstacle]] = {}
        self._obs_grid_count: int = -1
        self._obs_version: int = 0
        self._obs_grid_version: int = -1
        self._ter_grid: dict[tuple[int, int], list[TerrainPatch]] = {}
        self._ter_version: int = 0
        self._ter_grid_key: tuple[int, int, int] = (-1, -1, -1)
        self._steam_terrains: list[TerrainPatch] = []
        self._dev_by_id: dict[str, Device] = {d.id: d for d in self.arena.devices}
        self._known_vms_cache: list[dict[str, Any]] = [
            {"id": vm.id, "x": round(vm.x, 2), "y": round(vm.y, 2)}
            for vm in self.arena.vending_machines
        ]
        self._stealthed_ids: set[str] = set()
        self._static_snap_obs: list[dict[str, Any]] = []
        self._static_snap_obs_ver: int = -1
        self._init_fighters(num_fighters, bot_factories, skip_draft_ids=skip_draft_ids)

    def _roll_power_choices(self, allow_rare: bool = False) -> list[str]:
        pool = list(POWER_POOL.keys()) if allow_rare else get_starter_powers()
        if len(pool) <= 3:
            return list(pool)
        return self.rng.sample(pool, 3)

    def get_draft_state(self, fighter_id: str) -> dict[str, Any]:
        f = self.fighter_by_id.get(fighter_id)
        if not f:
            return {}
        if fighter_id not in self.draft_options:
            self.draft_options[fighter_id] = self._roll_power_choices(allow_rare=False)
        hex_guides: dict[str, dict[str, str]] = {
            "fire_bird": {
                "passive": "可切換「火焰羽矢」三維遠攻，空中移動速度提升。",
                "active": "躍升至高空層，並在原地面產生火屬性持續傷害區域。",
                "awakening": "所有攻擊附加火屬性灼燒，滯空時間延長。",
            },
            "wood_turtle": {
                "passive": "能量流失減緩，中毒與灼燒持續時間縮短。",
                "active": "展開霸體防禦護盾（不受擊退），同時對周圍單位累積睡眠。",
                "awakening": "減傷與異常抗性提升，並強化能量維持。",
            },
            "earth_dragon": {
                "passive": "防禦提升，碰撞推擠與擊退距離大幅延長。",
                "active": "在前方生成可破壞的實體岩壁，阻擋水平彈道與視線。",
                "awakening": "碎冰暴擊倍率提高，碰撞破障與推擠強化。",
            },
            "metal_lion": {
                "passive": "攻擊與防禦提升，攻擊格擋中目標時造成額外破防傷害。",
                "active": "釋放無視防禦的震波擊退敵人，打斷讀條或換裝中的目標並暈眩。",
                "awakening": "所有攻擊直接無視敵方防禦與格擋。",
            },
            "water_dragon": {
                "passive": "可切換「水彈」遠攻；處於潮濕狀態時減緩能量消耗。",
                "active": "向前突進並在落點地面產生水窪區域（附加潮濕）。",
                "awakening": "水屬性攻擊與潮濕地形續戰強化。",
            },
            "invisible": {
                "passive": "移速提升；進入草叢地形時對無透視敵人隱形。",
                "active": "立即進入光學隱形狀態（攻擊或施放必殺時顯形）。",
                "awakening": "隱形期間隱藏低血量紅閃警告。",
            },
            "stretch": {
                "passive": "所有近戰攻擊距離與自動拾取半徑擴大。",
                "active": "向前伸展發動遠距突刺，命中後將敵人朝自身拉近。",
                "awakening": "近戰觸及與輸出倍率進一步提升。",
            },
            "giant_strength": {
                "passive": "攻擊力提升，碰撞推擠距離全場最高（容易撞牆暈眩）。",
                "active": "重砸地面造成高倍率掩體破壞，並將周圍敵人強力轟飛。",
                "awakening": "攻擊與碰撞擊飛效果強化。",
            },
            "mind_read": {
                "passive": "自帶穿牆與草叢的範圍透視；閃避冷卻縮短。",
                "active": "以自身為中心釋放心靈波，對大範圍內敵人累積睡眠。",
                "awakening": "透視半徑擴大，並強化心靈壓制距離。",
            },
            "blink": {
                "passive": "移速提升，閃避冷卻縮短。",
                "active": "無視低矮掩體直接向目標方向空間瞬移一段距離。",
                "awakening": "每次空間瞬移後，下一次攻擊必定觸發暴擊。",
            },
            "telekinesis": {
                "passive": "拾取道具半徑大幅擴大；可切換「風系念動彈」三維遠攻。",
                "active": "在前方引爆三維念力風暴，跨高度傷害並擊退範圍敵人。",
                "awakening": "念力風暴命中高空單位時，將其強制震落至地面層。",
            },
            "motor": {
                "passive": "移速提升，全技能與普攻冷卻縮短。",
                "active": "進入過載狀態，短時間內加速普攻與冷卻輪轉（掉能微增）。",
                "awakening": "輸出倍率與攻擊節奏強化。",
            },
            "engine_core": {
                "passive": "變身掉能較慢，退回肉身後的高速回能大幅加快。",
                "active": "消耗少量金幣直接回復大量變身能量（無金幣時仍回復基礎能量）。",
                "awakening": "擊殺怪物額外回復變身能量。",
            },
            "iron_shell": {
                "passive": "基礎減傷與抗擊退能力極高，不易被撞飛。",
                "active": "獲得霸體與格擋狀態，免疫擊退並大幅減免傷害。",
                "awakening": "格擋期間遭攻擊時，會將近戰攻擊者反彈震退。",
            },
            "circuit": {
                "passive": "全技能冷卻縮短，並持續緩慢回復必殺槽。",
                "active": "向周圍放電造成電屬性傷害（接觸水窪／電線可連鎖麻痺）。",
                "awakening": "必殺槽回復與電系技能輪轉強化。",
            },
            "forest_cat": {
                "passive": "移速提升、閃避冷卻最短，進入草叢自動隱形。",
                "active": "獲得短暫無敵向前突進斬擊，並使下一次攻擊必定暴擊。",
                "awakening": "移動與暴擊輸出能力強化。",
            },
            "killer_rabbit": {
                "passive": "自帶跳躍Z軸機動；可切換近身高速連踢普攻。",
                "active": "躍入高空層並向前突進一段距離，跨越低矮掩體。",
                "awakening": "空中突襲與近身連踢輸出提升。",
            },
            "silent_eagle": {
                "passive": "基礎視野半徑大幅擴大，自帶飛行Z軸機動。",
                "active": "消耗半格必殺槽升空進入長時飛行狀態。",
                "awakening": "飛行期間獲得穿牆透視視野，且滯空時間延長。",
            },
            "deadly_snake": {
                "passive": "延長施加的異常狀態時間，打醒睡眠目標時暴擊倍率更高。",
                "active": "向前突刺造成傷害，並直接對範圍敵人施加中毒（緩速＋冷卻延長）。",
                "awakening": "所有攻擊都會自動對命中目標施加中毒狀態。",
            },
            "bloody_wolf": {
                "passive": "攻擊力、防禦力與移速同步提升。",
                "active": "向前長距離突進並揮出高傷害範圍斬擊。",
                "awakening": "淘汰對手時立即回復大量變身能量與半格必殺槽。",
            },
            "time_power": {
                "passive": "擁有全場最強的全技能與必殺冷卻縮減。",
                "active": "回到數秒前自身所在的位置，並恢復至當時較高的能量值。",
                "awakening": "能量消耗上升，輸出倍率與技能轉速強化。",
            },
            "perfect_lion": {
                "passive": "高攻防速三圍；可切換「王者衝擊波」三維風系遠攻。",
                "active": "立即清除自身所有異常狀態，並向四周轟出強推擠三維震波。",
                "awakening": "免疫暈眩與中毒，且全能力輸出提升。",
            },
            "chaos_qilin": {
                "passive": "高攻高機動；每次切換武裝時自動為武器附加隨機元素附魔。",
                "active": "在前方召喚隨機元素範圍轟炸，觸發對應元素異常與地形反應。",
                "awakening": "元素傷害與爆發倍率強化。",
            },
            "absolute_iron": {
                "passive": "全場最高基礎防禦與抗推擠；可切換重型裝甲衝擊砲普攻。",
                "active": "向前衝撞，沿途撞飛敵人與汽車並以高倍率破壞掩體。",
                "awakening": "重型裝甲防禦與衝擊砲輸出強化。",
            },
        }
        cards = []
        for pid in self.draft_options[fighter_id]:
            p = POWER_POOL[pid]
            guide = hex_guides.get(p.id, {})
            cards.append({
                "id": p.id,
                "name": p.name,
                "theme": p.theme,
                "tier": p.tier,
                "atk_mult": p.atk_mult,
                "def_mult": p.def_mult,
                "speed_mult": p.speed_mult,
                "drain_mult": p.drain_mult,
                "active_name": p.active_name,
                "grants_z_mobility": p.grants_z_mobility,
                "has_special_attack": p.has_special_attack,
                "passive_desc": guide.get("passive", ""),
                "active_desc": guide.get("active", ""),
                "awakening_desc": guide.get("awakening", ""),
            })
        return {
            "fighter_id": f.id,
            "fighter_name": f.name,
            "coins": f.coins,
            "reroll_cost": 10,
            "equipped_power": f.driver.equipped_power,
            "cards": cards,
        }

    def reroll_power_draft(self, fighter_id: str) -> dict[str, Any]:
        f = self.fighter_by_id.get(fighter_id)
        if not f or f.coins < 10:
            return self.get_draft_state(fighter_id)
        f.coins -= 10
        # 重抽有 25% 機率出現含高級能力（T3）的大池選項
        self.draft_options[fighter_id] = self._roll_power_choices(allow_rare=(self.rng.random() < 0.25))
        if self.action_recorder is not None:
            self.action_recorder.record_draft_op("reroll", fighter_id)
        return self.get_draft_state(fighter_id)

    def select_draft_power(self, fighter_id: str, power_id: str) -> bool:
        f = self.fighter_by_id.get(fighter_id)
        if not f or power_id not in POWER_POOL:
            return False
        opts = self.draft_options.get(fighter_id, [])
        if opts and power_id not in opts:
            return False
        f.driver.equipped_power = power_id
        self.add_event("DRAFT", f"{f.name} 開局選定海克斯 Power「{POWER_POOL[power_id].name}」", f.x, f.y, "#38bdf8")
        if self.action_recorder is not None:
            self.action_recorder.record_draft_op("select", fighter_id, power_id)
        return True

    def _next_id(self, prefix: str) -> str:
        self._id_seq += 1
        return f"{prefix}_{self._id_seq}"

    def _emit_vfx(self, payload: dict[str, Any]) -> None:
        self._vfx_seq += 1
        payload["id"] = self._vfx_seq
        self.vfx_queue.append(payload)

    def _add_dynamic_terrain(self, kind: str, x: float, y: float, radius: float, ttl_ticks: int, owner_id: str = "") -> None:
        # 避免密集施法無限生成重疊地形，同類鄰近則合併續期，且限制場上動態地形總數
        for ter in self.arena.terrains:
            if ter.kind == kind and ter.ttl_ticks > 0 and (ter.x - x) ** 2 + (ter.y - y) ** 2 <= 6.25:
                ter.ttl_ticks = max(ter.ttl_ticks, ttl_ticks)
                ter.radius = max(ter.radius, radius)
                if owner_id:
                    ter.owner_id = owner_id
                return
        dyn = [t for t in self.arena.terrains if t.ttl_ticks > 0]
        if len(dyn) >= 40:
            oldest = min(dyn, key=lambda t: t.ttl_ticks)
            self.arena.terrains.remove(oldest)
        self.arena.terrains.append(TerrainPatch(self._next_id("ter"), kind, x, y, radius, ttl_ticks=ttl_ticks, owner_id=owner_id))
        self._ter_version += 1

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
        skip_draft_ids: set[str] | None = None,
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
                coins=30 if self.schedule_mode == "STANDARD" else 20,
                driver=Driver(
                    equipped_power=p_choice,
                    equipped_armors=[],
                    equipped_finishers=[],
                ),
            )
            self.fighters.append(fighter)
            self.fighter_by_id[fid] = fighter
            self.bot_callbacks[fid] = cb
            self.obs_queues[fid] = deque()

            # 若 Bot 實作了 draft_decide() 且該角色未保留給人類選卡，於開局自動參與海克斯 Power 選卡
            bot_obj = getattr(cb, "__self__", None)
            if (
                (not skip_draft_ids or fid not in skip_draft_ids)
                and bot_obj is not None
                and callable(getattr(bot_obj, "draft_decide", None))
            ):
                draft_state = self.get_draft_state(fid)
                for _ in range(2):
                    try:
                        decision, chosen_pid = bot_obj.draft_decide(draft_state)
                    except Exception:
                        break
                    if decision == "REROLL" and fighter.coins >= 10:
                        draft_state = self.reroll_power_draft(fid)
                        continue
                    if chosen_pid:
                        self.select_draft_power(fid, chosen_pid)
                    break
                else:
                    try:
                        _, chosen_pid = bot_obj.draft_decide(draft_state)
                        if chosen_pid:
                            self.select_draft_power(fid, chosen_pid)
                    except Exception:
                        pass

    def add_event(self, kind: str, message: str, x: float = 250.0, y: float = 250.0, color: str = "#ffffff") -> None:
        self.events.append(SimEvent(tick=self.tick, kind=kind, message=message, x=x, y=y, color=color))

    def set_human_control(self, fighter_id: str | None) -> None:
        for f in self.fighters:
            f.is_human_controlled = (f.id == fighter_id)

    def submit_human_action(self, fighter_id: str, action: BotAction) -> None:
        mx = action.move_x if math.isfinite(action.move_x) else 0.0
        my = action.move_y if math.isfinite(action.move_y) else 0.0
        ax = action.aim_x if math.isfinite(action.aim_x) else 1.0
        ay = action.aim_y if math.isfinite(action.aim_y) else 0.0
        self.human_move_state[fighter_id] = (mx, my, ax, ay, self.tick)
        if action.action != ActionType.NONE:
            q = self.human_action_queue.setdefault(fighter_id, deque(maxlen=4))
            q.append(BotAction(
                move_x=mx,
                move_y=my,
                aim_x=ax,
                aim_y=ay,
                action=action.action,
                slot_index=action.slot_index,
                item_id=action.item_id,
                interact_kind=action.interact_kind,
                target_x=action.target_x,
                target_y=action.target_y,
                reason=action.reason,
            ))

    def is_finished(self) -> bool:
        alive = sum(1 for f in self.fighters if f.form != FormState.ELIMINATED)
        return alive <= 1 or self.tick >= MAX_MATCH_TICKS

    def step(self, override_actions: dict[str, BotAction] | None = None) -> None:
        if self.is_finished():
            return
        if self.tick == 0 and self.action_recorder is not None and override_actions is None:
            self.action_recorder.capture_pre_match(self)
        self.tick += 1
        if self.vfx_queue:
            kept_vfx: deque[dict[str, Any]] = deque(maxlen=80)
            for v in self.vfx_queue:
                # 時停期間凍結 WARNING_RING 倒數，與 pending_strikes 保持同步
                if self.time_freeze_ticks > 0 and v.get("kind") == "WARNING_RING":
                    kept_vfx.append(v)
                elif v["ttl"] > 1:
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

        self._ensure_ter_grid()
        self._stealthed_ids = {
            f.id for f in self.fighters
            if f.form != FormState.ELIMINATED and self._compute_is_stealthed(f)
        }

        # 2. 收集每個存活角色的觀測與指令（含模擬人腦延遲）
        actions: dict[str, BotAction] = {}
        if override_actions is not None:
            for f in self.fighters:
                if f.form == FormState.ELIMINATED:
                    continue
                if self.time_freeze_ticks > 0 and f.id != self.time_freeze_owner:
                    actions[f.id] = BotAction()
                    continue
                actions[f.id] = override_actions.get(f.id, BotAction())
        else:
            for f in self.fighters:
                if f.form == FormState.ELIMINATED:
                    continue
                if self.time_freeze_ticks > 0 and f.id != self.time_freeze_owner:
                    actions[f.id] = BotAction()
                    continue

                if f.is_human_controlled:
                    q = self.human_action_queue.get(f.id)
                    mv = self.human_move_state.get(f.id)
                    if mv and (self.tick - mv[4]) <= 12:
                        mx, my, ax, ay, _ = mv
                    else:
                        mx, my, ax, ay = 0.0, 0.0, f.facing_x, f.facing_y
                    if q:
                        queued = q.popleft()
                        queued.move_x = mx
                        queued.move_y = my
                        queued.aim_x = ax
                        queued.aim_y = ay
                        actions[f.id] = queued
                    else:
                        actions[f.id] = BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay)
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
            if self.action_recorder is not None:
                self.action_recorder.record_tick(actions)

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
    def _armor_combo_names(self, f: Fighter) -> list[str]:
        armors = [ARMOR_POOL[aid] for aid in f.driver.equipped_armors if aid in ARMOR_POOL]
        if len(armors) < 2:
            return []
        cats = [a.category for a in armors]
        elems = {a.attack_element for a in armors if a.attack_element != Element.NONE}
        combos: list[str] = []
        if "WEAPON" in cats and ("SPECIAL" in cats or "HIGH" in cats):
            combos.append("攻守一體")
        if "WEAPON" in cats and "MOBILITY" in cats:
            combos.append("空戰突襲")
        if cats.count("WEAPON") >= 2:
            combos.append("雙武共鳴")
        if len(elems) >= 2:
            combos.append("元素共鳴")
        return combos

    def _armor_stats(self, f: Fighter) -> dict[str, float]:
        armors = [ARMOR_POOL[aid] for aid in f.driver.equipped_armors if aid in ARMOR_POOL]
        if not armors:
            return {"atk_bonus": 0.0, "def_bonus": 0.0, "speed_bonus": 0.0}
        # 多槽位裝備時，能力額外倍率採平均計算，並疊加多槽組合協同效果
        n = len(armors)
        atk_b = sum(a.atk_bonus for a in armors) / n
        def_b = sum(a.def_bonus for a in armors) / n
        spd_b = sum(a.speed_bonus for a in armors) / n
        combos = self._armor_combo_names(f)
        if "攻守一體" in combos:
            atk_b += 0.08
            def_b += 0.08
        if "空戰突襲" in combos:
            atk_b += 0.06
            spd_b += 0.08
        if "雙武共鳴" in combos:
            atk_b += 0.12
        if "元素共鳴" in combos:
            atk_b += 0.10
        return {
            "atk_bonus": atk_b,
            "def_bonus": def_b,
            "speed_bonus": spd_b,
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

    def _is_flyer_mobility(self, f: Fighter) -> bool:
        if f.driver.equipped_power in ("fire_bird", "silent_eagle"):
            return True
        return "angel_wings" in f.driver.equipped_armors

    def _vision_radius(self, f: Fighter) -> float:
        p = POWER_POOL[f.driver.equipped_power]
        base = AIR_VISION if (f.z_layer == ZLayer.AIR or f.standing_elev >= 3.0) else BASE_VISION
        high_bonus = 4.0 if f.standing_elev >= 3.5 else 0.0
        armor_vis = max((ARMOR_POOL[aid].vision_bonus for aid in f.driver.equipped_armors if aid in ARMOR_POOL), default=0.0)
        vr = base + high_bonus + p.vision_bonus + armor_vis
        if p.id == "mind_read" and f.driver.special_form_active:
            vr *= 1.35
        if f.xray_boost_ticks > 0:
            vr *= 5.0
        return vr

    def _directional_vision(self, viewer: Fighter, dx: float, dy: float, base_vr: float) -> float:
        """身前 180° 滿視野，背後視野依朝向平滑縮小至 REAR_VISION_RATIO (55%)。"""
        d = math.hypot(dx, dy)
        if d < 1e-4:
            return base_vr
        dot = (dx * viewer.facing_x + dy * viewer.facing_y) / d
        if dot >= 0.0:
            return base_vr
        return base_vr * (1.0 + (1.0 - REAR_VISION_RATIO) * dot)

    def _has_xray(self, f: Fighter) -> float:
        p = POWER_POOL[f.driver.equipped_power]
        xray = p.xray_radius * (1.5 if f.driver.special_form_active else 1.0)
        if f.xray_boost_ticks > 0:
            xray = max(xray, self._vision_radius(f))
        if p.id == "silent_eagle" and f.driver.special_form_active and f.z_layer == ZLayer.AIR:
            xray = max(xray, self._vision_radius(f))
        if any(ARMOR_POOL[aid].grants_xray for aid in f.driver.equipped_armors if aid in ARMOR_POOL):
            xray = max(xray, self._vision_radius(f))
        return xray

    def _current_active_range(self, f: Fighter) -> float:
        if f.pending_finisher_id:
            if f.pending_finisher_id.startswith("power:"):
                pid = f.pending_finisher_id.split(":", 1)[1]
                power_ranges = {
                    "mind_read": 14.0, "telekinesis": 12.0, "chaos_qilin": 12.0,
                    "earth_dragon": 10.0, "stretch": 9.5, "blink": 9.0,
                    "water_dragon": 8.5, "bloody_wolf": 8.5, "absolute_iron": 8.5,
                    "giant_strength": 7.5, "forest_cat": 7.5, "killer_rabbit": 7.5,
                    "deadly_snake": 7.0, "fire_bird": 6.0, "metal_lion": 6.0,
                    "wood_turtle": 5.5, "circuit": 5.5,
                }
                return power_ranges.get(pid, 7.0)
            if f.pending_finisher_id.startswith("armor:"):
                aid = f.pending_finisher_id.split(":", 1)[1]
                armor_ranges = {
                    "triple_cannon": 24.0,
                    "blink_boots": 9.0,
                    "finisher_sword": 8.0,
                    "creation_gauntlet": 7.5,
                    "reaper_scythe": 6.6,
                    "reflect_cloak": 5.5,
                }
                return armor_ranges.get(aid, 6.0)
            if f.pending_finisher_id in FINISHER_POOL:
                fin = FINISHER_POOL[f.pending_finisher_id]
                if fin.id == "divine_judgment":
                    return 28.0
                if fin.id == "sacred_dance":
                    return 18.0
                if fin.id == "venom_throw":
                    return 16.0
                if fin.id in ("fantasy_drop", "true_final_fantasy_drop"):
                    return fin.dash_distance
                if fin.id == "iaido_finisher":
                    return fin.dash_distance + fin.range_radius * 0.5
                if fin.id in ("tidal_surf", "permafrost_spin", "strangle_slam", "final_impact"):
                    return fin.dash_distance + fin.range_radius * 0.9
                if fin.id == "blazing_strike":
                    return fin.range_radius * 1.45
                if fin.id == "god_time_count":
                    return 14.0
                return fin.range_radius
        p_def = POWER_POOL[f.driver.equipped_power]
        weapon_id = self._primary_weapon_armor(f)
        mode = f.attack_mode
        if mode == AttackMode.POWER and not p_def.has_special_attack:
            mode = AttackMode.ARMOR if weapon_id else AttackMode.BASIC
        if mode == AttackMode.ARMOR and not weapon_id:
            mode = AttackMode.BASIC
        high_range_mult = 1.15 if f.standing_elev >= 3.5 else 1.0
        if mode == AttackMode.POWER:
            if p_def.special_attack_range >= 5.0:
                return p_def.special_attack_range * high_range_mult
            return p_def.special_attack_range * p_def.melee_range_mult + p_def.melee_range_bonus
        if mode == AttackMode.ARMOR and weapon_id:
            w = ARMOR_POOL[weapon_id]
            if w.attack_style in ("SHOOT", "ARROW", "SPREAD", "FLAME", "WAVE", "CANNON"):
                return w.attack_range * high_range_mult
            return w.attack_range * p_def.melee_range_mult + p_def.melee_range_bonus + (1.6 if f.enchant_charges > 0 else 0.0)
        return 3.2 * p_def.melee_range_mult + p_def.melee_range_bonus

    def _ensure_ter_grid(self) -> None:
        key = (self._ter_version, len(self.arena.terrains), id(self.arena.terrains[0]) if self.arena.terrains else 0)
        if self._ter_grid_key == key:
            return
        grid: dict[tuple[int, int], list[TerrainPatch]] = {}
        steams: list[TerrainPatch] = []
        cell = 20.0
        for ter in self.arena.terrains:
            if ter.kind == "STEAM":
                steams.append(ter)
            gx0 = int((ter.x - ter.radius) // cell)
            gx1 = int((ter.x + ter.radius) // cell)
            gy0 = int((ter.y - ter.radius) // cell)
            gy1 = int((ter.y + ter.radius) // cell)
            for gx in range(gx0, gx1 + 1):
                for gy in range(gy0, gy1 + 1):
                    bucket = grid.get((gx, gy))
                    if bucket is None:
                        grid[(gx, gy)] = [ter]
                    else:
                        bucket.append(ter)
        self._ter_grid = grid
        self._steam_terrains = steams
        self._ter_grid_key = key

    def _query_ter_box(self, min_x: float, max_x: float, min_y: float, max_y: float) -> list[TerrainPatch]:
        self._ensure_ter_grid()
        cell = 20.0
        gx0 = int(min_x // cell)
        gx1 = int(max_x // cell)
        gy0 = int(min_y // cell)
        gy1 = int(max_y // cell)
        if gx0 == gx1 and gy0 == gy1:
            return self._ter_grid.get((gx0, gy0), [])
        seen: set[int] = set()
        out: list[TerrainPatch] = []
        for gx in range(gx0, gx1 + 1):
            for gy in range(gy0, gy1 + 1):
                for ter in self._ter_grid.get((gx, gy), ()):
                    tid = id(ter)
                    if tid not in seen:
                        seen.add(tid)
                        out.append(ter)
        return out

    def _line_blocked_by_steam(self, x1: float, y1: float, x2: float, y2: float) -> bool:
        self._ensure_ter_grid()
        steams = self._steam_terrains
        if not steams:
            return False
        steps = 6
        for s in range(1, steps + 1):
            t = s / steps
            px = x1 + (x2 - x1) * t
            py = y1 + (y2 - y1) * t
            for st in steams:
                if (px - st.x) ** 2 + (py - st.y) ** 2 <= st.radius * st.radius:
                    return True
        return False

    def _compute_is_stealthed(self, f: Fighter) -> bool:
        if f.stealth_ticks > 0:
            return True
        p = POWER_POOL[f.driver.equipped_power]
        if p.stealth_in_grass and f.z_layer == ZLayer.GROUND:
            self._ensure_ter_grid()
            for ter in self._ter_grid.get((int(f.x // 20.0), int(f.y // 20.0)), ()):
                if ter.kind == "GRASS":
                    dx = f.x - ter.x
                    dy = f.y - ter.y
                    if dx * dx + dy * dy <= ter.radius * ter.radius:
                        return True
        return False

    def _is_stealthed(self, f: Fighter) -> bool:
        if f.id in self._stealthed_ids:
            return True
        return self._compute_is_stealthed(f)

    def _ensure_obs_grid(self) -> None:
        n_obs = len(self.arena.obstacles)
        if self._obs_grid_version == self._obs_version and self._obs_grid_count == n_obs:
            return
        grid: dict[tuple[int, int], list[Obstacle]] = {}
        cell = 20.0
        for obs in self.arena.obstacles:
            pad_x = obs.width * 0.5 + 1.0
            pad_y = obs.height * 0.5 + 1.0
            gx0 = int((obs.x - pad_x) // cell)
            gx1 = int((obs.x + pad_x) // cell)
            gy0 = int((obs.y - pad_y) // cell)
            gy1 = int((obs.y + pad_y) // cell)
            for gx in range(gx0, gx1 + 1):
                for gy in range(gy0, gy1 + 1):
                    bucket = grid.get((gx, gy))
                    if bucket is None:
                        grid[(gx, gy)] = [obs]
                    else:
                        bucket.append(obs)
        self._obs_grid = grid
        self._obs_grid_count = n_obs
        self._obs_grid_version = self._obs_version

    def _query_obs_box(self, min_x: float, max_x: float, min_y: float, max_y: float) -> list[Obstacle]:
        self._ensure_obs_grid()
        cell = 20.0
        gx0 = int(min_x // cell)
        gx1 = int(max_x // cell)
        gy0 = int(min_y // cell)
        gy1 = int(max_y // cell)
        if gx0 == gx1 and gy0 == gy1:
            return self._obs_grid.get((gx0, gy0), [])
        seen: set[int] = set()
        out: list[Obstacle] = []
        for gx in range(gx0, gx1 + 1):
            for gy in range(gy0, gy1 + 1):
                for obs in self._obs_grid.get((gx, gy), ()):
                    oid = id(obs)
                    if oid not in seen:
                        seen.add(oid)
                        out.append(obs)
        return out

    def _surface_elevation_at(self, px: float, py: float) -> float:
        """查詢 (px, py) 腳下可站立高處（建築屋頂 / 高牆 / 掩體頂）的高度；樹木不可站立。"""
        self._ensure_obs_grid()
        best = 0.0
        for obs in self._obs_grid.get((int(px // 20.0), int(py // 20.0)), ()):
            if obs.kind == "TREE":
                continue
            if abs(px - obs.x) <= obs.width * 0.5 + 0.45 and abs(py - obs.y) <= obs.height * 0.5 + 0.45:
                if obs.elev_h > best:
                    best = obs.elev_h
        return best

    def _is_blocked(self, px: float, py: float, z_layer: ZLayer, ignore_low: bool = False, standing_elev: float = 0.0, mobility_kind: str = "FLY") -> bool:
        self._ensure_obs_grid()
        for obs in self._obs_grid.get((int(px // 20.0), int(py // 20.0)), ()):
            if abs(px - obs.x) <= obs.width * 0.5 + 0.7 and abs(py - obs.y) <= obs.height * 0.5 + 0.7:
                if z_layer == ZLayer.AIR:
                    if obs.kind == "TREE":
                        return True
                    # 普通跳躍僅能越過/登上相對高度 <= 4.2m 的平台；高樓須靠飛行或階梯分層跳躍
                    if mobility_kind == "JUMP" and obs.elev_h > standing_elev + 4.2:
                        return True
                    continue
                if ignore_low and not obs.is_high:
                    continue
                # 已站在等高或更高屋頂上時，可在該屋頂自由移動
                if standing_elev >= obs.elev_h - 0.5 and obs.kind != "TREE":
                    continue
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
        """安全位移輔助：分段碰撞檢測，防止任何突進/閃避/擊退穿牆卡死，並處理登頂與下屋頂平滑落回。"""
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
                if not self._is_blocked(cand_x, f.y, f.z_layer, ignore_low=ignore_low, standing_elev=f.standing_elev, mobility_kind=f.z_mobility_kind):
                    f.x = cand_x
                    moved_any = True
                else:
                    hit_wall = True
                if not self._is_blocked(f.x, cand_y, f.z_layer, ignore_low=ignore_low, standing_elev=f.standing_elev, mobility_kind=f.z_mobility_kind):
                    f.y = cand_y
                    moved_any = True
                else:
                    hit_wall = True
                if not moved_any:
                    break
            else:
                if self._is_blocked(cand_x, cand_y, f.z_layer, ignore_low=ignore_low, standing_elev=f.standing_elev, mobility_kind=f.z_mobility_kind):
                    hit_wall = True
                    break
                f.x = cand_x
                f.y = cand_y
        # 若原本站在高處屋頂，但已走出屋頂邊緣且無滯空倒數，進入短暫平順下墜弧度
        if f.standing_elev > 0.0:
            new_elev = self._surface_elevation_at(f.x, f.y)
            if new_elev <= 0.1:
                prev_elev = f.standing_elev
                f.standing_elev = 0.0
                if f.z_air_timer <= 0:
                    f.z_layer = ZLayer.AIR
                    f.z_air_timer = 8
                    f.z_air_max = 8
                    f.fall_start_elev = prev_elev
                    f.z_mobility_kind = "FALL"
            else:
                f.standing_elev = new_elev
        return hit_wall

    def _land_fighter_to_ground(self, f: Fighter, allow_roof: bool = True) -> None:
        f.z_air_timer = 0
        f.fall_start_elev = 0.0
        roof_h = self._surface_elevation_at(f.x, f.y) if allow_roof else 0.0
        if roof_h > 0.1 and (f.standing_elev >= roof_h - 0.5 or f.z_layer == ZLayer.AIR):
            f.standing_elev = roof_h
            f.z_layer = ZLayer.AIR
        else:
            f.standing_elev = 0.0
            f.z_layer = ZLayer.GROUND
            if self._is_blocked(f.x, f.y, ZLayer.GROUND):
                f.x, f.y = self._find_safe_spawn(f.x, f.y)

    def _line_blocked_by_obstacle(self, x1: float, y1: float, x2: float, y2: float, high_only: bool = True) -> bool:
        min_x = min(x1, x2)
        max_x = max(x1, x2)
        min_y = min(y1, y2)
        max_y = max(y1, y2)
        candidates = []
        for obs in self._query_obs_box(min_x, max_x, min_y, max_y):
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
        for obs in self._query_obs_box(cx - radius, cx + radius, cy - radius, cy + radius):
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
        if removed:
            for obs in removed:
                self.arena.obstacles.remove(obs)
                self.add_event("DESTRUCT", "可破壞掩體遭擊碎！", obs.x, obs.y, "#cbd5e1")
            self._obs_version += 1

    # ------------------------------------------------------------------
    # 受限視野觀測輸出（含掩體與地形，供 AI Bot 進行戰術與避障決策）
    # ------------------------------------------------------------------
    def _shop_costs_for(self, f: Fighter) -> dict[str, int]:
        is_std = (self.schedule_mode == "STANDARD")
        return {
            "draw": 25 if is_std else 20,
            "sell": 12,
            "upgrade_power": (50 if f.driver.power_level == 1 else 100) if is_std else 30,
            "upgrade_driver": (55 if (f.driver.armor_slots + f.driver.finisher_slots) <= 2 else 90) if is_std else 40,
        }

    def get_static_map_info(self) -> dict[str, Any]:
        return {
            "map_size": MAP_SIZE,
            "cell_size": CELL_SIZE,
            "schedule_mode": self.schedule_mode,
            "zone_layout": [list(row) for row in ZONE_LAYOUT],
            "vending_machines": [
                {"id": vm.id, "x": round(vm.x, 2), "y": round(vm.y, 2)}
                for vm in self.arena.vending_machines
            ],
            "static_obstacles": [
                {
                    "id": o.id,
                    "x": round(o.x, 2),
                    "y": round(o.y, 2),
                    "w": o.width,
                    "h": o.height,
                    "is_high": o.is_high,
                    "destructible": o.destructible,
                    "kind": o.kind,
                    "elev_h": o.elev_h,
                }
                for o in self.arena.obstacles
            ],
        }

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
            if not blocked:
                blocked = self._line_blocked_by_steam(f.x, f.y, other.x, other.y)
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
                "vx": round(other.vx, 3),
                "vy": round(other.vy, 3),
                "facing_x": round(other.facing_x, 3),
                "facing_y": round(other.facing_y, 3),
                "z_layer": int(other.z_layer),
                "standing_elev": round(other.standing_elev, 2),
                "elev": round(other.standing_elev if other.standing_elev > 0.1 else (4.5 if other.z_layer == ZLayer.AIR else 0.0), 2),
                "form": other.form.value,
                "low_energy_fx": low_fx,
                "switching": other.switching_ticks > 0,
                "casting": other.casting_ticks > 0,
                "defending": other.defend_ticks > 0,
                "armors": list(other.driver.equipped_armors),
                "power": other.driver.equipped_power,
                "special_form": other.driver.special_form_active,
                "statuses": [s.value for s in other.statuses.keys()],
            })

        visible_projectiles = []
        for p in self.projectiles:
            dx = p.x - f.x
            dy = p.y - f.y
            if dx * dx + dy * dy <= vis_r2:
                visible_projectiles.append({
                    "id": p.id,
                    "owner_id": p.owner_id,
                    "x": round(p.x, 2),
                    "y": round(p.y, 2),
                    "vx": round(p.vx, 3),
                    "vy": round(p.vy, 3),
                    "z_layer": int(p.z_layer),
                    "radius": round(p.radius, 2),
                    "element": p.element.value,
                    "style": p.style,
                    "ttl_ticks": p.ttl_ticks,
                    "is_3d": p.is_3d,
                })

        visible_warnings = []
        for ps in self.pending_strikes:
            sx = float(ps.get("x", 0.0))
            sy = float(ps.get("y", 0.0))
            sr = float(ps.get("r", 4.0))
            if (sx - f.x) ** 2 + (sy - f.y) ** 2 <= (vis_r + sr) ** 2:
                visible_warnings.append({
                    "kind": "STRIKE",
                    "x": round(sx, 2),
                    "y": round(sy, 2),
                    "r": round(sr, 2),
                    "eta_ticks": int(ps.get("delay", 0)),
                })
        for dev in self.arena.devices:
            if dev.kind == "CAR" and dev.triggered and dev.fuse_ticks > 0:
                if (dev.x - f.x) ** 2 + (dev.y - f.y) ** 2 <= (vis_r + 6.5) ** 2:
                    visible_warnings.append({
                        "kind": "CAR_FUSE",
                        "x": round(dev.x, 2),
                        "y": round(dev.y, 2),
                        "r": 6.0,
                        "eta_ticks": dev.fuse_ticks,
                    })

        known_vms = self._known_vms_cache
        cutoff = self.tick - TICK_RATE
        recent_actions = sum(1 for ts in f.action_timestamps if ts > cutoff)
        apm_remaining = max(0, MAX_ACTIONS_PER_SEC - recent_actions)

        visible_monsters = []
        for m in self.arena.monsters:
            if m.hp <= 0:
                continue
            dx = m.x - f.x
            dy = m.y - f.y
            if dx * dx + dy * dy <= vis_r2:
                visible_monsters.append({
                    "id": m.id,
                    "kind": m.kind,
                    "element": m.element.value,
                    "is_boss": m.is_boss,
                    "is_elite": m.is_elite,
                    "x": round(m.x, 2),
                    "y": round(m.y, 2),
                    "hp": round(m.hp, 1),
                    "max_hp": m.max_hp,
                    "spawning": m.spawn_anim_ticks > 0,
                    "statuses": [s.value for s in m.statuses.keys()],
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
        obs_cands = self._query_obs_box(f.x - vis_r - 10.0, f.x + vis_r + 10.0, f.y - vis_r - 10.0, f.y + vis_r + 10.0)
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
            for o in obs_cands
            if (o.x - f.x) ** 2 + (o.y - f.y) ** 2 <= (vis_r + max(o.width, o.height) * 0.5) ** 2
        ]
        ter_cands = self._query_ter_box(f.x - vis_r - 12.0, f.x + vis_r + 12.0, f.y - vis_r - 12.0, f.y + vis_r + 12.0)
        visible_terrains = [
            {"id": t.id, "kind": t.kind, "x": round(t.x, 2), "y": round(t.y, 2), "r": t.radius}
            for t in ter_cands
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
                "vx": round(f.vx, 3),
                "vy": round(f.vy, 3),
                "facing_x": round(f.facing_x, 3),
                "facing_y": round(f.facing_y, 3),
                "z_layer": int(f.z_layer),
                "standing_elev": round(f.standing_elev, 2),
                "elev": round(f.standing_elev if f.standing_elev > 0.1 else (4.5 if f.z_layer == ZLayer.AIR else 0.0), 2),
                "form": f.form.value,
                "energy": round(f.energy, 2),
                "max_energy": f.max_energy,
                "finisher_slots_energy": round(f.finisher_slots_energy, 2),
                "max_finisher_slots_energy": f.max_finisher_slots_energy,
                "coins": f.coins,
                "shop_costs": self._shop_costs_for(f),
                "attack_mode": f.attack_mode.value,
                "power": f.driver.equipped_power,
                "power_level": f.driver.power_level,
                "special_form_unlocked": f.driver.special_form_unlocked,
                "special_form_active": f.driver.special_form_active,
                "armors": list(f.driver.equipped_armors),
                "armor_combos": self._armor_combo_names(f),
                "finishers": list(f.driver.equipped_finishers),
                "armor_slots": f.driver.armor_slots,
                "finisher_slots": f.driver.finisher_slots,
                "bag_powers": list(f.bag_powers),
                "bag_armors": list(f.bag_armors),
                "bag_finishers": list(f.bag_finishers),
                "has_final_enhancer": f.has_final_enhancer,
                "has_z_mobility": self._has_z_mobility(f),
                "enchant_charges": f.enchant_charges,
                "enchant_element": f.enchant_element.value,
                "enchant_source": f.enchant_source_id,
                "defending": f.defend_ticks > 0,
                "stealthed": self._is_stealthed(f),
                "stealth_ticks": f.stealth_ticks,
                "casting": f.casting_ticks > 0,
                "casting_ticks": f.casting_ticks,
                "switching": f.switching_ticks > 0,
                "switching_ticks": f.switching_ticks,
                "invuln_ticks": f.invuln_ticks,
                "pending_finisher_id": f.pending_finisher_id,
                "pending_finisher_ticks": f.pending_finisher_ticks,
                "apm_remaining": apm_remaining,
                "vision_radius": round(vis_r, 1),
                "xray_radius": round(xray_r, 1),
                "statuses": [s.value for s in f.statuses.keys()],
                "cooldowns": {
                    "attack": f.attack_cd,
                    "dodge": f.dodge_cd,
                    "power_active": f.power_active_cd,
                    "finisher": f.finisher_cd,
                    "armor_special": f.armor_special_cd,
                    "detransform": f.detransform_cd,
                },
            },
            "visible_fighters": visible_fighters,
            "visible_projectiles": visible_projectiles,
            "visible_warnings": visible_warnings,
            "visible_monsters": visible_monsters,
            "visible_drops": visible_drops,
            "visible_devices": visible_devices,
            "visible_vending_machines": visible_vms,
            "known_vending_machines": known_vms,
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
            "detransform_cd",
            "attack_anim_ticks",
            "xray_boost_ticks",
            "z_mobility_cd",
            "dash_anim_ticks",
            "hit_react_ticks",
            "transform_anim_ticks",
        ):
            val = getattr(f, attr)
            if val > 0:
                setattr(f, attr, val - 1)

        # Z 軸滯空倒數與屋頂登高邏輯：若滯空結束時腳下正位於建築/高牆/掩體頂部，穩穩降落於高處並維持 Z=AIR 制高優勢！
        if f.z_layer == ZLayer.AIR:
            if f.z_air_timer > 0:
                f.z_air_timer -= 1
            if f.z_air_timer <= 0:
                roof_h = self._surface_elevation_at(f.x, f.y)
                if roof_h > 0.1:
                    f.standing_elev = roof_h
                    # 站在高處屋頂保持高地優勢，走出屋頂後才落回地面
                else:
                    f.standing_elev = 0.0
                    f.z_layer = ZLayer.GROUND
                    if self._is_blocked(f.x, f.y, ZLayer.GROUND):
                        f.x, f.y = self._find_safe_spawn(f.x, f.y)
        elif f.standing_elev > 0.0:
            # 地面狀態檢查屋頂是否被摧毀
            if self._surface_elevation_at(f.x, f.y) <= 0.1:
                f.standing_elev = 0.0

        # 10-15 分鐘經濟節奏：STANDARD 模式每 10 秒提供存活低保 +2 金幣（避免中後期刷光野怪後經濟死水）
        if self.schedule_mode == "STANDARD" and self.tick > 0 and self.tick % 200 == 0:
            f.coins += 2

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

        is_cc = any(s in f.statuses for s in (StatusType.PARALYZE, StatusType.FREEZE, StatusType.SLEEP, StatusType.STUN))
        if f.pending_finisher_ticks > 0:
            if f.form != FormState.TRANSFORMED:
                f.pending_finisher_id = None
                f.pending_finisher_ticks = 0
                f.pending_finisher_max = 0
            elif not is_cc:
                f.pending_finisher_ticks -= 1
                if f.pending_finisher_id == "divine_judgment":
                    f.xray_boost_ticks = max(f.xray_boost_ticks, 4)
                elif f.pending_finisher_id in ("fantasy_drop", "true_final_fantasy_drop"):
                    f.z_layer = ZLayer.AIR
                    f.z_air_timer = max(f.z_air_timer, 4)
                if f.pending_finisher_ticks == 0:
                    self._execute_finisher_stage2(f, None)

        # 檢查所在宮格是否已掉落（含站在崩塌建築/高台頂部的角色）
        r, c = self.arena.cell_of(f.x, f.y)
        if self.arena.grid_status[r][c] == "DROPPED" and (f.z_layer == ZLayer.GROUND or (f.z_air_timer <= 0 and f.standing_elev > 0.0)):
            self._eliminate_fighter(f, None, "宮格崩落淘汰")
            return

        # 若處於麻痺、凍結、睡眠、暈眩則無法執行自主操作
        if is_cc:
            f.switching_ticks = 0
            f.pending_switch_action = None
            f.casting_ticks = 0
            f.pending_cast_action = None
            f.last_decision = "控場無法行動"
            return

        # 4. 處理正在進行中的切換 Armor / Finisher 讀條
        if f.switching_ticks > 0:
            f.switching_ticks -= 1
            f.last_decision = f"切換裝備讀條 ({f.switching_ticks})"
            if f.switching_ticks == 0 and f.pending_switch_action:
                self._complete_switch_equip(f, f.pending_switch_action)
                f.pending_switch_action = None
            return

        # 4b. 處理正在進行中的販賣機操作讀條（期間無法移動，受擊會中斷暈眩）
        if f.casting_ticks > 0:
            f.casting_ticks -= 1
            f.last_decision = f"販賣機操作中 ({f.casting_ticks})"
            if f.casting_ticks == 0 and f.pending_cast_action:
                self._complete_vending_cast(f, f.pending_cast_action)
                f.pending_cast_action = None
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

        # 記錄動作分布與決策理由（供重播檢視）
        aname = act.action.value
        f.action_counts[aname] = f.action_counts.get(aname, 0) + 1
        if act.reason:
            f.last_decision = f"{act.reason} ({aname})" if aname != "NONE" else act.reason
        elif aname != "NONE":
            f.last_decision = aname
        elif math.hypot(act.move_x, act.move_y) > 0.1:
            f.last_decision = "移動走位"
        else:
            f.last_decision = "待機觀察"

        # 6. 地形接觸判定（水窪潮濕、火海灼燒、毒霧中毒）
        self._apply_terrain_effects(f)

        # 7. 操作頻率上限（APM Cap：每秒最多 MAX_ACTIONS_PER_SEC 次主動指令）與執行
        if act.action != ActionType.NONE:
            cutoff = self.tick - TICK_RATE
            f.action_timestamps = [ts for ts in f.action_timestamps if ts > cutoff]
            if len(f.action_timestamps) >= MAX_ACTIONS_PER_SEC:
                f.apm_throttled_count += 1
                return
            f.action_timestamps.append(self.tick)
        self._execute_action(f, act)

    def _apply_status(self, f: Fighter, status: StatusType, duration: int, attacker: Fighter | None = None) -> None:
        if status == StatusType.FREEZE and f.freeze_immune_ticks > 0:
            return
        if status == StatusType.PARALYZE and f.paralyze_immune_ticks > 0:
            return
        p_def = POWER_POOL[f.driver.equipped_power]
        # 完美獅子特殊形態免疫低階控場
        if p_def.id == "perfect_lion" and f.driver.special_form_active and status in (StatusType.POISON, StatusType.STUN):
            return
        # 聖潔盔甲等自動淨化（讀取 ArmorDef.auto_cleanse_cost）
        cleanse_costs = [
            ARMOR_POOL[aid].auto_cleanse_cost
            for aid in f.driver.equipped_armors
            if aid in ARMOR_POOL and ARMOR_POOL[aid].auto_cleanse_cost > 0.0
        ]
        if cleanse_costs and status in (StatusType.PARALYZE, StatusType.FREEZE, StatusType.SLEEP, StatusType.POISON, StatusType.STUN):
            cost = min(cleanse_costs)
            if f.finisher_slots_energy >= cost:
                f.finisher_slots_energy -= cost
                self.add_event("CLEANSE", f"{f.name} 聖潔盔甲淨化了 {status.value}！", f.x, f.y, "#fef08a")
                return
        out_mult = 1.0
        if attacker and status in (StatusType.POISON, StatusType.SLEEP):
            out_mult = POWER_POOL[attacker.driver.equipped_power].inflict_status_dur_mult
        adj_dur = max(1, int(duration * p_def.status_dur_mult * out_mult))
        f.statuses[status] = max(f.statuses.get(status, 0), adj_dur)

    def _process_statuses(self, f: Fighter) -> None:
        if f.freeze_immune_ticks > 0:
            f.freeze_immune_ticks -= 1
        if f.paralyze_immune_ticks > 0:
            f.paralyze_immune_ticks -= 1
        if StatusType.FREEZE not in f.statuses and f.freeze_progress > 0.0:
            f.freeze_progress = max(0.0, f.freeze_progress - 0.35)
        expired = []
        for s, t in f.statuses.items():
            if t <= 1:
                expired.append(s)
            else:
                f.statuses[s] = t - 1
        for s in expired:
            del f.statuses[s]
            if s == StatusType.FREEZE:
                f.freeze_immune_ticks = max(f.freeze_immune_ticks, 36)
            elif s == StatusType.PARALYZE:
                f.paralyze_immune_ticks = max(f.paralyze_immune_ticks, 22)

        # 中毒獨立作用：緩速與延長冷卻
        if StatusType.POISON in f.statuses and self.tick % 4 == 0:
            if f.finisher_cd > 0:
                f.finisher_cd += 1
            if f.armor_special_cd > 0:
                f.armor_special_cd += 1

    def _compute_move_speed(self, f: Fighter) -> float:
        """計算每 Tick 移動距離：肉身與變身移速明顯區隔（肉身無 Power/Armor 移速加成）。"""
        if f.form == FormState.HUMAN:
            base_speed = 8.4 / TICK_RATE
            mult = 0.78 if StatusType.POISON in f.statuses else 1.0
            return base_speed * mult

        p_def = POWER_POOL[f.driver.equipped_power]
        a_stats = self._armor_stats(f)
        base_speed = 12.2 / TICK_RATE
        mult = p_def.speed_mult + a_stats["speed_bonus"]
        if f.z_layer == ZLayer.AIR and f.z_air_timer > 0:
            mult *= 1.25 if p_def.id == "fire_bird" else 1.20
        if f.driver.special_form_active:
            mult *= 1.12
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
        return base_speed * mult

    def _is_on_ice(self, f: Fighter) -> bool:
        if f.z_layer != ZLayer.GROUND:
            return False
        self._ensure_ter_grid()
        for ter in self._ter_grid.get((int(f.x // 20.0), int(f.y // 20.0)), ()):
            if ter.kind == "ICE":
                if (f.x - ter.x) ** 2 + (f.y - ter.y) ** 2 <= ter.radius * ter.radius:
                    return True
        return False

    def _move_fighter(self, f: Fighter, mx: float, my: float) -> None:
        mag = math.hypot(mx, my)
        step_dist = self._compute_move_speed(f)
        on_ice = self._is_on_ice(f)
        if on_ice:
            # 冰面低摩擦滑行慣性：保留 82% 先前速度並混合 18% 新方向輸入
            if mag >= 1e-4:
                tx = (mx / mag) * step_dist
                ty = (my / mag) * step_dist
                f.vx = f.vx * 0.82 + tx * 0.18
                f.vy = f.vy * 0.82 + ty * 0.18
            else:
                f.vx *= 0.90
                f.vy *= 0.90
            if math.hypot(f.vx, f.vy) >= 0.02:
                hit = self._displace_fighter(f, f.vx, f.vy, slide=True)
                if hit:
                    f.vx *= 0.4
                    f.vy *= 0.4
            return

        if mag < 1e-4:
            f.vx = 0.0
            f.vy = 0.0
            return
        nx, ny = mx / mag, my / mag
        f.vx = nx * step_dist
        f.vy = ny * step_dist
        self._displace_fighter(f, f.vx, f.vy, slide=True)

    def _apply_terrain_effects(self, f: Fighter) -> None:
        if f.z_layer == ZLayer.AIR:
            return
        self._ensure_ter_grid()
        for ter in self._ter_grid.get((int(f.x // 20.0), int(f.y // 20.0)), ()):
            dx = f.x - ter.x
            dy = f.y - ter.y
            if dx * dx + dy * dy <= ter.radius * ter.radius:
                if ter.kind == "WATER":
                    self._apply_status(f, StatusType.WET, 60)
                elif ter.kind == "FIRE":
                    is_own = bool(ter.owner_id and ter.owner_id == f.id)
                    if not is_own:
                        self._apply_status(f, StatusType.BURN, 50)
                    self._apply_damage(f, 0.35 * (0.30 if is_own else 1.0), None, Element.FIRE)
                elif ter.kind == "POISON_CLOUD":
                    is_own = bool(ter.owner_id and ter.owner_id == f.id)
                    if not is_own:
                        self._apply_status(f, StatusType.POISON, 60)
                    self._apply_damage(f, 0.25 * (0.30 if is_own else 1.0), None, Element.NONE)

    def _execute_action(self, f: Fighter, act: BotAction) -> None:
        atype = act.action
        if atype == ActionType.NONE:
            return

        if atype == ActionType.TRANSFORM:
            if f.form == FormState.HUMAN and f.energy >= RETRANSFORM_THRESHOLD and f.detransform_cd == 0:
                f.form = FormState.TRANSFORMED
                f.invuln_ticks = 16  # 變身無敵保護
                f.detransform_cd = 12
                f.transform_anim_ticks = 8
                f.finisher_slots_energy = f.max_finisher_slots_energy  # 變身回滿必殺槽
                self._emit_vfx({"kind": "TRANSFORM_BURST", "subtype": "transform", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 3.8, "color": "#38bdf8", "ttl": 14, "max_ttl": 14})
                self.add_event("TRANSFORM", f"{f.name} 變身成功（無敵保護）", f.x, f.y, "#38bdf8")
            return

        if atype == ActionType.DETRANSFORM:
            if f.form == FormState.TRANSFORMED and f.detransform_cd == 0:
                f.form = FormState.HUMAN
                f.driver.special_form_active = False
                f.detransform_cd = 16
                f.transform_anim_ticks = 8
                self._land_fighter_to_ground(f, allow_roof=True)
                self._emit_vfx({"kind": "REVERT_BURST", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 2.4, "color": "#facc15", "ttl": 10, "max_ttl": 10})
                self.add_event("DETRANSFORM", f"{f.name} 主動解除變身（加速回能）", f.x, f.y, "#facc15")
            return

        if atype == ActionType.ACTIVATE_SPECIAL_FORM:
            if f.form == FormState.TRANSFORMED and f.driver.special_form_unlocked and not f.driver.special_form_active:
                f.driver.special_form_active = True
                f.invuln_ticks = 18  # 強化型態視同變身，有無敵
                f.transform_anim_ticks = 10
                self._emit_vfx({"kind": "TRANSFORM_BURST", "subtype": "awaken", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 5.2, "color": "#facc15", "ttl": 18, "max_ttl": 18})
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

        if atype == ActionType.SWAP_ARMOR:
            if act.item_id in f.bag_armors and act.item_id in ARMOR_POOL:
                f.switching_ticks = 6  # 切換讀條，期間被打會中斷並暈眩
                f.switching_max = 6
                f.pending_switch_action = {"kind": "ARMOR", "slot": act.slot_index, "item_id": act.item_id}
            return

        if atype == ActionType.SWAP_FINISHER:
            if act.item_id in f.bag_finishers and act.item_id in FINISHER_POOL:
                f.switching_ticks = 6  # 裝備／交換必殺同樣有切換讀條，期間被打會中斷並暈眩
                f.switching_max = 6
                f.pending_switch_action = {"kind": "FINISHER", "slot": act.slot_index, "item_id": act.item_id}
            return

        if f.form != FormState.TRANSFORMED:
            return

        cd_scale = self._cooldown_scale(f)

        if atype == ActionType.DEFEND:
            f.defend_ticks = 10
            return

        if atype == ActionType.DODGE and f.dodge_cd == 0:
            p_def = POWER_POOL[f.driver.equipped_power]
            sx, sy = f.x, f.y
            f.invuln_ticks = 9 if p_def.id in ("forest_cat", "mind_read") else 7
            f.dodge_cd = max(8, int(28 * p_def.dodge_cd_mult * cd_scale))
            self._displace_fighter(f, f.facing_x * 3.5, f.facing_y * 3.5, slide=True)
            f.dash_anim_ticks = 5
            f.dash_kind = "DASH"
            f.dash_from_x = sx
            f.dash_from_y = sy
            self._emit_vfx({"kind": "DASH_TRAIL", "x": sx, "y": sy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "color": "#38bdf8", "ttl": 8, "max_ttl": 8})

        elif atype == ActionType.SWITCH_ATTACK_MODE:
            order = [AttackMode.BASIC, AttackMode.ARMOR, AttackMode.POWER] if f.driver.equipped_armors else [AttackMode.BASIC, AttackMode.POWER]
            idx = order.index(f.attack_mode) if f.attack_mode in order else 0
            f.attack_mode = order[(idx + 1) % len(order)]

        elif atype == ActionType.Z_MOBILITY:
            if self._has_z_mobility(f) and f.pending_finisher_id not in ("fantasy_drop", "true_final_fantasy_drop"):
                if f.z_air_timer > 0:
                    if f.z_mobility_kind == "FLY":
                        f.z_mobility_kind = "FALL"
                        f.fall_start_elev = max(f.standing_elev, 3.6)
                        f.z_air_timer = 6
                        f.z_air_max = 6
                        f.z_mobility_cd = 10
                    return
                if f.z_mobility_cd > 0:
                    return
                was_ground = (f.z_layer == ZLayer.GROUND)
                is_fly = self._is_flyer_mobility(f)
                f.z_mobility_kind = "FLY" if is_fly else "JUMP"
                dur = (46 if f.driver.equipped_power == "silent_eagle" else 38) if is_fly else 18
                f.z_layer = ZLayer.AIR
                f.z_air_timer = dur
                f.z_air_max = dur
                f.z_mobility_cd = 12 if is_fly else 24
                if was_ground:
                    elem_str = "FIRE" if f.driver.equipped_power == "fire_bird" else "WIND"
                    self._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": 0, "r": 2.2, "element": elem_str, "color": "#e0f2fe", "ttl": 8, "max_ttl": 8})

        elif atype == ActionType.POWER_ACTIVE:
            if f.pending_finisher_id:
                f.stealth_ticks = 0
                self._execute_finisher_stage2(f, act)
            elif f.power_active_cd == 0:
                self._trigger_power_active(f, act)

        elif atype == ActionType.ARMOR_SPECIAL:
            if f.pending_finisher_id:
                f.stealth_ticks = 0
                self._execute_finisher_stage2(f, act)
            elif f.armor_special_cd == 0:
                self._trigger_armor_special(f, act.slot_index, act)

        elif atype == ActionType.ATTACK and f.pending_finisher_id:
            f.stealth_ticks = 0
            self._execute_finisher_stage2(f, act)

        elif atype == ActionType.ATTACK and f.attack_cd == 0:
            f.stealth_ticks = 0
            self._perform_attack(f)

        elif atype == ActionType.FINISHER and f.finisher_cd == 0:
            f.stealth_ticks = 0
            self._perform_finisher(f, act.slot_index, act)

    def _complete_switch_equip(self, f: Fighter, payload: dict[str, Any]) -> None:
        kind = payload.get("kind", "ARMOR")
        item_id = payload["item_id"]
        if kind == "FINISHER":
            slot = max(0, min(f.driver.finisher_slots - 1, int(payload.get("slot", 0))))
            if item_id not in f.bag_finishers:
                return
            f.bag_finishers.remove(item_id)
            if slot < len(f.driver.equipped_finishers):
                old = f.driver.equipped_finishers[slot]
                f.driver.equipped_finishers[slot] = item_id
                f.bag_finishers.append(old)
            else:
                f.driver.equipped_finishers.append(item_id)
            self.add_event("EQUIP", f"{f.name} 裝備必殺「{FINISHER_POOL[item_id].name}」至槽位 {slot + 1}", f.x, f.y, "#f43f5e")
            return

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
        if f.driver.equipped_power == "chaos_qilin":
            self._apply_weapon_enchant(f, "chaos_qilin", self.rng.choice(NON_NONE_ELEMENTS))
            self._emit_vfx({
                "kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 2.6,
                "element": f.enchant_element.value, "color": "#c084fc", "label": "✨ 混沌切換附魔!", "ttl": 10, "max_ttl": 10,
            })
        self.add_event("EQUIP", f"{f.name} 裝備武裝「{ARMOR_POOL[item_id].name}」至槽位 {slot + 1}", f.x, f.y, "#38bdf8")

    def _trigger_power_active(self, f: Fighter, act: BotAction | None = None) -> None:
        if f.pending_finisher_id:
            self._execute_finisher_stage2(f, act)
            return
        p = POWER_POOL[f.driver.equipped_power]
        instant_self_buffs = ("invisible", "motor", "engine_core", "iron_shell", "silent_eagle", "time_power")
        if p.id not in instant_self_buffs:
            f.pending_finisher_id = f"power:{p.id}"
            f.pending_finisher_slot = 0
            f.pending_finisher_ticks = 60
            f.pending_finisher_max = 60
            f.power_active_cd = 4
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 8, 8, "CAST_CHANNEL"
            self._emit_vfx({
                "kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 2.8,
                "element": p.special_attack_element.value, "color": "#38bdf8",
                "label": f"⚡ 已準備「{p.active_name}」— 左鍵釋放!", "ttl": 14, "max_ttl": 14,
            })
            self.add_event("FINISHER", f"{f.name} 蓄力準備「{p.active_name}」（左鍵指定目標釋放）！", f.x, f.y, "#38bdf8")
            return
        self._execute_power_active_stage2(f, p.id, act)

    def _execute_power_active_stage2(self, f: Fighter, pid: str, act: BotAction | None = None) -> None:
        p = POWER_POOL[pid]
        f.power_active_cd = max(20, int(p.active_cooldown * self._cooldown_scale(f)))

        if p.id == "fire_bird":
            f.z_layer = ZLayer.AIR
            f.z_air_timer = 70 if f.driver.special_form_active else 60
            f.z_air_max = f.z_air_timer
            f.z_mobility_kind = "FLY"
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "CAST_ROAR"
            self._add_dynamic_terrain("FIRE", f.x, f.y, 2.8, ttl_ticks=80, owner_id=f.id)
            self._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": 0, "r": 3.2, "element": "FIRE", "color": "#f97316", "label": "🔥 烈焰升空!", "ttl": 12, "max_ttl": 12})
        elif p.id == "wood_turtle":
            f.super_armor_ticks = 45
            f.defend_ticks = 45
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "CAST_CHANNEL"
            self._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 5.5, "element": "WIND", "color": "#22c55e", "label": "🛡 龜甲催眠!", "ttl": 12, "max_ttl": 12})
            for other in self.fighters:
                if other.id != f.id and other.form != FormState.ELIMINATED:
                    if math.hypot(other.x - f.x, other.y - f.y) <= 5.5:
                        self._add_sleep_progress(other, 55.0, attacker=f)
            for m in self.arena.monsters:
                if m.hp > 0 and math.hypot(m.x - f.x, m.y - f.y) <= 5.5:
                    self._add_monster_sleep_progress(m, 55.0, attacker=f)
        elif p.id == "earth_dragon":
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 12, 12, "SLAM"
            wx, wy = self._resolve_aim_point(f, act, 4.0, 10.0)
            wx = max(3.0, min(MAP_SIZE - 3.0, wx))
            wy = max(3.0, min(MAP_SIZE - 3.0, wy))
            new_obs = Obstacle(self._next_id("obs"), wx, wy, 4.0, 2.5, is_high=False, destructible=True, hp=80.0)
            self.arena.obstacles.append(new_obs)
            self._obs_version += 1
            self._emit_vfx({"kind": "SLAM", "x": f.x, "y": f.y, "tx": wx, "ty": wy, "z": 0, "r": 3.6, "element": "NONE", "label": "🪨 岩壁隆起!", "ttl": 12, "max_ttl": 12})
            # 確保岩壁隆起不會把任何角色卡在掩體內部
            for other in self.fighters:
                if other.form != FormState.ELIMINATED and other.z_layer == ZLayer.GROUND:
                    if abs(other.x - new_obs.x) <= new_obs.width * 0.5 + 0.7 and abs(other.y - new_obs.y) <= new_obs.height * 0.5 + 0.7:
                        other.x, other.y = self._find_safe_spawn(other.x, other.y)
        elif p.id == "metal_lion":
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 12, 12, "CAST_ROAR"
            self._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 6.0, "element": "NONE", "color": "#facc15", "label": "🦁 獅吼破防!", "ttl": 12, "max_ttl": 12})
            self._aoe_hit(f, f.x, f.y, 6.0, 12.0, Element.NONE, push_force=4.0, is_3d=False, ignores_defense=True)
            for other in self.fighters:
                if other.id != f.id and other.form != FormState.ELIMINATED and math.hypot(other.x - f.x, other.y - f.y) <= 6.0:
                    if other.switching_ticks > 0:
                        other.switching_ticks = 0
                        other.pending_switch_action = None
                        self._apply_status(other, StatusType.STUN, 35)
        elif p.id == "water_dragon":
            sx, sy = f.x, f.y
            self._displace_fighter(f, f.facing_x * 5.5, f.facing_y * 5.5, slide=True)
            f.dash_anim_ticks, f.dash_from_x, f.dash_from_y = 5, sx, sy
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "THRUST"
            self._add_dynamic_terrain("WATER", f.x, f.y, 4.5, ttl_ticks=140, owner_id=f.id)
            self._emit_vfx({"kind": "DASH_TRAIL", "x": sx, "y": sy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "color": "#38bdf8", "ttl": 10, "max_ttl": 10})
            self._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": 0, "r": 4.5, "element": "WATER", "color": "#38bdf8", "label": "🌊 水蛟奔騰!", "ttl": 12, "max_ttl": 12})
        elif p.id == "invisible":
            f.stealth_ticks = 80
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 8, 8, "CAST_CHANNEL"
            self._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 2.6, "element": "NONE", "color": "#818cf8", "label": "👻 光學隱形!", "ttl": 12, "max_ttl": 12})
        elif p.id == "stretch":
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "WHIP"
            tx, ty = f.x + f.facing_x * 4.5, f.y + f.facing_y * 4.5
            self._emit_vfx({"kind": "THRUST", "x": f.x, "y": f.y, "tx": tx, "ty": ty, "z": int(f.z_layer), "element": "NONE", "label": "💥 伸縮拉扯!", "ttl": 10, "max_ttl": 10})
            self._aoe_hit(f, tx, ty, 3.5, 11.0, Element.NONE, push_force=-3.5, is_3d=True)
        elif p.id == "giant_strength":
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 13, 13, "SLAM"
            tx, ty = f.x + f.facing_x * 2.5, f.y + f.facing_y * 2.5
            self._emit_vfx({"kind": "SLAM", "x": f.x, "y": f.y, "tx": tx, "ty": ty, "z": int(f.z_layer), "r": 4.5, "element": "FIRE", "label": "💪 巨力轟飛!", "ttl": 12, "max_ttl": 12})
            self._aoe_hit(f, tx, ty, 4.5, 15.0, Element.NONE, push_force=9.0, is_3d=False, destruct_mult=2.5)
        elif p.id == "mind_read":
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 12, 12, "CAST_CHANNEL"
            self._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 9.5, "element": "NONE", "color": "#c084fc", "label": "👁 讀心催眠!", "ttl": 14, "max_ttl": 14})
            for other in self.fighters:
                if other.id != f.id and other.form != FormState.ELIMINATED:
                    if math.hypot(other.x - f.x, other.y - f.y) <= 14.0:
                        self._add_sleep_progress(other, 45.0, attacker=f)
            for m in self.arena.monsters:
                if m.hp > 0 and math.hypot(m.x - f.x, m.y - f.y) <= 14.0:
                    self._add_monster_sleep_progress(m, 45.0, attacker=f)
        elif p.id == "blink":
            sx, sy = f.x, f.y
            tx, ty = self._resolve_aim_point(f, act, 9.0, 9.0)
            self._displace_fighter(f, tx - f.x, ty - f.y, ignore_low=True, slide=True)
            f.dash_anim_ticks, f.dash_kind, f.dash_from_x, f.dash_from_y = 4, "BLINK", sx, sy
            self._emit_vfx({"kind": "DASH_TRAIL", "x": sx, "y": sy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "color": "#67e8f9", "ttl": 10, "max_ttl": 10})
            self._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 2.6, "element": "NONE", "color": "#67e8f9", "label": "⚡ 空間瞬移!", "ttl": 10, "max_ttl": 10})
            if f.driver.special_form_active:
                f.crit_next_hit = True
        elif p.id == "telekinesis":
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 11, 11, "CAST_CHANNEL"
            tx, ty = self._resolve_aim_point(f, act, 6.0, 12.0)
            self._aoe_hit(f, tx, ty, 5.5, 10.0, Element.WIND, push_force=5.5, is_3d=True)
            self._emit_vfx({"kind": "RING", "x": tx, "y": ty, "z": int(f.z_layer), "r": 5.5, "element": "WIND", "color": "#4ade80", "label": "🌀 念力暴風!", "ttl": 12, "max_ttl": 12})
            if f.driver.special_form_active:
                for other in self.fighters:
                    if other.id != f.id and other.form != FormState.ELIMINATED and math.hypot(other.x - tx, other.y - ty) <= 5.5:
                        self._land_fighter_to_ground(other, allow_roof=False)
        elif p.id == "motor":
            f.overdrive_ticks = 60
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 8, 8, "CAST_ROAR"
            self._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 3.0, "element": "ELECTRIC", "color": "#facc15", "label": "⚙ 渦輪超頻!", "ttl": 12, "max_ttl": 12})
        elif p.id == "engine_core":
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 8, 8, "CAST_CHANNEL"
            if f.coins >= 10:
                f.coins -= 10
                f.energy = min(f.max_energy, f.energy + 30.0)
            else:
                f.energy = min(f.max_energy, f.energy + 15.0)
            self._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 3.2, "element": "FIRE", "color": "#f97316", "label": "🔋 核心充能!", "ttl": 12, "max_ttl": 12})
        elif p.id == "iron_shell":
            f.super_armor_ticks = 50
            f.defend_ticks = 30
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 9, 9, "SLAM"
            self._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 3.0, "element": "NONE", "color": "#94a3b8", "label": "🛡 鐵殼霸體!", "ttl": 12, "max_ttl": 12})
        elif p.id == "circuit":
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "CAST_ROAR"
            self._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 5.5, "element": "ELECTRIC", "color": "#facc15", "label": "⚡ 過載放電!", "ttl": 12, "max_ttl": 12})
            self._aoe_hit(f, f.x, f.y, 5.5, 11.0, Element.ELECTRIC, push_force=1.5, is_3d=False)
        elif p.id == "forest_cat":
            sx, sy = f.x, f.y
            self._displace_fighter(f, f.facing_x * 5.0, f.facing_y * 5.0, slide=True)
            f.dash_anim_ticks, f.dash_from_x, f.dash_from_y = 5, sx, sy
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 9, 9, "SLASH"
            f.invuln_ticks = max(f.invuln_ticks, 10)
            f.crit_next_hit = True
            self._emit_vfx({"kind": "DASH_TRAIL", "x": sx, "y": sy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "color": "#4ade80", "ttl": 10, "max_ttl": 10})
            self._emit_vfx({"kind": "SLASH", "x": f.x, "y": f.y, "tx": f.x + f.facing_x * 3.0, "ty": f.y + f.facing_y * 3.0, "z": int(f.z_layer), "element": "WIND", "label": "🐱 幻影突襲!", "ttl": 10, "max_ttl": 10})
        elif p.id == "killer_rabbit":
            sx, sy = f.x, f.y
            f.z_layer = ZLayer.AIR
            f.z_air_timer = 30
            f.z_air_max = 30
            f.z_mobility_kind = "JUMP"
            self._displace_fighter(f, f.facing_x * 4.5, f.facing_y * 4.5, ignore_low=True, slide=True)
            f.dash_anim_ticks, f.dash_from_x, f.dash_from_y = 5, sx, sy
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "THRUST"
            self._emit_vfx({"kind": "DASH_TRAIL", "x": sx, "y": sy, "tx": f.x, "ty": f.y, "z": 1, "color": "#f43f5e", "ttl": 10, "max_ttl": 10})
            self._emit_vfx({"kind": "RING", "x": sx, "y": sy, "z": 0, "r": 2.6, "element": "WIND", "color": "#f43f5e", "label": "🐰 迅猛跳躍!", "ttl": 10, "max_ttl": 10})
        elif p.id == "silent_eagle":
            if f.finisher_slots_energy >= 0.5:
                f.finisher_slots_energy -= 0.5
                f.z_layer = ZLayer.AIR
                f.z_air_timer = 130 if f.driver.special_form_active else 95
                f.z_air_max = f.z_air_timer
                f.z_mobility_kind = "FLY"
                f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "CAST_ROAR"
                self._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": 0, "r": 3.5, "element": "WIND", "color": "#38bdf8", "label": "🦅 鷹翼翔空!", "ttl": 12, "max_ttl": 12})
        elif p.id == "deadly_snake":
            sx, sy = f.x, f.y
            self._displace_fighter(f, f.facing_x * 4.5, f.facing_y * 4.5, slide=True)
            f.dash_anim_ticks, f.dash_from_x, f.dash_from_y = 5, sx, sy
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "STAB"
            self._emit_vfx({"kind": "DASH_TRAIL", "x": sx, "y": sy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "color": "#84cc16", "ttl": 10, "max_ttl": 10})
            self._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 3.2, "element": "NONE", "color": "#a855f7", "label": "🐍 毒牙突刺!", "ttl": 12, "max_ttl": 12})
            self._aoe_hit(f, f.x, f.y, 3.0, 10.0, Element.NONE, push_force=1.0, is_3d=False, status=StatusType.POISON, status_dur=100)
        elif p.id == "bloody_wolf":
            sx, sy = f.x, f.y
            self._displace_fighter(f, f.facing_x * 6.0, f.facing_y * 6.0, slide=True)
            f.dash_anim_ticks, f.dash_from_x, f.dash_from_y = 5, sx, sy
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "SLASH"
            self._emit_vfx({"kind": "DASH_TRAIL", "x": sx, "y": sy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "color": "#ef4444", "ttl": 10, "max_ttl": 10})
            self._emit_vfx({"kind": "SLASH", "x": f.x, "y": f.y, "tx": f.x + f.facing_x * 3.5, "ty": f.y + f.facing_y * 3.5, "z": int(f.z_layer), "element": "FIRE", "label": "🐺 血爪猛撲!", "ttl": 10, "max_ttl": 10})
            self._aoe_hit(f, f.x, f.y, 3.5, 16.0, Element.NONE, push_force=2.5, is_3d=False)
        elif p.id == "time_power":
            if f.history_ring:
                sx, sy = f.x, f.y
                hx, hy, he = f.history_ring[0]
                if not self._is_blocked(hx, hy, f.z_layer):
                    f.x, f.y = hx, hy
                f.energy = max(f.energy, he)
                f.dash_anim_ticks, f.dash_kind, f.dash_from_x, f.dash_from_y = 6, "BLINK", sx, sy
                f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "CAST_CHANNEL"
                self._emit_vfx({"kind": "DASH_TRAIL", "x": sx, "y": sy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "color": "#818cf8", "ttl": 12, "max_ttl": 12})
                self._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 3.5, "element": "NONE", "color": "#818cf8", "label": "⏳ 時光倒流!", "ttl": 14, "max_ttl": 14})
        elif p.id == "perfect_lion":
            f.statuses.clear()
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 12, 12, "CAST_ROAR"
            self._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 6.0, "element": "WIND", "color": "#facc15", "label": "👑 王者淨化!", "ttl": 14, "max_ttl": 14})
            self._aoe_hit(f, f.x, f.y, 6.0, 14.0, Element.WIND, push_force=7.0, is_3d=True)
        elif p.id == "chaos_qilin":
            elem = self.rng.choice(NON_NONE_ELEMENTS)
            tx, ty = self._resolve_aim_point(f, act, 6.0, 12.0)
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 12, 12, "CAST_CHANNEL"
            self._emit_vfx({"kind": "RING", "x": tx, "y": ty, "z": int(f.z_layer), "r": 5.5, "element": elem.value, "color": "#c084fc", "label": "✨ 混沌天象!", "ttl": 14, "max_ttl": 14})
            self._aoe_hit(f, tx, ty, 5.5, 16.0, elem, push_force=3.5, is_3d=True)
        elif p.id == "absolute_iron":
            sx, sy = f.x, f.y
            self._displace_fighter(f, f.facing_x * 6.5, f.facing_y * 6.5, slide=True)
            f.dash_anim_ticks, f.dash_from_x, f.dash_from_y = 5, sx, sy
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 12, 12, "SLAM"
            self._emit_vfx({"kind": "DASH_TRAIL", "x": sx, "y": sy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "color": "#f97316", "ttl": 10, "max_ttl": 10})
            self._emit_vfx({"kind": "SLAM", "x": sx, "y": sy, "tx": f.x, "ty": f.y, "z": 0, "r": 4.2, "element": "FIRE", "label": "🚜 鐵御衝撞!", "ttl": 12, "max_ttl": 12})
            self._aoe_hit(f, f.x, f.y, 3.8, 16.0, Element.NONE, push_force=7.0, is_3d=False, destruct_mult=3.0)

    def _trigger_armor_special(self, f: Fighter, slot_index: int = -1, act: BotAction | None = None) -> None:
        if f.pending_finisher_id:
            self._execute_finisher_stage2(f, act)
            return
        cd_scale = self._cooldown_scale(f)
        armors = f.driver.equipped_armors
        special_ids = ("immortal_rock_shield", "blink_boots", "reflect_cloak", "finisher_sword", "reaper_scythe", "triple_cannon", "creation_gauntlet")
        ordered: list[str] = []
        if 0 <= slot_index < len(armors) and armors[slot_index] in special_ids:
            ordered.append(armors[slot_index])
        for aid in armors:
            if aid in special_ids and aid not in ordered:
                ordered.append(aid)

        for aid in ordered:
            a_def = ARMOR_POOL.get(aid)
            if not a_def:
                continue
            cost = a_def.armor_finisher_cost if a_def.armor_finisher_cost > 0 else (a_def.special_slot_cost if a_def.special_slot_cost > 0 else 0.5)
            cd = max(20, int((a_def.special_cooldown or 80) * cd_scale))
            if f.finisher_slots_energy < cost:
                continue

            if aid == "immortal_rock_shield":
                f.finisher_slots_energy -= cost
                f.invuln_ticks = 24
                f.armor_special_cd = cd
                f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "CAST_CHANNEL"
                self._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 3.8, "element": "NONE", "color": "#facc15", "label": "🛡 不朽無敵!", "ttl": 14, "max_ttl": 14})
                return

            # 主動攻擊／位移類武裝必殺全部統一兩段釋放：E 進入架勢（一段），左鍵瞄準釋放（二段）
            f.finisher_slots_energy -= cost
            f.pending_finisher_id = f"armor:{aid}"
            f.pending_finisher_slot = slot_index
            f.pending_finisher_ticks = 60
            f.pending_finisher_max = 60
            f.armor_special_cd = 4
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 8, 8, "CAST_CHANNEL"
            self._emit_vfx({
                "kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 3.0,
                "element": a_def.attack_element.value, "color": "#f43f5e",
                "label": f"⚡ 已裝備武裝技「{a_def.name}」— 左鍵釋放!", "ttl": 14, "max_ttl": 14,
            })
            self.add_event("FINISHER", f"{f.name} 蓄力「{a_def.name}」（左鍵指定目標釋放）！", f.x, f.y, "#f43f5e")
            return

    def _execute_armor_finisher_stage2(self, f: Fighter, aid: str, act: BotAction | None) -> None:
        a_def = ARMOR_POOL.get(aid)
        if not a_def:
            return
        cd = max(20, int((a_def.special_cooldown or 80) * self._cooldown_scale(f)))
        f.armor_special_cd = cd
        if aid == "blink_boots":
            sx, sy = f.x, f.y
            tx, ty = self._resolve_aim_point(f, act, 9.0, 9.0)
            self._displace_fighter(f, tx - f.x, ty - f.y, ignore_low=True, slide=True)
            f.dash_anim_ticks, f.dash_kind, f.dash_from_x, f.dash_from_y = 5, "BLINK", sx, sy
            self._emit_vfx({"kind": "DASH_TRAIL", "x": sx, "y": sy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "color": "#38bdf8", "ttl": 10, "max_ttl": 10})
            self._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 3.0, "element": "WIND", "color": "#38bdf8", "label": "👟 瞬移閃步!", "ttl": 10, "max_ttl": 10})
            return
        if aid == "reflect_cloak":
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "CAST_ROAR"
            self._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 5.5, "element": "WIND", "color": "#a855f7", "finisher_id": "reflect_cloak", "label": "🧥 反射衝擊!", "ttl": 14, "max_ttl": 14})
            self._aoe_hit(f, f.x, f.y, 5.5, 24.0, Element.WIND, push_force=7.0, is_3d=True)
            return
        if aid == "finisher_sword":
            ox, oy = f.x, f.y
            self._displace_fighter(f, f.facing_x * 2.8, f.facing_y * 2.8, slide=True)
            f.dash_anim_ticks, f.dash_kind, f.dash_from_x, f.dash_from_y = 4, "DASH", ox, oy
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 12, 12, "SLASH"
            f.attack_combo_step = 1 - f.attack_combo_step
            self._emit_vfx({"kind": "DASH_TRAIL", "x": ox, "y": oy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "ttl": 8, "max_ttl": 8})
            tx, ty = f.x + f.facing_x * 3.8, f.y + f.facing_y * 3.8
            self._emit_vfx({"kind": "SLASH", "finisher_id": "finisher_sword", "x": f.x, "y": f.y, "tx": tx, "ty": ty, "z": int(f.z_layer), "r": 5.8, "element": "WIND", "label": "⚔ 必殺劍斬!", "ttl": 14, "max_ttl": 14})
            self._aoe_hit(f, tx, ty, 5.2, 28.0, Element.WIND, push_force=4.0, is_3d=False, ignores_defense=True)
            return
        if aid == "reaper_scythe":
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 13, 13, "SLASH"
            f.attack_combo_step = 1 - f.attack_combo_step
            self._emit_vfx({"kind": "SLASH", "finisher_id": "reaper_scythe", "x": f.x, "y": f.y, "tx": f.x + f.facing_x * 5.0, "ty": f.y + f.facing_y * 5.0, "z": int(f.z_layer), "r": 6.6, "element": "FIRE", "label": "☠ 死神處決!", "ttl": 14, "max_ttl": 14})
            for other in self.fighters:
                if other.id != f.id and other.form == FormState.TRANSFORMED and other.invuln_ticks == 0 and abs(other.standing_elev - f.standing_elev) <= 2.5 and other.z_layer == f.z_layer and math.hypot(other.x - f.x, other.y - f.y) <= 6.2:
                    if other.is_low_energy_fx:
                        self._force_revert_to_human(other, "必殺鐮刀死神處決")
                    else:
                        self._apply_damage(other, 30.0, f, Element.NONE, push_force=2.0, src_x=f.x, src_y=f.y)
                        f.energy = min(f.max_energy, f.energy + 12.0)
            for m in self.arena.monsters:
                if m.hp > 0 and math.hypot(m.x - f.x, m.y - f.y) <= 6.6:
                    self._damage_monster(m, 30.0, f, Element.NONE, push_force=2.0, src_x=f.x, src_y=f.y)
            return
        if aid == "triple_cannon":
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 12, 12, "CANNON"
            self._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 4.0, "element": "FIRE", "color": "#f97316", "finisher_id": "triple_cannon", "label": "🔥 三連齊射!", "ttl": 12, "max_ttl": 12})
            for offset in (-0.22, 0.0, 0.22):
                ca, sa = math.cos(offset), math.sin(offset)
                vx = f.facing_x * ca - f.facing_y * sa
                vy = f.facing_x * sa + f.facing_y * ca
                self._spawn_projectile(f, 16.5 * self._effective_power_mult(f), Element.FIRE, True, push=3.5, radius=1.05, speed=2.3, max_range=24.0, style="CANNON", dir_override=(vx, vy))
            return
        if aid == "creation_gauntlet":
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 13, 13, "SLAM"
            tx = f.x + f.facing_x * 4.5
            ty = f.y + f.facing_y * 4.5
            self._emit_vfx({"kind": "SLAM", "finisher_id": "creation_gauntlet", "x": f.x, "y": f.y, "tx": tx, "ty": ty, "z": int(f.z_layer), "r": 5.4, "element": "NONE", "label": "🥊 造物震擊!", "ttl": 14, "max_ttl": 14})
            self._aoe_hit(f, tx, ty, 5.0, 26.0, Element.NONE, push_force=5.5, is_3d=False, status=StatusType.SLEEP, status_dur=55, destruct_mult=2.5)
            return

    def _resolve_fighter_enchant_element(self, f: Fighter) -> Element:
        """統一判定角色當前可附魔的元素：依序看 Power 本身屬性 → 已裝備元素盔甲。"""
        p_def = POWER_POOL.get(f.driver.equipped_power)
        if p_def is not None:
            if p_def.id == "chaos_qilin":
                return self.rng.choice(NON_NONE_ELEMENTS)
            if p_def.special_attack_element != Element.NONE:
                return p_def.special_attack_element
            if p_def.id == "circuit":
                return Element.ELECTRIC
        armor_elems = [
            ARMOR_POOL[aid].attack_element
            for aid in f.driver.equipped_armors
            if aid in ARMOR_POOL and not ARMOR_POOL[aid].changes_basic_attack and ARMOR_POOL[aid].attack_element != Element.NONE
        ]
        if armor_elems:
            return armor_elems[self.tick % len(armor_elems)]
        return Element.NONE

    def _apply_weapon_enchant(
        self,
        f: Fighter,
        source_id: str,
        element: Element,
        status: StatusType | None = None,
        status_dur: int = 0,
    ) -> None:
        f.enchant_charges = max(f.enchant_charges + 1, 1)
        f.enchant_element = element
        f.enchant_source_id = source_id
        f.enchant_status = status
        f.enchant_status_dur = status_dur

    def _consume_weapon_enchant(self, f: Fighter) -> tuple[float, Element, StatusType | None, int, str, float, float, int, float]:
        """消耗 1 層武器附魔（最終衝擊 / 真最終幻想墜擊 / 混沌麒麟），回傳強化參數。"""
        src = f.enchant_source_id or ""
        elem = f.enchant_element
        st = f.enchant_status
        st_dur = f.enchant_status_dur
        f.enchant_charges = max(0, f.enchant_charges - 1)
        if f.enchant_charges <= 0:
            f.enchant_element = Element.NONE
            f.enchant_source_id = ""
            f.enchant_status = None
            f.enchant_status_dur = 0

        if src == "true_final_fantasy_drop":
            return (2.15, elem, st, st_dur, src, 2.5, 3.8, 6, 3.0)
        if src == "final_impact":
            return (2.05, elem, st, st_dur, src, 2.2, 3.5, 6, 2.5)
        return (1.55, elem, st, st_dur, src, 1.5, 2.2, 2, 1.0)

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

        enchant_mult = 1.0
        enchant_elem = Element.NONE
        enchant_status: StatusType | None = None
        enchant_status_dur = 0
        enchant_src = ""
        enchant_extra_rng = 0.0
        enchant_dash = 0.0
        enchant_extra_cd = 0
        enchant_push_bonus = 0.0
        if f.enchant_charges > 0 and mode == AttackMode.ARMOR:
            (
                enchant_mult,
                enchant_elem,
                enchant_status,
                enchant_status_dur,
                enchant_src,
                enchant_extra_rng,
                enchant_dash,
                enchant_extra_cd,
                enchant_push_bonus,
            ) = self._consume_weapon_enchant(f)

        crit_mult = 1.45 if f.crit_next_hit else 1.0
        f.crit_next_hit = False

        # Power 本身屬性 / 元素盔甲附魔：普攻與武裝攻擊額外附帶元素
        extra_elem = self._resolve_fighter_enchant_element(f)

        high_range_mult = 1.15 if f.standing_elev >= 3.5 else 1.0
        f.attack_combo_step = 1 - f.attack_combo_step

        if mode == AttackMode.POWER:
            f.attack_cd = max(4, int(10 * cd_scale))
            dmg = p_def.special_attack_damage * p_def.atk_mult * power_mult * crit_mult
            elem = p_def.special_attack_element if p_def.special_attack_element != Element.NONE else extra_elem
            if p_def.special_attack_range >= 5.0:
                f.attack_anim_ticks = 11
                f.attack_anim_max = 11
                f.attack_anim_style = "SHOOT"
                f.attack_anim_range = p_def.special_attack_range * high_range_mult
                self._spawn_projectile(
                    f, dmg, elem, p_def.special_attack_3d,
                    push=2.0 * p_def.push_mult,
                    max_range=p_def.special_attack_range * high_range_mult,
                    speed=1.7,
                    style="SHOOT",
                )
            else:
                f.attack_anim_ticks = 11
                f.attack_anim_max = 11
                f.attack_anim_style = "SLASH"
                f.attack_anim_range = p_def.special_attack_range * p_def.melee_range_mult + p_def.melee_range_bonus
                self._melee_hit(f, f.attack_anim_range, dmg, elem, push=2.5 * p_def.push_mult, style="SLASH")
        elif mode == AttackMode.ARMOR and weapon_id:
            w = ARMOR_POOL[weapon_id]
            f.attack_cd = max(4, int(w.attack_cooldown * cd_scale))
            dmg = w.attack_damage * (p_def.atk_mult + a_stats["atk_bonus"]) * power_mult * enchant_mult * crit_mult
            elem = enchant_elem if enchant_elem != Element.NONE else (w.attack_element if w.attack_element != Element.NONE else extra_elem)
            anim_len = 15 if w.attack_style in ("SLAM", "WHIP", "CANNON") else max(10, min(14, w.attack_cooldown + 1))
            f.attack_anim_ticks = anim_len
            f.attack_anim_max = anim_len
            f.attack_anim_style = w.attack_style
            if w.attack_style in ("SHOOT", "ARROW", "SPREAD", "FLAME", "WAVE", "CANNON"):
                eff_rng = w.attack_range * high_range_mult + (enchant_extra_rng if enchant_mult > 1.0 else 0.0)
                if enchant_mult > 1.0:
                    f.attack_cd += enchant_extra_cd
                proj_rad = w.proj_radius * (1.35 if enchant_mult >= 2.0 else (1.18 if enchant_mult > 1.0 else 1.0))
                proj_spd = w.proj_speed * (1.18 if enchant_mult >= 2.0 else 1.0)
                f.attack_anim_range = eff_rng
                if w.spread_count > 1:
                    half = (w.spread_count - 1) * 0.5
                    for i in range(w.spread_count):
                        angle_off = (i - half) * 0.16
                        ca, sa = math.cos(angle_off), math.sin(angle_off)
                        vx = f.facing_x * ca - f.facing_y * sa
                        vy = f.facing_x * sa + f.facing_y * ca
                        self._spawn_projectile(
                            f, dmg, elem, w.is_3d_ranged,
                            push=w.push_force * p_def.push_mult + enchant_push_bonus,
                            sleep_build=w.sleep_build,
                            poison_build=w.poison_build,
                            radius=proj_rad,
                            speed=proj_spd,
                            max_range=eff_rng,
                            style=w.attack_style,
                            dir_override=(vx, vy),
                            destruct_mult=w.destruct_mult,
                            status=enchant_status,
                            status_dur=enchant_status_dur,
                        )
                else:
                    self._spawn_projectile(
                        f, dmg, elem, w.is_3d_ranged,
                        push=w.push_force * p_def.push_mult + enchant_push_bonus,
                        sleep_build=w.sleep_build,
                        poison_build=w.poison_build,
                        radius=proj_rad,
                        speed=proj_spd,
                        max_range=eff_rng,
                        style=w.attack_style,
                        destruct_mult=w.destruct_mult,
                        status=enchant_status,
                        status_dur=enchant_status_dur,
                    )
            else:
                extra_rng = 0.0
                if enchant_mult > 1.0:
                    ox, oy = f.x, f.y
                    self._displace_fighter(f, f.facing_x * enchant_dash, f.facing_y * enchant_dash, slide=True)
                    self._emit_vfx({"kind": "DASH_TRAIL", "x": ox, "y": oy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "ttl": 8, "max_ttl": 8})
                    extra_rng = enchant_extra_rng
                    f.attack_cd += enchant_extra_cd
                melee_rng = w.attack_range * p_def.melee_range_mult + p_def.melee_range_bonus + extra_rng
                f.attack_anim_range = melee_rng
                self._melee_hit(
                    f,
                    melee_rng,
                    dmg,
                    elem,
                    push=w.push_force * p_def.push_mult + enchant_push_bonus,
                    is_3d=w.is_3d_ranged,
                    destruct_mult=w.destruct_mult,
                    pull_z_down=w.pull_z_down,
                    sleep_build=w.sleep_build,
                    poison_build=w.poison_build,
                    style=w.attack_style,
                    status=enchant_status,
                    status_dur=enchant_status_dur,
                )
                if enchant_mult > 1.0 and enchant_src == "tidal_surf":
                    self._add_dynamic_terrain("WATER", f.x + f.facing_x * 2.0, f.y + f.facing_y * 2.0, 3.8, ttl_ticks=120, owner_id=f.id)
        else:
            f.attack_cd = max(4, int(9 * cd_scale))
            f.attack_anim_ticks = 10
            f.attack_anim_max = 10
            f.attack_anim_style = "STAB"
            f.attack_anim_range = 3.2 * p_def.melee_range_mult + p_def.melee_range_bonus
            dmg = 7.5 * (p_def.atk_mult + a_stats["atk_bonus"]) * power_mult * crit_mult
            self._melee_hit(f, f.attack_anim_range, dmg, extra_elem, push=1.5 * p_def.push_mult, style="STAB")

    def _resolve_aim_point(
        self,
        f: Fighter,
        act: BotAction | None,
        default_dist: float,
        max_dist: float,
        auto_lock_cone: bool = False,
    ) -> tuple[float, float]:
        if act is not None and act.target_x is not None and act.target_y is not None:
            dx = act.target_x - f.x
            dy = act.target_y - f.y
            d = math.hypot(dx, dy)
            if d > 1e-4:
                clamped = min(max_dist, d)
                tx = f.x + (dx / d) * clamped
                ty = f.y + (dy / d) * clamped
                return max(2.0, min(MAP_SIZE - 2.0, tx)), max(2.0, min(MAP_SIZE - 2.0, ty))
        if auto_lock_cone:
            best = None
            best_score = 1e9
            for other in self.fighters:
                if other.id == f.id or other.form == FormState.ELIMINATED:
                    continue
                dx = other.x - f.x
                dy = other.y - f.y
                d = math.hypot(dx, dy)
                if d <= max_dist and d > 1e-4:
                    dot = (dx / d) * f.facing_x + (dy / d) * f.facing_y
                    if dot >= 0.45 or (f.xray_boost_ticks > 0 and dot >= -0.2):
                        score = d * (1.2 - dot * 0.5)
                        if score < best_score:
                            best_score = score
                            best = other
            if best is not None:
                return max(2.0, min(MAP_SIZE - 2.0, best.x)), max(2.0, min(MAP_SIZE - 2.0, best.y))
        tx = f.x + f.facing_x * default_dist
        ty = f.y + f.facing_y * default_dist
        return max(2.0, min(MAP_SIZE - 2.0, tx)), max(2.0, min(MAP_SIZE - 2.0, ty))

    def _perform_finisher(self, f: Fighter, slot_idx: int, act: BotAction | None = None) -> None:
        if f.pending_finisher_id:
            self._execute_finisher_stage2(f, act)
            return
        if not f.driver.equipped_finishers or slot_idx < 0 or slot_idx >= len(f.driver.equipped_finishers):
            return
        fid = f.driver.equipped_finishers[slot_idx]
        fin = FINISHER_POOL.get(fid)
        if not fin or f.finisher_slots_energy < fin.slot_cost:
            return

        f.finisher_slots_energy -= fin.slot_cost
        f.pending_finisher_id = fin.id
        f.pending_finisher_slot = slot_idx
        f.finisher_cd = 4

        if fin.id == "divine_judgment":
            f.pending_finisher_ticks = 70
            f.pending_finisher_max = 70
            f.xray_boost_ticks = 70
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "CAST_CHANNEL"
            self._emit_vfx({
                "kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 5.5,
                "element": "ELECTRIC", "color": "#facc15", "label": "👁 聖裁一段・5×透視瞄準中（左鍵釋放）!", "ttl": 16, "max_ttl": 16,
            })
            self.add_event("FINISHER", f"{f.name} 開啟「{fin.name}」5× 透視瞄準（左鍵釋放落雷）！", f.x, f.y, "#facc15")
            return

        if fin.id in ("fantasy_drop", "true_final_fantasy_drop"):
            if fin.is_enchant and self._primary_weapon_armor(f):
                self._apply_weapon_enchant(f, fin.id, fin.element, fin.applies_status, fin.status_duration)
            f.pending_finisher_ticks = 45
            f.pending_finisher_max = 45
            f.z_layer = ZLayer.AIR
            f.z_air_timer = 45
            f.z_air_max = 45
            f.z_mobility_kind = "JUMP"
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "CAST_ROAR"
            col = "#f97316" if fin.id == "true_final_fantasy_drop" else "#facc15"
            self._emit_vfx({
                "kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 4.2,
                "element": "NONE", "color": col, "label": f"⬆ {fin.name}一段・躍空選點（左鍵墜擊）!", "ttl": 14, "max_ttl": 14,
            })
            self.add_event("FINISHER", f"{f.name} 躍入高空準備「{fin.name}」（左鍵墜地重砸）！", f.x, f.y, col)
            return

        # 其餘所有必殺技皆改為兩段式：按下 E 進入架勢/瞄準（一段），左鍵指定落點釋放（二段）
        f.pending_finisher_ticks = 60
        f.pending_finisher_max = 60
        f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 8, 8, "CAST_CHANNEL"
        self._emit_vfx({
            "kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 2.8,
            "element": fin.element.value, "color": "#f43f5e", "label": f"⚡ 已裝備必殺「{fin.name}」— 左鍵釋放!", "ttl": 14, "max_ttl": 14,
        })
        self.add_event("FINISHER", f"{f.name} 架勢蓄力「{fin.name}」（左鍵指定目標釋放）！", f.x, f.y, "#f43f5e")

    def _execute_finisher_stage2(self, f: Fighter, act: BotAction | None) -> None:
        fid = f.pending_finisher_id
        f.pending_finisher_id = None
        f.pending_finisher_ticks = 0
        f.pending_finisher_max = 0
        if act is not None:
            if act.target_x is not None and act.target_y is not None:
                adx, ady = act.target_x - f.x, act.target_y - f.y
                if math.hypot(adx, ady) > 0.2:
                    n = math.hypot(adx, ady)
                    f.facing_x, f.facing_y = adx / n, ady / n
            elif abs(act.aim_x) + abs(act.aim_y) > 1e-4:
                n = math.hypot(act.aim_x, act.aim_y)
                if n > 1e-4:
                    f.facing_x, f.facing_y = act.aim_x / n, act.aim_y / n
        if fid and fid.startswith("armor:"):
            self._execute_armor_finisher_stage2(f, fid.split(":", 1)[1], act)
            return
        if fid and fid.startswith("power:"):
            self._execute_power_active_stage2(f, fid.split(":", 1)[1], act)
            return
        fin = FINISHER_POOL.get(fid or "")
        if not fin:
            return
        p_mult = self._effective_power_mult(f)
        f.finisher_cd = max(20, int(fin.cooldown * self._cooldown_scale(f)))

        if fin.id == "divine_judgment":
            tx, ty = self._resolve_aim_point(f, act, 28.0, 65.0, auto_lock_cone=True)
            self.pending_strikes.append({
                "owner_id": f.id, "x": tx, "y": ty, "r": fin.range_radius,
                "damage": fin.damage * p_mult, "element": fin.element, "push": fin.push_force,
                "ignores_defense": fin.ignores_defense, "destruct": fin.destruct_obstacles,
                "delay": 10, "label": fin.name,
            })
            self._emit_vfx({
                "kind": "WARNING_RING", "finisher_id": "divine_judgment", "x": tx, "y": ty, "z": 0,
                "r": fin.range_radius, "color": "#facc15", "ttl": 10, "max_ttl": 10,
            })
            self.add_event("FINISHER", f"{f.name} 二段鎖定降下「{fin.name}」天罰落雷！", tx, ty, "#facc15")
            return

        if fin.id in ("fantasy_drop", "true_final_fantasy_drop"):
            tx, ty = self._resolve_aim_point(f, act, fin.dash_distance, fin.dash_distance, auto_lock_cone=True)
            ox, oy = f.x, f.y
            self._displace_fighter(f, tx - f.x, ty - f.y, ignore_low=True, slide=True)
            f.dash_anim_ticks, f.dash_kind, f.dash_from_x, f.dash_from_y = 5, "DASH", ox, oy
            self._emit_vfx({"kind": "DASH_TRAIL", "x": ox, "y": oy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "ttl": 8, "max_ttl": 8})
            col = "#facc15"
            weapon_bonus = 0.0
            if fin.id == "true_final_fantasy_drop":
                wid = self._primary_weapon_armor(f)
                if wid and wid in ARMOR_POOL:
                    weapon_bonus = ARMOR_POOL[wid].attack_damage * 0.65
            # 無屬性純傷害墜擊（幻想墜擊 / 真・最終幻想墜擊）：依 Power／元素盔甲自動附魔
            drop_elem = self._resolve_fighter_enchant_element(f)
            self.pending_strikes.append({
                "kind": "DROP_SLAM", "finisher_id": fin.id, "owner_id": f.id, "x": tx, "y": ty, "r": fin.range_radius,
                "damage": (fin.damage + weapon_bonus) * p_mult,
                "element": drop_elem,
                "push": fin.push_force, "ignores_defense": fin.ignores_defense, "destruct": fin.destruct_obstacles,
                "delay": 6, "label": fin.name,
            })
            self._emit_vfx({
                "kind": "WARNING_RING", "finisher_id": fin.id, "x": tx, "y": ty, "z": 0,
                "r": fin.range_radius, "color": col, "label": f"⬇ {fin.name}", "ttl": 6, "max_ttl": 6,
            })
            self.add_event("FINISHER", f"{f.name} 二段墜擊「{fin.name}」！", tx, ty, col)
            return

        if fin.freeze_time_ticks > 0:
            self.time_freeze_owner = f.id
            self.time_freeze_ticks = fin.freeze_time_ticks
            self._emit_vfx({
                "kind": "TIME_FREEZE_RING", "finisher_id": "god_time_count", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 24.0,
                "color": "#a855f7", "label": f"⏳ {fin.name} (時停12.3s)", "ttl": 20, "max_ttl": 20,
            })
            self.add_event("TIME_FREEZE", f"{f.name} 施放「{fin.name}」時間暫停 12.3 秒！", f.x, f.y, "#a855f7")
            return

        if fin.id == "assassin_art":
            ax, ay = self._resolve_aim_point(f, act, fin.range_radius * 0.5, fin.range_radius)
            target = None
            best_d = 1e9
            for other in self.fighters:
                if other.id != f.id and other.form != FormState.ELIMINATED:
                    if math.hypot(other.x - f.x, other.y - f.y) <= fin.range_radius:
                        d_aim = math.hypot(other.x - ax, other.y - ay)
                        if d_aim < best_d:
                            best_d = d_aim
                            target = other
            if target:
                to_attacker_x = f.x - target.x
                to_attacker_y = f.y - target.y
                dist_ta = max(1e-4, math.hypot(to_attacker_x, to_attacker_y))
                dot = (to_attacker_x / dist_ta) * target.facing_x + (to_attacker_y / dist_ta) * target.facing_y
                out_of_los = (
                    dot < 0.2
                    or self._is_stealthed(f)
                    or self._line_blocked_by_obstacle(target.x, target.y, f.x, f.y, high_only=True)
                    or self._line_blocked_by_steam(target.x, target.y, f.x, f.y)
                )
                if out_of_los:
                    bx = target.x - target.facing_x * 1.8
                    by = target.y - target.facing_y * 1.8
                    if not self._is_blocked(bx, by, f.z_layer):
                        ox, oy = f.x, f.y
                        self._emit_vfx({"kind": "DASH_TRAIL", "x": ox, "y": oy, "tx": bx, "ty": by, "z": int(f.z_layer), "ttl": 10, "max_ttl": 10})
                        f.x, f.y = bx, by
                        f.dash_anim_ticks, f.dash_kind, f.dash_from_x, f.dash_from_y = 5, "BLINK", ox, oy
                    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 8, 8, "STAB"
                    self._apply_damage(target, fin.damage * p_mult * 1.35, f, Element.NONE, push_force=1.5, src_x=f.x, src_y=f.y)
                    self._emit_vfx({"kind": "STAB", "finisher_id": "assassin_art", "subtype": "backstab", "x": f.x, "y": f.y, "tx": target.x, "ty": target.y, "z": int(f.z_layer), "element": "NONE", "label": fin.name, "ttl": 10, "max_ttl": 10})
                    self.add_event("FINISHER", f"{f.name} 自視線外發動「{fin.name}」瞬移背刺！", target.x, target.y, "#f43f5e")
                else:
                    ox, oy = f.x, f.y
                    self._displace_fighter(f, f.facing_x * 4.5, f.facing_y * 4.5, slide=True)
                    f.dash_anim_ticks, f.dash_kind, f.dash_from_x, f.dash_from_y = 4, "DASH", ox, oy
                    self._melee_hit(f, 3.6, fin.damage * p_mult * 0.75, Element.NONE, push=1.5, style="STAB")
                    self._emit_vfx({"kind": "STAB", "finisher_id": "assassin_art", "x": f.x, "y": f.y, "tx": f.x + f.facing_x * 3.0, "ty": f.y + f.facing_y * 3.0, "z": int(f.z_layer), "element": "NONE", "label": fin.name, "ttl": 10, "max_ttl": 10})
                    self.add_event("FINISHER", f"{f.name} 正面施放「{fin.name}」（未達視線外條件）", f.x, f.y, "#fb7185")
                return

        if fin.id == "final_impact" and self._primary_weapon_armor(f):
            # #1 最終衝擊：專職強化下一次武器攻擊（若 Power/元素盔甲有屬性則一併附上）
            self._apply_weapon_enchant(f, fin.id, self._resolve_fighter_enchant_element(f))
            if fin.dash_distance > 0.0:
                ox, oy = f.x, f.y
                self._displace_fighter(f, f.facing_x * fin.dash_distance, f.facing_y * fin.dash_distance, slide=True)
                f.dash_anim_ticks, f.dash_kind, f.dash_from_x, f.dash_from_y = 5, "DASH", ox, oy
                self._emit_vfx({"kind": "DASH_TRAIL", "x": ox, "y": oy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "ttl": 10, "max_ttl": 10})
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "CAST_CHANNEL"
            self._emit_vfx({
                "kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 3.4,
                "element": f.enchant_element.value, "finisher_id": fin.id, "color": "#facc15",
                "label": f"⚔ {fin.name}・武器強化!", "ttl": 14, "max_ttl": 14,
            })
            self.add_event("FINISHER", f"{f.name} 施放「{fin.name}」大幅強化下一次武器攻擊！", f.x, f.y, "#facc15")
            return

        if fin.id == "iaido_finisher":
            tx, ty = self._resolve_aim_point(f, act, fin.dash_distance, fin.dash_distance, auto_lock_cone=True)
            dx, dy = tx - f.x, ty - f.y
            d = math.hypot(dx, dy)
            if d > 1e-4:
                f.facing_x, f.facing_y = dx / d, dy / d
            ox, oy = f.x, f.y
            self._displace_fighter(f, f.facing_x * min(fin.dash_distance, max(2.0, d)), f.facing_y * min(fin.dash_distance, max(2.0, d)), slide=True)
            f.dash_anim_ticks, f.dash_kind, f.dash_from_x, f.dash_from_y = 5, "DASH", ox, oy
            self._emit_vfx({"kind": "DASH_TRAIL", "x": ox, "y": oy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "ttl": 8, "max_ttl": 8})
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 11, 11, "SLASH"
            f.attack_combo_step = 1 - f.attack_combo_step
            sx = max(2.0, min(MAP_SIZE - 2.0, f.x + f.facing_x * (fin.range_radius * 0.45)))
            sy = max(2.0, min(MAP_SIZE - 2.0, f.y + f.facing_y * (fin.range_radius * 0.45)))
            self._emit_vfx({"kind": "SLASH", "finisher_id": "iaido_finisher", "x": f.x, "y": f.y, "tx": sx, "ty": sy, "z": int(f.z_layer), "r": fin.range_radius, "element": "NONE", "label": f"⚡ {fin.name}", "ttl": 10, "max_ttl": 10})
            revert_targets = [
                other for other in self.fighters
                if other.id != f.id and other.form == FormState.TRANSFORMED and other.invuln_ticks == 0 and other.z_layer == f.z_layer and abs(other.standing_elev - f.standing_elev) <= 2.5 and math.hypot(other.x - sx, other.y - sy) <= fin.range_radius
            ]
            self._aoe_hit(f, sx, sy, fin.range_radius, fin.damage * p_mult, Element.NONE, push_force=fin.push_force, is_3d=False, ignores_defense=True)
            for other in revert_targets:
                if other.form == FormState.TRANSFORMED:
                    self._force_revert_to_human(other, "必殺拔刀打倒")
            mr2 = (fin.range_radius + 1.0) ** 2
            for m in self.arena.monsters:
                if m.hp <= 0 or m.spawn_anim_ticks > 8:
                    continue
                if (m.x - sx) ** 2 + (m.y - sy) ** 2 <= mr2:
                    if not m.is_boss and not m.is_elite:
                        bonus_dmg = m.hp
                    elif m.is_elite:
                        bonus_dmg = m.hp if m.hp <= m.max_hp * 0.35 else m.max_hp * 0.25
                    else:
                        bonus_dmg = m.hp if m.hp <= m.max_hp * 0.15 else m.max_hp * 0.15
                    self._damage_monster(m, bonus_dmg, f, Element.NONE)
            self.add_event("FINISHER", f"{f.name} 突進揮出「{fin.name}」打倒範圍內敵人！", sx, sy, "#f43f5e")
            return

        ox, oy = f.x, f.y
        if fin.jumps_z:
            f.z_layer = ZLayer.AIR
            f.z_air_timer = 14
            f.z_air_max = 14
            f.z_mobility_kind = "JUMP"

        if fin.dash_distance > 0.0:
            self._displace_fighter(
                f, f.facing_x * fin.dash_distance, f.facing_y * fin.dash_distance,
                ignore_low=fin.jumps_z, slide=True,
            )
            f.dash_anim_ticks, f.dash_kind, f.dash_from_x, f.dash_from_y = 5, "DASH", ox, oy
            if not fin.jumps_z:
                self._emit_vfx({"kind": "DASH_TRAIL", "x": ox, "y": oy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "ttl": 10, "max_ttl": 10})

        if fin.id == "tidal_surf":
            self._add_dynamic_terrain("WATER", f.x, f.y, 4.2, ttl_ticks=140, owner_id=f.id)

        if fin.id == "ki_fist":
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 11, 11, "CANNON"
            # 被附魔特性：依 Power 本身屬性或元素盔甲取得元素效果
            ki_elem = f.enchant_element if f.enchant_element != Element.NONE else self._resolve_fighter_enchant_element(f)
            self._spawn_projectile(f, fin.damage * p_mult, ki_elem, True, push=fin.push_force, radius=1.5, speed=2.2, max_range=fin.range_radius, style="KI_BLAST")
            self._emit_vfx({"kind": "RING", "finisher_id": "ki_fist", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 2.4, "element": ki_elem.value, "color": "#38bdf8", "label": fin.name, "ttl": 10, "max_ttl": 10})
            self.add_event("FINISHER", f"{f.name} 施放「{fin.name}」！", f.x, f.y, "#38bdf8")
            return

        if fin.id == "strangle_slam":
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 13, 13, "SLAM"
            ax, ay = self._resolve_aim_point(f, act, 2.0, fin.range_radius + 1.0)
            grab_target = None
            best_d = 1e9
            for other in self.fighters:
                if other.id != f.id and other.form != FormState.ELIMINATED:
                    if math.hypot(other.x - f.x, other.y - f.y) <= fin.range_radius + 1.2:
                        d_aim = math.hypot(other.x - ax, other.y - ay)
                        if d_aim < best_d:
                            best_d = d_aim
                            grab_target = other
            sx = grab_target.x if grab_target else max(2.0, min(MAP_SIZE - 2.0, f.x + f.facing_x * 1.8))
            sy = grab_target.y if grab_target else max(2.0, min(MAP_SIZE - 2.0, f.y + f.facing_y * 1.8))
            self._emit_vfx({"kind": "SLAM", "finisher_id": "strangle_slam", "x": f.x, "y": f.y, "tx": sx, "ty": sy, "z": int(f.z_layer), "r": fin.range_radius, "element": "NONE", "label": f"💥 {fin.name}", "ttl": 14, "max_ttl": 14})
            if grab_target:
                self._apply_damage(grab_target, fin.damage * p_mult, f, Element.NONE, push_force=fin.push_force, src_x=f.x, src_y=f.y, ignores_defense=True)
                self._apply_status(grab_target, StatusType.STUN, 14)
            else:
                self._aoe_hit(f, sx, sy, fin.range_radius, fin.damage * p_mult, Element.NONE, push_force=fin.push_force, ignores_defense=True)
            self.add_event("FINISHER", f"{f.name} 發動「{fin.name}」破防重摔！", sx, sy, "#f97316")
            return

        if fin.id == "sacred_dance":
            tx, ty = self._resolve_aim_point(f, act, 8.0, 18.0, auto_lock_cone=True)
            f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 14, 14, "SLASH"
            self._emit_vfx({"kind": "WARNING_RING", "finisher_id": "sacred_dance", "x": tx, "y": ty, "z": 0, "r": fin.range_radius, "color": "#facc15", "label": f"✨ {fin.name}", "ttl": 14, "max_ttl": 14})
            self._aoe_hit(f, tx, ty, fin.range_radius, 4.0 * p_mult, fin.element, push_force=0.5, is_3d=False, status=fin.applies_status, status_dur=fin.status_duration)
            hit_dmg = fin.damage * p_mult * 0.28
            for idx, delay_t in enumerate((2, 5, 8, 11)):
                self.pending_strikes.append({
                    "kind": "DANCE_SLASH", "owner_id": f.id, "x": tx, "y": ty, "r": fin.range_radius,
                    "damage": hit_dmg * (1.25 if idx == 3 else 1.0), "element": fin.element,
                    "push": fin.push_force if idx == 3 else 0.8,
                    "ignores_defense": fin.ignores_defense,
                    "destruct": fin.destruct_obstacles if idx == 3 else False,
                    "delay": delay_t, "label": f"{fin.name}·段{idx + 1}",
                })
            self.add_event("FINISHER", f"{f.name} 指定範圍發動「{fin.name}」四連亂舞！", tx, ty, "#f43f5e")
            return

        if fin.id == "venom_throw":
            tx, ty = self._resolve_aim_point(f, act, 16.0, 16.0)
            self._emit_vfx({"kind": "LOB_BOMB", "x": f.x, "y": f.y, "tx": tx, "ty": ty, "z": int(f.z_layer), "r": fin.range_radius, "color": "#a855f7", "label": f"☠ {fin.name}", "ttl": 10, "max_ttl": 10})
            self.pending_strikes.append({
                "kind": "VENOM_BOMB", "owner_id": f.id, "x": tx, "y": ty, "r": fin.range_radius,
                "damage": fin.damage * p_mult, "element": fin.element, "push": fin.push_force,
                "ignores_defense": fin.ignores_defense, "destruct": fin.destruct_obstacles,
                "status": fin.applies_status, "status_dur": fin.status_duration, "delay": 10, "label": fin.name,
            })
            self.add_event("FINISHER", f"{f.name} 投擲「{fin.name}」毒炸彈！", tx, ty, "#a855f7")
            return

        cast_offset = fin.range_radius * 0.6
        tx, ty = self._resolve_aim_point(f, act, cast_offset, fin.range_radius)
        eff_elem = self._resolve_fighter_enchant_element(f) if (fin.id == "final_impact" and fin.element == Element.NONE) else fin.element
        ring_col = (
            "#a855f7" if fin.id == "requiem_lullaby"
            else ("#f97316" if eff_elem == Element.FIRE
                  else ("#facc15" if eff_elem == Element.ELECTRIC
                        else ("#38bdf8" if eff_elem == Element.WATER
                              else ("#67e8f9" if eff_elem == Element.ICE
                                    else ("#4ade80" if eff_elem == Element.WIND else "#f43f5e")))))
        )
        self._emit_vfx({
            "kind": "RING", "x": tx, "y": ty, "z": int(f.z_layer), "r": fin.range_radius,
            "element": eff_elem.value, "finisher_id": fin.id, "color": ring_col, "label": fin.name, "ttl": 14, "max_ttl": 14,
        })
        self._aoe_hit(
            f, tx, ty, fin.range_radius, fin.damage * p_mult, eff_elem,
            push_force=fin.push_force, is_3d=fin.is_3d or fin.jumps_z,
            status=fin.applies_status, status_dur=fin.status_duration,
            ignores_defense=fin.ignores_defense, force_destroy_obstacles=fin.destruct_obstacles,
        )
        self.add_event("FINISHER", f"{f.name} 施放「{fin.name}」！", tx, ty, ring_col)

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
        speed: float = 1.6,
        max_range: float = 16.0,
        style: str = "SHOOT",
        dir_override: tuple[float, float] | None = None,
        destruct_mult: float = 1.0,
        status: StatusType | None = None,
        status_dur: int = 0,
    ) -> None:
        fx, fy = dir_override if dir_override else (owner.facing_x, owner.facing_y)
        ttl = max(4, int(round(max_range / max(0.5, speed))))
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
                ttl_ticks=ttl,
                radius=radius,
                style=style,
                destruct_mult=destruct_mult,
                elev=owner.standing_elev,
                status=status,
                status_dur=status_dur,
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
        style: str = "SLASH",
        status: StatusType | None = None,
        status_dur: int = 0,
    ) -> None:
        # 依近戰武器類型給予動作踏步與特性加成
        if style == "THRUST":
            self._displace_fighter(attacker, attacker.facing_x * 1.1, attacker.facing_y * 1.1, slide=True)
        elif style == "SLASH":
            self._displace_fighter(attacker, attacker.facing_x * 0.8, attacker.facing_y * 0.8, slide=True)

        center_fac = 0.42 if style == "WHIP" else 0.55
        hit_r = rng_radius * (0.92 if style == "WHIP" else 0.75)
        hx = attacker.x + attacker.facing_x * (rng_radius * center_fac)
        hy = attacker.y + attacker.facing_y * (rng_radius * center_fac)
        self._emit_vfx({
            "kind": style if style in ("THRUST", "WHIP", "SLAM", "STAB") else "SLASH",
            "x": attacker.x,
            "y": attacker.y,
            "tx": attacker.x + attacker.facing_x * rng_radius,
            "ty": attacker.y + attacker.facing_y * rng_radius,
            "z": int(attacker.z_layer),
            "r": rng_radius,
            "element": element.value,
            "ttl": 7,
            "max_ttl": 7,
        })

        # 依類型套用單體判定加成（保留 _aoe_hit 對怪物/裝置/元素的完整處理）
        eff_dmg = dmg * (1.12 if style == "SLASH" else (1.15 if style == "SLAM" else 1.0))
        if style in ("STAB", "THRUST", "SLAM"):
            for other in self.fighters:
                if other.id == attacker.id or other.form == FormState.ELIMINATED:
                    continue
                if not is_3d and (other.z_layer != attacker.z_layer or abs(attacker.standing_elev - other.standing_elev) > 2.5):
                    continue
                if math.hypot(other.x - hx, other.y - hy) > hit_r:
                    continue
                d_self = math.hypot(other.x - attacker.x, other.y - attacker.y)
                if style == "STAB" and d_self > 1e-4:
                    # 刺擊：目標未面向攻擊者時額外 +28% 側背刺加成
                    dot = ((attacker.x - other.x) * other.facing_x + (attacker.y - other.y) * other.facing_y) / d_self
                    if dot < 0.2:
                        self._apply_damage(other, eff_dmg * 0.28, attacker, Element.NONE, push_force=0.0, src_x=attacker.x, src_y=attacker.y)
                elif style == "THRUST" and d_self >= rng_radius * 0.55:
                    # 突刺：槍尖距離額外 +20% 精準穿刺傷與擊退
                    self._apply_damage(other, eff_dmg * 0.20, attacker, element, push_force=push * 0.25, src_x=attacker.x, src_y=attacker.y)
                elif style == "SLAM" and d_self <= rng_radius * 0.7:
                    # 重擊：近身重砸附帶 8 Tick 震暈
                    self._apply_status(other, StatusType.STUN, 8)

        self._aoe_hit(
            attacker,
            hx,
            hy,
            hit_r,
            eff_dmg,
            element,
            push_force=push,
            is_3d=is_3d,
            ignores_defense=(style == "SLAM"),
            destruct_mult=destruct_mult,
            pull_z_down=pull_z_down,
            sleep_build=sleep_build,
            poison_build=poison_build,
            status=status,
            status_dur=status_dur,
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
        self._trigger_element_on_area(cx, cy, radius, element, owner_id=attacker.id if attacker else None)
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
            # Z 軸高空／高地高度差：非 3D 平面攻擊不能跨層或跨 2.5m 高度差命中
            if not is_3d:
                if target.z_layer == ZLayer.AIR and (not attacker or attacker.z_layer == ZLayer.GROUND):
                    continue
                if attacker and abs(attacker.standing_elev - target.standing_elev) > 2.5:
                    continue
                if attacker and attacker.z_layer == ZLayer.AIR and target.z_layer == ZLayer.GROUND:
                    continue
            if pull_z_down and target.z_layer == ZLayer.AIR:
                self._land_fighter_to_ground(target, allow_roof=False)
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
                    self._add_sleep_progress(target, 100.0, attacker=attacker, dur=status_dur)
                else:
                    self._apply_status(target, status, status_dur, attacker=attacker)

        # 3. 命中怪物（含元素反應、異常狀態與擊退）
        mr2 = (radius + 1.0) ** 2
        for m in self.arena.monsters:
            if m.hp <= 0:
                continue
            if (m.x - cx) ** 2 + (m.y - cy) ** 2 <= mr2:
                self._damage_monster(
                    m,
                    dmg,
                    attacker,
                    element,
                    push_force=eff_push,
                    src_x=cx,
                    src_y=cy,
                    status=status,
                    status_dur=status_dur,
                    sleep_build=sleep_build,
                    poison_build=poison_build,
                )

    def _trigger_element_on_area(self, cx: float, cy: float, radius: float, element: Element, owner_id: str | None = None) -> None:
        ter_cands = self._query_ter_box(cx - radius - 14.0, cx + radius + 14.0, cy - radius - 14.0, cy + radius + 14.0)
        if element == Element.FIRE:
            for ter in list(ter_cands):
                if math.hypot(ter.x - cx, ter.y - cy) <= radius + ter.radius:
                    if ter.kind == "GRASS":
                        ter.kind = "FIRE"
                        ter.ttl_ticks = 120
                        ter.owner_id = owner_id or ""
                        self._ter_version += 1
                        self._emit_vfx({"kind": "ELEM_REACTION", "reaction": "IGNITE", "x": ter.x, "y": ter.y, "z": 0, "r": ter.radius, "ttl": 14, "max_ttl": 14})
                    elif ter.kind == "ICE":
                        ter.kind = "WATER"
                        ter.ttl_ticks = 140
                        self._ter_version += 1
                        self._emit_vfx({"kind": "ELEM_REACTION", "reaction": "EVAPORATE", "x": ter.x, "y": ter.y, "z": 0, "r": ter.radius, "ttl": 12, "max_ttl": 12})
                    elif ter.kind == "WATER":
                        if ter in self.arena.terrains:
                            self.arena.terrains.remove(ter)
                        steam_r = max(4.5, ter.radius)
                        self.arena.terrains.append(TerrainPatch(self._next_id("ter"), "STEAM", ter.x, ter.y, steam_r, ttl_ticks=100))
                        self._ter_version += 1
                        self._emit_vfx({"kind": "ELEM_REACTION", "reaction": "EVAPORATE", "x": ter.x, "y": ter.y, "z": 0, "r": steam_r, "ttl": 18, "max_ttl": 18})
                        for victim in self.fighters:
                            if victim.form == FormState.TRANSFORMED and math.hypot(victim.x - ter.x, victim.y - ter.y) <= steam_r:
                                is_self = (owner_id is not None and victim.id == owner_id)
                                self._apply_damage(victim, 12.0 * (0.30 if is_self else 1.0), None, Element.NONE if is_self else Element.FIRE, push_force=0.0 if is_self else 2.5, src_x=ter.x, src_y=ter.y)
                        self.add_event("EVAPORATE", "水火蒸發爆發！高熱蒸汽遮蔽視野", ter.x, ter.y, "#fde047")
            for dev in self.arena.devices:
                if dev.kind == "CAR" and not dev.triggered and math.hypot(dev.x - cx, dev.y - cy) <= radius + dev.radius:
                    dev.triggered = True
                    dev.fuse_ticks = 12  # 短引信後爆炸

        elif element == Element.ELECTRIC:
            # 導通水窪與電線，觸發範圍麻痺（觸發者自身免控）
            for ter in ter_cands:
                if ter.kind == "WATER" and math.hypot(ter.x - cx, ter.y - cy) <= radius + ter.radius:
                    self._emit_vfx({"kind": "ELEM_REACTION", "reaction": "ELECTRO_WATER", "x": ter.x, "y": ter.y, "z": 0, "r": ter.radius, "ttl": 16, "max_ttl": 16})
                    for f in self.fighters:
                        if f.form == FormState.TRANSFORMED and f.z_layer == ZLayer.GROUND:
                            if owner_id is not None and f.id == owner_id:
                                continue
                            if math.hypot(f.x - ter.x, f.y - ter.y) <= ter.radius:
                                self._apply_status(f, StatusType.PARALYZE, 35)
                                self._emit_vfx({"kind": "LIGHTNING_ARC", "x": ter.x, "y": ter.y, "tx": f.x, "ty": f.y, "z": 0, "color": "#facc15", "ttl": 10, "max_ttl": 10})
            for dev in self.arena.devices:
                if dev.kind == "WIRE" and math.hypot(dev.x - cx, dev.y - cy) <= radius + dev.radius:
                    self._conduct_wire(dev, owner_id=owner_id)

        elif element == Element.WATER:
            # 水遇火滅火並蒸發：生成遮蔽視野的蒸汽煙霧並造成爆發傷害（觸發者低自傷且免擊退）
            for ter in list(ter_cands):
                if ter.kind == "FIRE" and math.hypot(ter.x - cx, ter.y - cy) <= radius + ter.radius:
                    if ter in self.arena.terrains:
                        self.arena.terrains.remove(ter)
                    steam_r = max(4.5, ter.radius)
                    self.arena.terrains.append(TerrainPatch(self._next_id("ter"), "STEAM", ter.x, ter.y, steam_r, ttl_ticks=100))
                    self._ter_version += 1
                    self._emit_vfx({"kind": "ELEM_REACTION", "reaction": "EVAPORATE", "x": ter.x, "y": ter.y, "z": 0, "r": steam_r, "ttl": 18, "max_ttl": 18})
                    for victim in self.fighters:
                        if victim.form == FormState.TRANSFORMED and math.hypot(victim.x - ter.x, victim.y - ter.y) <= steam_r:
                            is_self = (owner_id is not None and victim.id == owner_id)
                            self._apply_damage(victim, 12.0 * (0.30 if is_self else 1.0), None, Element.NONE if is_self else Element.FIRE, push_force=0.0 if is_self else 2.5, src_x=ter.x, src_y=ter.y)
                    self.add_event("EVAPORATE", "水熄火海觸發蒸發！蒸汽遮蔽視野", ter.x, ter.y, "#fde047")
            self._add_dynamic_terrain("WATER", cx, cy, 3.0, ttl_ticks=140, owner_id=owner_id or "")

        elif element == Element.WIND:
            # 風助火勢：吹散擴大燃燒帶並引燃鄰近草地
            fanned_fires = [
                ter for ter in ter_cands
                if ter.kind == "FIRE" and math.hypot(ter.x - cx, ter.y - cy) <= radius + ter.radius + 3.0
            ]
            for fter in fanned_fires:
                fter.radius = min(9.0, fter.radius + 1.2)
                fter.ttl_ticks = max(fter.ttl_ticks, 120)
                self._ter_version += 1
                self._emit_vfx({"kind": "ELEM_REACTION", "reaction": "WIND_FIRE", "x": fter.x, "y": fter.y, "z": 0, "r": fter.radius, "ttl": 18, "max_ttl": 18})
                for gter in ter_cands:
                    if gter.kind == "GRASS" and math.hypot(gter.x - fter.x, gter.y - fter.y) <= 14.0:
                        gter.kind = "FIRE"
                        gter.ttl_ticks = 120
                        gter.owner_id = owner_id or ""
                        self._ter_version += 1
                        self._emit_vfx({"kind": "ELEM_REACTION", "reaction": "IGNITE", "x": gter.x, "y": gter.y, "z": 0, "r": gter.radius, "ttl": 14, "max_ttl": 14})
                self.add_event("WIND_FIRE", "強風助長火勢並向周邊草地蔓延！", fter.x, fter.y, "#fb923c")

        elif element == Element.ICE:
            # 冰凍水窪成為冰面
            for ter in ter_cands:
                if ter.kind == "WATER" and math.hypot(ter.x - cx, ter.y - cy) <= radius + ter.radius:
                    ter.kind = "ICE"
                    ter.ttl_ticks = 140
                    self._ter_version += 1
                    self._emit_vfx({"kind": "ELEM_REACTION", "reaction": "FREEZE_WATER", "x": ter.x, "y": ter.y, "z": 0, "r": ter.radius, "ttl": 16, "max_ttl": 16})

        # 破壞消防栓噴出水地形
        if element != Element.NONE or radius >= 2.0:
            for dev in self.arena.devices:
                if dev.kind == "HYDRANT" and not dev.triggered and math.hypot(dev.x - cx, dev.y - cy) <= radius + 1.2:
                    dev.triggered = True
                    self.arena.terrains.append(TerrainPatch(self._next_id("ter"), "WATER", dev.x, dev.y, 4.8, ttl_ticks=220))
                    self._ter_version += 1
                    self._emit_vfx({"kind": "ELEM_REACTION", "reaction": "HYDRANT_BURST", "x": dev.x, "y": dev.y, "z": 0, "r": 4.8, "ttl": 18, "max_ttl": 18})
                    self.add_event("HYDRANT", "消防栓破裂噴出大量水窪！", dev.x, dev.y, "#38bdf8")

    def _conduct_wire(self, start_wire: Device, owner_id: str | None = None) -> None:
        visited = {start_wire.id}
        queue = deque([start_wire])
        dev_map = self._dev_by_id
        while queue:
            cur = queue.popleft()
            for f in self.fighters:
                if f.form == FormState.TRANSFORMED and f.z_layer == ZLayer.GROUND:
                    if owner_id is not None and f.id == owner_id:
                        continue
                    if math.hypot(f.x - cur.x, f.y - cur.y) <= cur.radius + 1.5:
                        self._apply_status(f, StatusType.PARALYZE, 40)
            for nid in cur.linked_ids:
                if nid not in visited and nid in dev_map:
                    visited.add(nid)
                    nxt = dev_map[nid]
                    self._emit_vfx({"kind": "LIGHTNING_ARC", "x": cur.x, "y": cur.y, "tx": nxt.x, "ty": nxt.y, "z": 0, "color": "#facc15", "ttl": 10, "max_ttl": 10})
                    queue.append(nxt)

    def _add_sleep_progress(self, target: Fighter, amount: float, attacker: Fighter | None = None, dur: int = 65) -> None:
        if target.form != FormState.TRANSFORMED:
            return
        mult = POWER_POOL[attacker.driver.equipped_power].inflict_status_dur_mult if attacker else 1.0
        target.sleep_progress += amount * mult
        if target.sleep_progress >= 100.0:
            target.sleep_progress = 0.0
            self._apply_status(target, StatusType.SLEEP, dur, attacker=attacker)

    def _add_monster_sleep_progress(self, m: Monster, amount: float, attacker: Fighter | None = None, dur: int = 65) -> None:
        if m.hp <= 0:
            return
        mult = POWER_POOL[attacker.driver.equipped_power].inflict_status_dur_mult if attacker else 1.0
        m.sleep_progress += amount * mult
        if m.sleep_progress >= 100.0:
            m.sleep_progress = 0.0
            adj_dur = max(1, int(dur * mult))
            m.statuses[StatusType.SLEEP] = max(m.statuses.get(StatusType.SLEEP, 0), adj_dur)

    def _add_freeze_progress(self, target: Fighter, amount: float, attacker: Fighter | None = None) -> None:
        if StatusType.FREEZE in target.statuses or target.freeze_immune_ticks > 0:
            return
        eff = amount * (1.35 if StatusType.WET in target.statuses else 1.0)
        target.freeze_progress += eff
        if target.freeze_progress >= 100.0:
            target.freeze_progress = 0.0
            self._apply_status(target, StatusType.FREEZE, 28, attacker=attacker)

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

        # 受擊顯形與受擊方向硬直動畫
        target.stealth_ticks = 0
        target.hit_react_ticks = 6
        hdx = target.x - src_x
        hdy = target.y - src_y
        hd = math.hypot(hdx, hdy)
        if hd > 1e-4:
            target.hit_dir_x = hdx / hd
            target.hit_dir_y = hdy / hd
        elif attacker is not None:
            target.hit_dir_x = attacker.facing_x
            target.hit_dir_y = attacker.facing_y

        # 切換 Armor 或販賣機操作期間被打斷並進入暈眩（霸體可防一次打斷）
        if target.switching_ticks > 0 and target.super_armor_ticks == 0:
            target.switching_ticks = 0
            target.pending_switch_action = None
            self._apply_status(target, StatusType.STUN, 30)
            self.add_event("INTERRUPT", f"{target.name} 切換被打斷並暈眩！", target.x, target.y, "#fb923c")
        if target.casting_ticks > 0 and target.super_armor_ticks == 0:
            target.casting_ticks = 0
            target.pending_cast_action = None
            self._apply_status(target, StatusType.STUN, 24)
            self.add_event("INTERRUPT", f"{target.name} 操作販賣機遭到偷襲打斷並暈眩！", target.x, target.y, "#f97316")

        dmg = raw_dmg
        # 時間暫停（神之御數）期間傷害翻倍
        if attacker and self.time_freeze_ticks > 0 and attacker.id == self.time_freeze_owner:
            dmg *= 2.0

        # 睡眠驚醒首擊加傷
        bonus_tag = ""
        if StatusType.SLEEP in target.statuses:
            del target.statuses[StatusType.SLEEP]
            dmg *= 1.9 if (attacker and attacker.driver.equipped_power == "deadly_snake") else 1.6
            bonus_tag = "驚醒暴擊!"
            self._emit_vfx({"kind": "ELEM_REACTION", "reaction": "WAKE_CRIT", "x": target.x, "y": target.y, "z": int(target.z_layer), "r": 2.4, "ttl": 14, "max_ttl": 14})

        # 碎冰額外扣能（碎冰後給予短暫抗凍結，防止冰怪／冰武無限連凍）
        if StatusType.FREEZE in target.statuses and dmg > 1.0:
            del target.statuses[StatusType.FREEZE]
            target.freeze_progress = 0.0
            target.freeze_immune_ticks = max(target.freeze_immune_ticks, 36)
            dmg *= 1.65 if (attacker and attacker.driver.equipped_power == "earth_dragon" and attacker.driver.special_form_active) else 1.45
            bonus_tag = "碎冰!"
            self._emit_vfx({"kind": "ELEM_REACTION", "reaction": "SHATTER", "x": target.x, "y": target.y, "z": int(target.z_layer), "r": 2.8, "ttl": 16, "max_ttl": 16})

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
                rx = attacker.x - target.x
                ry = attacker.y - target.y
                rd = math.hypot(rx, ry)
                if rd > 1e-4:
                    self._displace_fighter(attacker, (rx / rd) * 3.5, (ry / rd) * 3.5, slide=True)
        elif target.defend_ticks > 0 and attacker and attacker.driver.equipped_power == "metal_lion":
            dmg *= 1.35

        final_dmg = dmg if atk_ignores else (dmg / def_mult)
        target.energy = max(0.0, target.energy - final_dmg)
        if final_dmg >= 1.0:
            self._emit_vfx({
                "kind": "HIT_SPARK",
                "x": target.x,
                "y": target.y,
                "z": int(target.z_layer),
                "dmg": round(final_dmg, 1),
                "element": element.value,
                "tag": bonus_tag,
                "blocked": bool(target.defend_ticks > 0 and not atk_ignores),
                "ttl": 12,
                "max_ttl": 12,
            })
        if attacker:
            attacker.damage_dealt += final_dmg
            attacker.hits_landed += 1

        # 元素附帶異常與地形反應（限由角色/怪物發動的攻擊，避免蒸發環境傷害遞迴）
        if attacker is not None and element != Element.NONE:
            self._trigger_element_on_area(target.x, target.y, 2.0, element, owner_id=attacker.id)
        if element == Element.FIRE:
            self._apply_status(target, StatusType.BURN, 60)
        elif element == Element.WATER:
            self._apply_status(target, StatusType.WET, 60)
        elif element == Element.ELECTRIC and StatusType.WET in target.statuses:
            self._apply_status(target, StatusType.PARALYZE, 24)
            self._emit_vfx({"kind": "ELEM_REACTION", "reaction": "ELECTRO_SHOCK", "x": target.x, "y": target.y, "z": int(target.z_layer), "r": 2.6, "ttl": 14, "max_ttl": 14})
        elif element == Element.ICE:
            self._add_freeze_progress(target, 38.0, attacker=attacker)

        # 電路被動：所有攻擊附帶微弱感電（並導通目標腳下水窪/電線）
        if attacker and attacker.driver.equipped_power == "circuit":
            self._trigger_element_on_area(target.x, target.y, 2.0, Element.ELECTRIC, owner_id=attacker.id)
            if StatusType.WET in target.statuses:
                self._apply_status(target, StatusType.PARALYZE, 26, attacker=attacker)
                self._emit_vfx({"kind": "ELEM_REACTION", "reaction": "ELECTRO_SHOCK", "x": target.x, "y": target.y, "z": int(target.z_layer), "r": 2.4, "ttl": 12, "max_ttl": 12})
            else:
                self._apply_status(target, StatusType.PARALYZE, 10, attacker=attacker)

        # 致命蛇特殊形態攻擊附毒與睡眠
        if attacker and attacker.driver.equipped_power == "deadly_snake" and attacker.driver.special_form_active:
            self._apply_status(target, StatusType.POISON, 70, attacker=attacker)
            self._add_sleep_progress(target, 18.0, attacker=attacker)

        # 碰撞推擠位移（安全碰撞檢測 + 撞牆暈眩判定，鐵甲等具抗推力減免）
        eff_push_force = push_force * max(0.0, 1.0 - p_def.knockback_resist)
        if abs(eff_push_force) > 0.1 and p_def.id != "absolute_iron" and target.super_armor_ticks == 0:
            dx = target.x - src_x
            dy = target.y - src_y
            dist = math.hypot(dx, dy)
            if dist > 1e-4:
                hit_wall = self._displace_fighter(
                    target,
                    (dx / dist) * eff_push_force,
                    (dy / dist) * eff_push_force,
                    slide=False,
                )
                if hit_wall and eff_push_force >= 3.5:
                    wall_dmg = 8.0 if (attacker and attacker.driver.equipped_power == "giant_strength") else 4.0
                    target.energy = max(0.0, target.energy - wall_dmg)
                    self._apply_status(target, StatusType.STUN, 20)
                    self.add_event("WALL_SLAM", f"{target.name} 被推擠撞牆暈眩！", target.x, target.y, "#fb923c")

        if target.energy <= 0.0:
            self._force_revert_to_human(target, "受擊能量歸零")

    def _force_revert_to_human(self, f: Fighter, reason: str) -> None:
        f.form = FormState.HUMAN
        f.energy = 0.0
        f.transform_anim_ticks = 8
        self._land_fighter_to_ground(f, allow_roof=True)
        f.driver.special_form_active = False
        f.pending_finisher_id = None
        f.pending_finisher_ticks = 0
        f.pending_finisher_max = 0
        # 閃現被動：被打出變身時重置瞬移冷卻並額外保留 15 點初始能量加速再變身
        if f.driver.equipped_power == "blink":
            f.dodge_cd = 0
            f.power_active_cd = 0
            f.energy = max(f.energy, 15.0)
        self._emit_vfx({"kind": "REVERT_BURST", "x": f.x, "y": f.y, "z": 0, "r": 2.6, "color": "#ef4444", "ttl": 10, "max_ttl": 10})
        self.add_event("REVERT", f"{f.name} 退回肉身（{reason}）", f.x, f.y, "#ef4444")

    def _eliminate_fighter(self, target: Fighter, killer: Fighter | None, reason: str) -> None:
        target.form = FormState.ELIMINATED
        self.eliminated_counter += 1
        self._emit_vfx({"kind": "KO_BURST", "x": target.x, "y": target.y, "z": int(target.z_layer), "r": 5.5, "color": "#ef4444", "ttl": 18, "max_ttl": 18})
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
            # 時間暫停期間凍結非施放者的飛行道具
            if self.time_freeze_ticks > 0 and p.owner_id != self.time_freeze_owner:
                alive_projs.append(p)
                continue
            p.ttl_ticks -= 1
            if p.ttl_ticks <= 0:
                if p.element != Element.NONE:
                    self._trigger_element_on_area(p.x, p.y, max(1.8, p.radius + 1.0), p.element, owner_id=p.owner_id)
                continue
            p.x += p.vx
            p.y += p.vy
            if not (0.0 <= p.x <= MAP_SIZE and 0.0 <= p.y <= MAP_SIZE):
                continue

            # 飛行道具沿途僅在貼地高度與地面地形／場地裝置互動（高空飛行投射物不引爆腳下地面）
            if p.z_layer == ZLayer.GROUND and p.element != Element.NONE:
                self._trigger_element_on_area(p.x, p.y, max(1.5, p.radius + 0.7), p.element, owner_id=p.owner_id)

            # 掩體阻擋判定（若為可破壞掩體則扣血）
            hit_obs = False
            self._ensure_obs_grid()
            for obs in self._obs_grid.get((int(p.x // 20.0), int(p.y // 20.0)), ()):
                if abs(p.x - obs.x) <= obs.width * 0.5 and abs(p.y - obs.y) <= obs.height * 0.5:
                    if obs.is_high or not p.is_3d:
                        hit_obs = True
                        if obs.destructible:
                            obs.hp -= p.damage * p.destruct_mult
                            if obs.hp <= 0.0:
                                self.arena.obstacles.remove(obs)
                                self._obs_version += 1
                                self.add_event("DESTRUCT", "可破壞掩體遭擊碎！", obs.x, obs.y, "#cbd5e1")
                        break
            if hit_obs:
                if p.element != Element.NONE:
                    self._trigger_element_on_area(p.x, p.y, max(2.0, p.radius + 1.1), p.element, owner_id=p.owner_id)
                continue

            hit_target = False
            for f in self.fighters:
                if f.id == p.owner_id or f.form == FormState.ELIMINATED:
                    continue
                if not p.is_3d and (f.z_layer != p.z_layer or abs(f.standing_elev - p.elev) > 2.5):
                    continue
                hit_r = p.radius + 0.9
                if (f.x - p.x) ** 2 + (f.y - p.y) ** 2 <= hit_r * hit_r:
                    if f.form == FormState.TRANSFORMED and any(
                        ARMOR_POOL[aid].projectile_immune for aid in f.driver.equipped_armors if aid in ARMOR_POOL
                    ):
                        hit_target = True  # 反射斗篷等飛行道具免疫
                        break
                    owner = self.fighter_by_id.get(p.owner_id)
                    self._apply_damage(f, p.damage, owner, p.element, push_force=p.push_force, src_x=p.x, src_y=p.y)
                    if p.sleep_build > 0:
                        self._add_sleep_progress(f, p.sleep_build)
                    if p.poison_build > 0:
                        self._apply_status(f, StatusType.POISON, 80)
                    if p.status is not None and p.status_dur > 0:
                        self._apply_status(f, p.status, p.status_dur)
                    hit_target = True
                    break

            if hit_target:
                if p.element != Element.NONE:
                    self._trigger_element_on_area(p.x, p.y, max(2.0, p.radius + 1.1), p.element, owner_id=p.owner_id)
                continue

            for m in self.arena.monsters:
                mr = p.radius + 1.2
                if m.hp > 0 and (m.x - p.x) ** 2 + (m.y - p.y) ** 2 <= mr * mr:
                    owner = self.fighter_by_id.get(p.owner_id)
                    self._damage_monster(
                        m,
                        p.damage,
                        owner,
                        p.element,
                        push_force=p.push_force,
                        src_x=p.x,
                        src_y=p.y,
                        sleep_build=p.sleep_build,
                        poison_build=p.poison_build,
                    )
                    hit_target = True
                    break

            if hit_target:
                if p.element != Element.NONE:
                    self._trigger_element_on_area(p.x, p.y, max(2.0, p.radius + 1.1), p.element, owner_id=p.owner_id)
                continue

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

    def _damage_monster(
        self,
        m: Monster,
        raw_dmg: float,
        attacker: Fighter | None,
        element: Element = Element.NONE,
        push_force: float = 0.0,
        src_x: float = 0.0,
        src_y: float = 0.0,
        status: StatusType | None = None,
        status_dur: int = 0,
        sleep_build: float = 0.0,
        poison_build: float = 0.0,
    ) -> None:
        if m.hp <= 0 or m.spawn_anim_ticks > 8:
            return
        dmg = raw_dmg
        if StatusType.SLEEP in m.statuses and dmg > 1.0:
            del m.statuses[StatusType.SLEEP]
            dmg *= 1.9 if (attacker and attacker.driver.equipped_power == "deadly_snake") else 1.6
            self._emit_vfx({"kind": "ELEM_REACTION", "reaction": "WAKE_CRIT", "x": m.x, "y": m.y, "z": 0, "r": 2.4, "ttl": 14, "max_ttl": 14})
        if StatusType.FREEZE in m.statuses and dmg > 1.0:
            del m.statuses[StatusType.FREEZE]
            m.freeze_immune_ticks = max(m.freeze_immune_ticks, 36)
            dmg *= 1.45
            self._emit_vfx({"kind": "ELEM_REACTION", "reaction": "SHATTER", "x": m.x, "y": m.y, "z": 0, "r": 2.4, "ttl": 14, "max_ttl": 14})
        if StatusType.BURN in m.statuses:
            dmg *= 1.15

        if element == Element.FIRE:
            m.statuses[StatusType.BURN] = max(m.statuses.get(StatusType.BURN, 0), 70)
        elif element == Element.WATER:
            m.statuses[StatusType.WET] = max(m.statuses.get(StatusType.WET, 0), 70)
        elif element == Element.ELECTRIC and m.paralyze_immune_ticks == 0:
            if StatusType.WET in m.statuses:
                m.statuses[StatusType.PARALYZE] = max(m.statuses.get(StatusType.PARALYZE, 0), 24)
                m.paralyze_immune_ticks = 22
                self._emit_vfx({"kind": "ELEM_REACTION", "reaction": "ELECTRO_SHOCK", "x": m.x, "y": m.y, "z": 0, "r": 2.4, "ttl": 12, "max_ttl": 12})
            else:
                m.statuses[StatusType.PARALYZE] = max(m.statuses.get(StatusType.PARALYZE, 0), 12)
                m.paralyze_immune_ticks = 14
        elif element == Element.ICE and StatusType.FREEZE not in m.statuses and m.freeze_immune_ticks == 0:
            if m.is_boss:
                m.freeze_progress += 38.0 * (1.35 if StatusType.WET in m.statuses else 1.0)
                if m.freeze_progress >= 100.0:
                    m.freeze_progress = 0.0
                    m.statuses[StatusType.FREEZE] = 22
                    m.freeze_immune_ticks = 45
            else:
                m.statuses[StatusType.FREEZE] = 26
                m.freeze_immune_ticks = 36

        if poison_build > 0.0:
            m.statuses[StatusType.POISON] = max(m.statuses.get(StatusType.POISON, 0), 80)
        if sleep_build > 0.0:
            self._add_monster_sleep_progress(m, sleep_build, attacker=attacker)
        if attacker and attacker.driver.equipped_power == "deadly_snake" and attacker.driver.special_form_active:
            m.statuses[StatusType.POISON] = max(m.statuses.get(StatusType.POISON, 0), 70)
            self._add_monster_sleep_progress(m, 18.0, attacker=attacker)
        if status is not None:
            out_mult = POWER_POOL[attacker.driver.equipped_power].inflict_status_dur_mult if (attacker and status in (StatusType.POISON, StatusType.SLEEP)) else 1.0
            adj_dur = max(1, int(max(1, status_dur) * out_mult))
            m.statuses[status] = max(m.statuses.get(status, 0), adj_dur)
            if status == StatusType.SLEEP:
                m.sleep_progress = 0.0

        if attacker is not None:
            m.last_attacker_id = attacker.id
            m.aggro_ticks = 100  # 受擊反擊仇恨 5 秒（防遠程無傷風箏）

        eff_push = push_force * (0.25 if m.is_boss else (0.45 if m.is_elite else 0.8))
        if abs(eff_push) > 0.25 and not (StatusType.FREEZE in m.statuses):
            dx = m.x - src_x
            dy = m.y - src_y
            dist = math.hypot(dx, dy)
            if dist > 1e-4:
                nx = max(3.0, min(MAP_SIZE - 3.0, m.x + (dx / dist) * min(3.0, eff_push)))
                ny = max(3.0, min(MAP_SIZE - 3.0, m.y + (dy / dist) * min(3.0, eff_push)))
                if not self._is_blocked(nx, ny, ZLayer.GROUND):
                    m.x, m.y = nx, ny

        m.hp -= dmg
        if m.hp <= 0:
            self._on_monster_killed(m, attacker)

    def _on_monster_killed(self, m: Monster, killer: Fighter | None) -> None:
        # 怪物只掉落資源與 Armor / Finisher（不掉落 Power）；元素怪必有機率掉落對應元素道具
        if killer:
            killer.coins += m.reward_coins
            if killer.driver.equipped_power == "engine_core" and killer.driver.special_form_active:
                killer.energy = min(killer.max_energy, killer.energy + 12.0)

        elem_loot_map = {
            Element.FIRE: [("ARMOR", "fire_armor"), ("ARMOR", "flamethrower"), ("FINISHER", "blazing_strike")],
            Element.WATER: [("ARMOR", "water_armor"), ("FINISHER", "tidal_surf")],
            Element.ELECTRIC: [("ARMOR", "electric_armor"), ("ARMOR", "stun_baton"), ("FINISHER", "thunder_circle")],
            Element.WIND: [("ARMOR", "wind_armor"), ("FINISHER", "ki_fist")],
            Element.ICE: [("ARMOR", "ice_armor"), ("FINISHER", "permafrost_spin")],
        }

        if m.is_boss:
            high_a = self.rng.choice(HIGH_TIER_ARMORS)
            high_f = self.rng.choice(HIGH_TIER_FINISHERS)
            self.loot_drops.append(LootDrop(self._next_id("drop"), "FINAL_ENHANCER", "final_enhancer", m.x, m.y))
            self.loot_drops.append(LootDrop(self._next_id("drop"), "ARMOR", high_a, m.x - 1.5, m.y))
            self.loot_drops.append(LootDrop(self._next_id("drop"), "FINISHER", high_f, m.x + 1.5, m.y))
            self.add_event("BOSS_KILL", "中央 Boss 遭擊破，掉落最終強化器與高階裝備！", m.x, m.y, "#a855f7")
        elif m.is_elite:
            m.respawn_ticks = 2400 if self.schedule_mode == "STANDARD" else 1200
            if m.element in elem_loot_map and self.rng.random() < 0.85:
                dk, did = self.rng.choice(elem_loot_map[m.element])
                self.loot_drops.append(LootDrop(self._next_id("drop"), dk, did, m.x, m.y))
            elif self.rng.random() < 0.75:
                if self.rng.random() < 0.6:
                    t2_armors = [aid for aid, a in ARMOR_POOL.items() if a.tier == 2]
                    aid = self.rng.choice(t2_armors)
                    self.loot_drops.append(LootDrop(self._next_id("drop"), "ARMOR", aid, m.x, m.y))
                else:
                    fid = self.rng.choice(get_drawable_finishers(include_high=False))
                    self.loot_drops.append(LootDrop(self._next_id("drop"), "FINISHER", fid, m.x, m.y))
            self.add_event("ELITE_KILL", f"區域元素菁英怪遭擊破！（+{m.reward_coins} 金幣）", m.x, m.y, "#f59e0b")
        else:
            m.respawn_ticks = 1800 if self.schedule_mode == "STANDARD" else 500
            if m.element in elem_loot_map and self.rng.random() < 0.50:
                dk, did = self.rng.choice(elem_loot_map[m.element])
                self.loot_drops.append(LootDrop(self._next_id("drop"), dk, did, m.x, m.y))
            elif self.rng.random() < 0.25:
                if self.rng.random() < 0.65:
                    t1_armors = [aid for aid, a in ARMOR_POOL.items() if a.tier == 1]
                    aid = self.rng.choice(t1_armors)
                    self.loot_drops.append(LootDrop(self._next_id("drop"), "ARMOR", aid, m.x, m.y))
                else:
                    fid = self.rng.choice(get_drawable_finishers(include_high=False))
                    self.loot_drops.append(LootDrop(self._next_id("drop"), "FINISHER", fid, m.x, m.y))

    def _move_monster_step(self, m: Monster, dx: float, dy: float, spd: float) -> None:
        for ang in (0.0, 0.7, -0.7):
            ca, sa = math.cos(ang), math.sin(ang)
            rx = dx * ca - dy * sa
            ry = dx * sa + dy * ca
            nx = max(3.0, min(MAP_SIZE - 3.0, m.x + rx * spd))
            ny = max(3.0, min(MAP_SIZE - 3.0, m.y + ry * spd))
            if not self._is_blocked(nx, ny, ZLayer.GROUND):
                m.x, m.y = nx, ny
                return

    def _update_monsters(self) -> None:
        alive_f_pos = [(f.x, f.y) for f in self.fighters if f.form != FormState.ELIMINATED]
        for m in self.arena.monsters:
            if m.hp <= 0:
                if not m.is_boss and m.respawn_ticks > 0:
                    m.respawn_ticks -= 1
                    if m.respawn_ticks == 25:
                        self._emit_vfx({
                            "kind": "WARNING_RING", "x": m.home_x, "y": m.home_y, "z": 0,
                            "r": 2.4 if m.is_elite else 1.6, "color": "#38bdf8", "ttl": 25, "max_ttl": 25,
                        })
                    if m.respawn_ticks == 0:
                        m.hp = m.max_hp
                        m.x, m.y = m.home_x, m.home_y
                        m.statuses.clear()
                        m.sleep_progress = 0.0
                        m.freeze_progress = 0.0
                        m.freeze_immune_ticks = 0
                        m.paralyze_immune_ticks = 0
                        m.last_attacker_id = None
                        m.aggro_ticks = 0
                        m.spawn_anim_ticks = 20
                        m.spawn_anim_max = 20
                        m.ai_state = "PATROL"
                        self._emit_vfx({
                            "kind": "TRANSFORM_BURST", "subtype": "monster_spawn", "x": m.x, "y": m.y, "z": 0,
                            "r": 3.4 if m.is_elite else 2.4, "color": "#38bdf8", "label": "✨ 魔物重生!", "ttl": 16, "max_ttl": 16,
                        })
                continue

            if m.spawn_anim_ticks > 0:
                m.spawn_anim_ticks -= 1
            if m.attack_cd > 0:
                m.attack_cd -= 1
            if m.skill_cd > 0:
                m.skill_cd -= 1
            if m.attack_anim_ticks > 0:
                m.attack_anim_ticks -= 1
            if m.aggro_ticks > 0:
                m.aggro_ticks -= 1
            if m.freeze_immune_ticks > 0:
                m.freeze_immune_ticks -= 1
            if m.paralyze_immune_ticks > 0:
                m.paralyze_immune_ticks -= 1
            if m.freeze_progress > 0.0 and StatusType.FREEZE not in m.statuses:
                m.freeze_progress = max(0.0, m.freeze_progress - 0.5)

            # 怪物元素異常結算（燃燒持續扣血、中毒緩速、麻痺/凍結/睡眠/暈眩定身）
            if m.sleep_progress > 0.0 and StatusType.SLEEP not in m.statuses:
                m.sleep_progress = max(0.0, m.sleep_progress - 0.25)
            expired_s = []
            for st_k, st_t in m.statuses.items():
                if st_t <= 1:
                    expired_s.append(st_k)
                else:
                    m.statuses[st_k] = st_t - 1
            for st_k in expired_s:
                del m.statuses[st_k]
            if StatusType.BURN in m.statuses and self.tick % 10 == 0:
                m.hp -= 2.2
                if m.hp <= 0:
                    self._on_monster_killed(m, self.fighter_by_id.get(m.last_attacker_id or ""))
                    continue
            if StatusType.POISON in m.statuses and self.tick % 4 == 0:
                if m.attack_cd > 0:
                    m.attack_cd += 1
                if m.skill_cd > 0:
                    m.skill_cd += 1
            if any(s in m.statuses for s in (StatusType.PARALYZE, StatusType.FREEZE, StatusType.SLEEP, StatusType.STUN)):
                continue

            # 確保出生點座標已初始化
            if m.home_x == 0.0 and m.home_y == 0.0:
                m.home_x, m.home_y = m.x, m.y

            aggro_r = 28.0 if m.is_boss else (20.0 if m.is_elite else 14.0)
            if not m.is_boss and m.aggro_ticks == 0 and m.ai_state == "PATROL" and (self.tick % 5 != 0):
                far_gate = (aggro_r + 12.0) ** 2
                if all((fx - m.x) ** 2 + (fy - m.y) ** 2 > far_gate for fx, fy in alive_f_pos):
                    continue
            leash_r = 40.0 if m.is_boss else (32.0 if m.is_elite else 24.0)
            atk_r = 4.2 if m.is_boss else (3.0 if m.is_elite else (16.5 if m.kind == "RANGED" else 2.6))
            move_spd = 0.26 if m.is_boss else (0.30 if m.is_elite else (0.26 if m.kind == "CHARGER" else 0.22))
            if StatusType.POISON in m.statuses:
                move_spd *= 0.72

            # 1. 尋找目標：優先鎖定剛攻擊自己的仇恨來源（防遠程風箏），否則索敵警戒範圍內最近敵人
            target: Fighter | None = None
            best_d = aggro_r
            home_dist = math.hypot(m.x - m.home_x, m.y - m.home_y)
            if m.aggro_ticks > 0 and m.last_attacker_id and home_dist < leash_r * 1.4:
                cand = self.fighter_by_id.get(m.last_attacker_id)
                if cand and cand.form != FormState.ELIMINATED and not self._is_stealthed(cand):
                    cd = math.hypot(cand.x - m.x, cand.y - m.y)
                    if cd <= leash_r * 1.5:
                        target = cand
                        best_d = cd
            if target is None and home_dist < leash_r:
                for f in self.fighters:
                    if f.form == FormState.ELIMINATED or self._is_stealthed(f):
                        continue
                    d = math.hypot(f.x - m.x, f.y - m.y)
                    if d < best_d:
                        best_d = d
                        target = f

            # 2. 狀態機決策：RETURN / PATROL / CHASE / ATTACK
            if target is None:
                if home_dist > 6.0:
                    m.ai_state = "RETURN"
                    dx, dy = (m.home_x - m.x) / home_dist, (m.home_y - m.y) / home_dist
                    m.facing_x, m.facing_y = dx, dy
                    self._move_monster_step(m, dx, dy, move_spd)
                    if self.tick % 20 == 0 and m.hp < m.max_hp:
                        m.hp = min(m.max_hp, m.hp + (4.0 if m.is_boss else 2.0))
                else:
                    m.ai_state = "PATROL"
                    seed_off = (zlib.crc32(m.id.encode()) % 100) * 0.1
                    ang = (self.tick * 0.02) + seed_off
                    tx = m.home_x + math.cos(ang) * 5.0
                    ty = m.home_y + math.sin(ang) * 5.0
                    pd = math.hypot(tx - m.x, ty - m.y)
                    if pd > 0.4:
                        dx, dy = (tx - m.x) / pd, (ty - m.y) / pd
                        m.facing_x, m.facing_y = dx, dy
                        self._move_monster_step(m, dx, dy, move_spd * 0.45)
                continue

            # 有仇恨目標 → 轉向目標
            dx = (target.x - m.x) / max(1e-4, best_d)
            dy = (target.y - m.y) / max(1e-4, best_d)
            m.facing_x, m.facing_y = dx, dy

            # 遠程砲手怪 / 元素怪遠距離反擊（防無傷拉打風箏）
            if not m.is_boss and not m.is_elite and m.kind in ("RANGED", "ELEMENTAL") and m.skill_cd <= 0 and 4.5 <= best_d <= 18.0:
                m.ai_state = "ATTACK"
                m.skill_cd = 45 if m.kind == "RANGED" else 65
                m.attack_anim_ticks = 12
                m.attack_anim_max = 12
                self.projectiles.append(
                    Projectile(
                        id=self._next_id("proj"),
                        owner_id=m.id,
                        x=m.x + dx * 1.2,
                        y=m.y + dy * 1.2,
                        z_layer=target.z_layer,
                        vx=dx * 1.35,
                        vy=dy * 1.35,
                        is_3d=True,
                        damage=m.atk * 0.9,
                        element=m.element,
                        ttl_ticks=15,
                        radius=0.65,
                        push_force=1.6,
                        style="SHOOT",
                    )
                )
                continue

            # 衝鋒怪 / 菁英怪被風箏時發動突進貼臉
            if not m.is_boss and (m.kind == "CHARGER" or m.is_elite) and m.skill_cd <= 0 and 5.5 <= best_d <= 14.0:
                m.ai_state = "ATTACK"
                m.skill_cd = 65
                m.attack_anim_ticks = 12
                m.attack_anim_max = 12
                ox, oy = m.x, m.y
                self._move_monster_step(m, dx, dy, min(5.5, best_d - 1.5))
                self._emit_vfx({"kind": "DASH_TRAIL", "x": ox, "y": oy, "tx": m.x, "ty": m.y, "z": 0, "ttl": 8, "max_ttl": 8})
                continue

            # BOSS 與菁英怪專屬範圍技能（含明顯蓄力前搖 + 紅圈預警 + 高威脅爆發！）
            if m.is_boss and m.skill_cd <= 0 and best_d <= 22.0:
                m.ai_state = "ATTACK"
                m.skill_cd = 95
                m.attack_anim_ticks = 18
                m.attack_anim_max = 18
                # BOSS 對空/對地高速高能砲（22 傷）+ 3 連交錯雷霆落雷預警轟炸（每發 28 傷 + 麻痺！）
                self.projectiles.append(
                    Projectile(
                        id=self._next_id("proj"),
                        owner_id="BOSS",
                        x=m.x + dx * 1.8,
                        y=m.y + dy * 1.8,
                        z_layer=target.z_layer,
                        vx=dx * 1.65,
                        vy=dy * 1.65,
                        is_3d=True,
                        damage=22.0,
                        element=Element.ELECTRIC,
                        ttl_ticks=18,
                        radius=1.2,
                        push_force=3.8,
                        style="CANNON",
                    )
                )
                for s_idx, (ox, oy) in enumerate([(0.0, 0.0), (4.2, -3.0), (-4.2, 3.0)]):
                    sx = max(4.0, min(MAP_SIZE - 4.0, target.x + ox))
                    sy = max(4.0, min(MAP_SIZE - 4.0, target.y + oy))
                    delay = 22 + s_idx * 6
                    self._emit_vfx({
                        "kind": "WARNING_RING", "x": sx, "y": sy, "z": 0,
                        "r": 4.8, "color": "#a855f7", "ttl": delay, "max_ttl": delay,
                    })
                    self.pending_strikes.append({
                        "owner_id": "BOSS", "x": sx, "y": sy, "r": 4.8,
                        "damage": 28.0, "element": Element.ELECTRIC, "delay": delay, "label": "BOSS 雷霆轟擊",
                    })
                continue

            if m.is_elite and m.skill_cd <= 0 and best_d <= 8.5:
                m.ai_state = "ATTACK"
                m.skill_cd = 85
                m.attack_anim_ticks = 16
                m.attack_anim_max = 16
                e_colors = {
                    Element.FIRE: "#f97316",
                    Element.WATER: "#38bdf8",
                    Element.ELECTRIC: "#facc15",
                    Element.WIND: "#4ade80",
                    Element.ICE: "#67e8f9",
                }
                e_col = e_colors.get(m.element, "#f97316")
                # 菁英怪專屬技能：18 tick 對應元素預警 → 元素震地重砸
                self._emit_vfx({
                    "kind": "WARNING_RING", "x": m.x, "y": m.y, "z": 0,
                    "r": 6.2, "color": e_col, "ttl": 18, "max_ttl": 18,
                })
                self.pending_strikes.append({
                    "owner_id": "ELITE", "x": m.x, "y": m.y, "r": 6.2,
                    "damage": 24.0, "element": m.element, "color": e_col, "delay": 18, "label": f"菁英{m.element.value}震地",
                })
                continue

            if best_d <= atk_r and m.attack_cd <= 0:
                if m.kind == "RANGED":
                    m.ai_state = "ATTACK"
                    m.attack_cd = 26
                    m.attack_anim_ticks = 12
                    m.attack_anim_max = 12
                    self.projectiles.append(
                        Projectile(
                            id=self._next_id("proj"),
                            owner_id=m.id,
                            x=m.x + dx * 1.2,
                            y=m.y + dy * 1.2,
                            z_layer=target.z_layer,
                            vx=dx * 1.45,
                            vy=dy * 1.45,
                            is_3d=True,
                            damage=m.atk,
                            element=m.element,
                            ttl_ticks=14,
                            radius=0.65,
                            push_force=1.6,
                            style="SHOOT",
                        )
                    )
                elif target.z_layer == ZLayer.GROUND or m.is_boss:
                    m.ai_state = "ATTACK"
                    m.attack_cd = 22 if m.is_boss else (24 if m.is_elite else 26)
                    anim_len = 16 if m.is_boss else (14 if m.is_elite else 12)
                    m.attack_anim_ticks = anim_len
                    m.attack_anim_max = anim_len
                    fx_kind = "SLAM" if (m.is_boss or m.is_elite or m.kind == "CHARGER") else "SLASH"
                    self._emit_vfx({
                        "kind": fx_kind,
                        "x": m.x, "y": m.y, "tx": target.x, "ty": target.y,
                        "z": int(target.z_layer), "r": atk_r, "element": m.element.value, "ttl": 8, "max_ttl": 8,
                    })
                    self._apply_damage(target, m.atk, None, m.element, push_force=3.2 if m.is_boss else 1.8, src_x=m.x, src_y=m.y)
            elif best_d > atk_r * 0.85:
                m.ai_state = "CHASE"
                self._move_monster_step(m, dx, dy, move_spd)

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
                        self._grant_armor(f, d.item_id)
                    elif d.kind == "FINISHER":
                        self._grant_finisher(f, d.item_id)
                    elif d.kind == "FINAL_ENHANCER":
                        f.has_final_enhancer = True
                        f.driver.power_level = f.driver.max_power_level
                        f.driver.special_form_unlocked = True
                    return
            return

        # 販賣機交換所互動（加入 18 Tick 讀條與受擊打斷暈眩風險 + 抽獎機率風險）
        near_vm = None
        for vm in self.arena.vending_machines:
            if math.hypot(vm.x - f.x, vm.y - f.y) <= 4.5:
                near_vm = vm
                break
        if not near_vm:
            return

        draw_cost = 25 if self.schedule_mode == "STANDARD" else 20
        up_power_cost = (50 if f.driver.power_level == 1 else 100) if self.schedule_mode == "STANDARD" else 30
        up_driver_cost = (55 if (f.driver.armor_slots + f.driver.finisher_slots) <= 2 else 90) if self.schedule_mode == "STANDARD" else 40
        valid = False
        if kind == "DRAW_ITEM" and f.coins >= draw_cost:
            valid = True
        elif kind == "SELL_EXTRA" and (f.bag_armors or f.bag_finishers):
            valid = True
        elif kind == "UPGRADE_POWER" and f.coins >= up_power_cost and f.driver.power_level < f.driver.max_power_level:
            valid = True
        elif kind == "UPGRADE_DRIVER" and f.coins >= up_driver_cost and (f.driver.armor_slots < 3 or f.driver.finisher_slots < 3):
            valid = True

        if valid:
            f.casting_ticks = 14 if kind == "SELL_EXTRA" else 18
            f.pending_cast_action = {"kind": kind, "vm_x": near_vm.x, "vm_y": near_vm.y}
            self._emit_vfx({
                "kind": "RING",
                "x": near_vm.x,
                "y": near_vm.y,
                "z": 0,
                "r": 4.2,
                "color": "#facc15",
                "ttl": f.casting_ticks,
                "max_ttl": f.casting_ticks,
            })

    def _complete_vending_cast(self, f: Fighter, payload: dict[str, Any]) -> None:
        kind = payload.get("kind", "")
        draw_cost = 25 if self.schedule_mode == "STANDARD" else 20
        if kind == "DRAW_ITEM" and f.coins >= draw_cost:
            f.coins -= draw_cost
            roll = self.rng.random()
            # 抽獎分級機率：62% 普通 T1、35% 進階 T2、3% 極低機率高階 T3（T3 主要靠空投與 Boss 爭奪）
            if roll < 0.03:
                if self.rng.random() < 0.55:
                    item_id = self.rng.choice(HIGH_TIER_ARMORS)
                    self._grant_armor(f, item_id)
                    self.add_event("VENDING", f"{f.name} 抽中【高階武裝】{ARMOR_POOL[item_id].name}！", f.x, f.y, "#facc15")
                else:
                    item_id = self.rng.choice(HIGH_TIER_FINISHERS)
                    self._grant_finisher(f, item_id)
                    self.add_event("VENDING", f"{f.name} 抽中【高階必殺】{FINISHER_POOL[item_id].name}！", f.x, f.y, "#facc15")
            elif roll < 0.38:
                t2_armors = [aid for aid, a in ARMOR_POOL.items() if a.tier == 2]
                if self.rng.random() < 0.6 and t2_armors:
                    item_id = self.rng.choice(t2_armors)
                    self._grant_armor(f, item_id)
                    self.add_event("VENDING", f"{f.name} 抽中進階武裝「{ARMOR_POOL[item_id].name}」", f.x, f.y, "#38bdf8")
                else:
                    item_id = self.rng.choice(get_drawable_finishers(include_high=False))
                    self._grant_finisher(f, item_id)
                    self.add_event("VENDING", f"{f.name} 抽中必殺「{FINISHER_POOL[item_id].name}」", f.x, f.y, "#38bdf8")
            else:
                t1_armors = [aid for aid, a in ARMOR_POOL.items() if a.tier == 1]
                if self.rng.random() < 0.6 and t1_armors:
                    item_id = self.rng.choice(t1_armors)
                    self._grant_armor(f, item_id)
                    self.add_event("VENDING", f"{f.name} 抽中武裝「{ARMOR_POOL[item_id].name}」", f.x, f.y, "#cbd5e1")
                else:
                    item_id = self.rng.choice(get_drawable_finishers(include_high=False))
                    self._grant_finisher(f, item_id)
                    self.add_event("VENDING", f"{f.name} 抽中必殺「{FINISHER_POOL[item_id].name}」", f.x, f.y, "#cbd5e1")
        elif kind == "SELL_EXTRA":
            if f.bag_armors:
                sold = f.bag_armors.pop()
                f.coins += 12
                self.add_event("VENDING", f"{f.name} 變現 {ARMOR_POOL[sold].name} (+12 金幣)", f.x, f.y, "#4ade80")
            elif f.bag_finishers:
                sold = f.bag_finishers.pop()
                f.coins += 12
                self.add_event("VENDING", f"{f.name} 變現 {FINISHER_POOL[sold].name} (+12 金幣)", f.x, f.y, "#4ade80")
        elif kind == "UPGRADE_POWER" and f.driver.power_level < f.driver.max_power_level:
            up_cost = (50 if f.driver.power_level == 1 else 100) if self.schedule_mode == "STANDARD" else 30
            if f.coins >= up_cost:
                f.coins -= up_cost
                f.driver.power_level += 1
                if f.driver.power_level >= f.driver.max_power_level:
                    f.driver.special_form_unlocked = True
                self.add_event("VENDING", f"{f.name} 強化 Power 至 Lv.{f.driver.power_level}！", f.x, f.y, "#c084fc")
        elif kind == "UPGRADE_DRIVER" and (f.driver.armor_slots < 3 or f.driver.finisher_slots < 3):
            drv_cost = (55 if (f.driver.armor_slots + f.driver.finisher_slots) <= 2 else 90) if self.schedule_mode == "STANDARD" else 40
            if f.coins >= drv_cost:
                f.coins -= drv_cost
                if f.driver.armor_slots < 3 and (f.driver.finisher_slots >= 3 or self.rng.random() < 0.5):
                    f.driver.armor_slots += 1
                    self.add_event("VENDING", f"{f.name} 變身器升級：武裝槽擴充至 {f.driver.armor_slots} 格！", f.x, f.y, "#38bdf8")
                elif f.driver.finisher_slots < 3:
                    f.driver.finisher_slots += 1
                    self.add_event("VENDING", f"{f.name} 變身器升級：必殺槽擴充至 {f.driver.finisher_slots} 格！", f.x, f.y, "#f43f5e")

    def _grant_armor(self, f: Fighter, item_id: str) -> None:
        # 撿取或抽獎一律先進背包，必須主動透過 SWAP_ARMOR 裝備至變身器槽位才能使用
        f.bag_armors.append(item_id)

    def _grant_finisher(self, f: Fighter, item_id: str) -> None:
        # 撿取或抽獎一律先進背包，必須主動透過 SWAP_FINISHER 裝備至變身器槽位才能使用
        f.bag_finishers.append(item_id)

    def _update_terrains_and_devices(self) -> None:
        kept_terrains = []
        ter_changed = False
        for t in self.arena.terrains:
            if t.ttl_ticks > 0:
                t.ttl_ticks -= 1
                if t.ttl_ticks == 0:
                    ter_changed = True
                    continue
            kept_terrains.append(t)
        self.arena.terrains = kept_terrains
        if ter_changed:
            self._ter_version += 1

        exploded_cars: list[Device] = []
        for dev in self.arena.devices:
            if dev.kind == "CAR" and dev.triggered and dev.fuse_ticks > 0:
                dev.fuse_ticks -= 1
                if dev.fuse_ticks == 0:
                    self._emit_vfx({"kind": "EXPLOSION", "x": dev.x, "y": dev.y, "z": 0, "r": 6.5, "color": "#f97316", "ttl": 16, "max_ttl": 16})
                    self._aoe_hit(None, dev.x, dev.y, 6.0, 28.0, Element.FIRE, push_force=6.5, is_3d=True, destruct_mult=2.0)
                    self.add_event("CAR_BOOM", "汽車爆炸引發大範圍擊退！", dev.x, dev.y, "#f97316")
                    exploded_cars.append(dev)
        if exploded_cars:
            self.arena.devices = [d for d in self.arena.devices if d not in exploded_cars]

        if self.pending_strikes:
            remaining_strikes = []
            for st in self.pending_strikes:
                st["delay"] -= 1
                if st["delay"] <= 0:
                    owner = self.fighter_by_id.get(st["owner_id"])
                    if st.get("owner_id") == "BOSS":
                        self._emit_vfx({"kind": "BEAM_STRIKE", "subtype": "boss_strike", "x": st["x"], "y": st["y"], "z": 0, "r": st["r"], "color": "#a855f7", "ttl": 16, "max_ttl": 16})
                        self._emit_vfx({"kind": "EXPLOSION", "x": st["x"], "y": st["y"], "z": 0, "r": st["r"], "color": "#facc15", "ttl": 16, "max_ttl": 16})
                        for other in self.fighters:
                            if other.form == FormState.ELIMINATED:
                                continue
                            if math.hypot(other.x - st["x"], other.y - st["y"]) <= st["r"]:
                                self._apply_damage(other, st["damage"], None, st["element"], push_force=4.5, src_x=st["x"], src_y=st["y"])
                                self._apply_status(other, StatusType.PARALYZE, 24)
                    elif st.get("owner_id") == "ELITE":
                        e_elem = st.get("element", Element.FIRE)
                        e_col = st.get("color", "#f97316")
                        self._emit_vfx({"kind": "SLAM", "x": st["x"], "y": st["y"], "tx": st["x"], "ty": st["y"], "z": 0, "r": st["r"], "element": e_elem.value, "ttl": 12, "max_ttl": 12})
                        self._emit_vfx({"kind": "EXPLOSION", "x": st["x"], "y": st["y"], "z": 0, "r": st["r"], "color": e_col, "ttl": 14, "max_ttl": 14})
                        for other in self.fighters:
                            if other.form == FormState.ELIMINATED or other.z_layer != ZLayer.GROUND:
                                continue
                            if math.hypot(other.x - st["x"], other.y - st["y"]) <= st["r"]:
                                self._apply_damage(other, st["damage"], None, e_elem, push_force=5.2, src_x=st["x"], src_y=st["y"])
                                if e_elem == Element.ELECTRIC:
                                    self._apply_status(other, StatusType.PARALYZE, 20)
                                elif e_elem == Element.ICE:
                                    self._add_freeze_progress(other, 25.0)
                                elif e_elem == Element.WATER:
                                    self._apply_status(other, StatusType.WET, 60)
                                elif e_elem == Element.FIRE:
                                    self._apply_status(other, StatusType.BURN, 60)
                    elif owner and owner.form == FormState.TRANSFORMED:
                        if st.get("kind") == "DANCE_SLASH":
                            # 指定圓圈多段亂舞斬擊（含必殺一刀低血斬殺）
                            owner.attack_anim_ticks = 6
                            owner.attack_anim_max = 6
                            owner.attack_anim_style = "SLASH"
                            owner.attack_combo_step = 1 - owner.attack_combo_step
                            ang = (self.tick * 1.3) % (math.pi * 2)
                            self._emit_vfx({
                                "kind": "SLASH",
                                "finisher_id": "sacred_dance",
                                "x": st["x"] - math.cos(ang) * 1.8,
                                "y": st["y"] - math.sin(ang) * 1.8,
                                "tx": st["x"] + math.cos(ang) * 2.2,
                                "ty": st["y"] + math.sin(ang) * 2.2,
                                "z": int(owner.z_layer),
                                "r": st["r"],
                                "element": st["element"].value,
                                "ttl": 7,
                                "max_ttl": 7,
                            })
                            self._aoe_hit(
                                owner, st["x"], st["y"], st["r"], st["damage"], st["element"],
                                push_force=st["push"], is_3d=False, ignores_defense=st.get("ignores_defense", True),
                                force_destroy_obstacles=st.get("destruct", False),
                            )
                        elif st.get("kind") == "DROP_SLAM":
                            self._land_fighter_to_ground(owner, allow_roof=False)
                            self._displace_fighter(owner, (st["x"] - owner.x) * 0.65, (st["y"] - owner.y) * 0.65, ignore_low=True, slide=True)
                            self._emit_vfx({
                                "kind": "SLAM",
                                "finisher_id": st.get("finisher_id", "fantasy_drop"),
                                "x": st["x"],
                                "y": st["y"],
                                "tx": st["x"],
                                "ty": st["y"],
                                "z": 0,
                                "r": st["r"],
                                "element": st["element"].value,
                                "ttl": 16,
                                "max_ttl": 16,
                            })
                            self._aoe_hit(
                                owner, st["x"], st["y"], st["r"], st["damage"], st["element"],
                                push_force=st["push"], is_3d=True, ignores_defense=st["ignores_defense"],
                                force_destroy_obstacles=st["destruct"],
                            )
                            self.add_event("FINISHER", f"{owner.name} 的「{st['label']}」墜地重擊！", st["x"], st["y"], "#f97316")
                        elif st.get("kind") == "VENOM_BOMB":
                            self._add_dynamic_terrain("POISON_CLOUD", st["x"], st["y"], st["r"], ttl_ticks=120, owner_id=owner.id if owner else "")
                            self._emit_vfx({
                                "kind": "RING",
                                "x": st["x"],
                                "y": st["y"],
                                "z": 0,
                                "r": st["r"],
                                "element": "NONE",
                                "finisher_id": "venom_throw",
                                "color": "#a855f7",
                                "ttl": 14,
                                "max_ttl": 14,
                            })
                            self._aoe_hit(
                                owner, st["x"], st["y"], st["r"], st["damage"], st["element"],
                                push_force=st["push"], is_3d=True, status=st.get("status"), status_dur=st.get("status_dur", 60),
                            )
                            self.add_event("FINISHER", f"{owner.name} 的「{st['label']}」毒彈爆開！", st["x"], st["y"], "#a855f7")
                        else:
                            self._emit_vfx({
                                "kind": "BEAM_STRIKE",
                                "finisher_id": "divine_judgment",
                                "x": st["x"],
                                "y": st["y"],
                                "z": 0,
                                "r": st["r"],
                                "color": "#facc15",
                                "ttl": 16,
                                "max_ttl": 16,
                            })
                            self._aoe_hit(
                                owner,
                                st["x"],
                                st["y"],
                                st["r"],
                                st["damage"],
                                st["element"],
                                push_force=st["push"],
                                is_3d=True,
                                ignores_defense=st["ignores_defense"],
                                force_destroy_obstacles=st["destruct"],
                            )
                            self.add_event("FINISHER", f"{owner.name} 的「{st['label']}」降下命中！", st["x"], st["y"], "#facc15")
                else:
                    remaining_strikes.append(st)
            self.pending_strikes = remaining_strikes

    def _update_boss_and_airdrops(self) -> None:
        if not self.boss_spawned and self.tick >= self.boss_spawn_tick:
            self.boss_spawned = True
            cx, cy = self.arena.cell_center(2, 2)
            boss_coins = 180 if self.schedule_mode == "STANDARD" else 80
            boss_hp = 360.0 if self.schedule_mode == "STANDARD" else 180.0
            self.arena.monsters.append(
                Monster(id="boss_center", is_boss=True, kind="BOSS", element=Element.ELECTRIC, x=cx, y=cy, hp=boss_hp, max_hp=boss_hp, atk=22.0, reward_coins=boss_coins, home_x=cx, home_y=cy, spawn_anim_ticks=24)
            )
            self._emit_vfx({"kind": "TRANSFORM_BURST", "subtype": "boss_spawn", "x": cx, "y": cy, "z": 0, "r": 5.5, "color": "#a855f7", "ttl": 20, "max_ttl": 20})
            self.add_event("BOSS_SPAWN", "中央廣場 Boss 現身！（整局僅刷一次）", cx, cy, "#a855f7")

        if self.tick >= self.next_airdrop_tick:
            self.next_airdrop_tick += self.airdrop_interval_ticks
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
        if len(self.airdrops) > 12:
            self.airdrops = [a for a in self.airdrops if not a.landed] + [a for a in self.airdrops if a.landed][-6:]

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
    def _is_point_visible_to(
        self,
        viewer: Fighter,
        tx: float,
        ty: float,
        check_los: bool = True,
        vis_r: float | None = None,
        xray_r: float | None = None,
    ) -> bool:
        vr = self._vision_radius(viewer) if vis_r is None else vis_r
        dx = tx - viewer.x
        dy = ty - viewer.y
        eff_vr = self._directional_vision(viewer, dx, dy, vr)
        d2 = dx * dx + dy * dy
        if d2 > eff_vr * eff_vr:
            return False
        if not check_los:
            return True
        xr = self._has_xray(viewer) if xray_r is None else xray_r
        d = math.sqrt(d2)
        if d <= xr:
            return True
        if self._line_blocked_by_obstacle(viewer.x, viewer.y, tx, ty, high_only=True):
            return False
        if self._line_blocked_by_steam(viewer.x, viewer.y, tx, ty):
            return False
        return True

    def get_render_snapshot(self, viewer_id: str | None = None) -> dict[str, Any]:
        viewer = self.fighter_by_id.get(viewer_id) if viewer_id else None
        if viewer is not None and viewer.form == FormState.ELIMINATED:
            viewer = None

        fog_of_war = None
        vis_r = 0.0
        xray_r = 0.0
        if viewer is not None:
            vis_r = self._vision_radius(viewer)
            xray_r = self._has_xray(viewer)
            fog_of_war = {
                "enabled": True,
                "viewer_id": viewer.id,
                "x": round(viewer.x, 2),
                "y": round(viewer.y, 2),
                "facing_x": round(viewer.facing_x, 3),
                "facing_y": round(viewer.facing_y, 3),
                "rear_vision_ratio": REAR_VISION_RATIO,
                "z_layer": int(viewer.z_layer),
                "vision_radius": round(vis_r, 1),
                "xray_radius": round(xray_r, 1),
            }

        fighters_payload = []
        for f in self.fighters:
            visible = True
            if viewer is not None and f.id != viewer.id and f.form != FormState.ELIMINATED:
                dx = f.x - viewer.x
                dy = f.y - viewer.y
                d = math.hypot(dx, dy)
                eff_vr = self._directional_vision(viewer, dx, dy, vis_r)
                if d > eff_vr:
                    visible = False
                elif self._is_stealthed(f) and d > xray_r and (f.stealth_ticks > 0 or d > 8.0):
                    visible = False
                elif d > xray_r and (
                    self._line_blocked_by_obstacle(viewer.x, viewer.y, f.x, f.y, high_only=True)
                    or self._line_blocked_by_steam(viewer.x, viewer.y, f.x, f.y)
                ):
                    visible = False

            if not visible:
                fighters_payload.append({
                    "id": f.id,
                    "name": f.name,
                    "is_human": f.is_human_controlled,
                    "visible": False,
                    "form": f.form.value,
                    "kills": f.kills,
                    "x": 0.0,
                    "y": 0.0,
                    "z_layer": 0,
                    "facing_x": 1.0,
                    "facing_y": 0.0,
                    "energy": 0.0,
                    "max_energy": f.max_energy,
                    "low_energy_fx": False,
                    "invuln": False,
                    "defending": False,
                    "stealthed": False,
                    "switching": False,
                    "casting": False,
                    "attack_anim_ticks": 0,
                    "attack_anim_style": "SLASH",
                    "attack_mode": "BASIC",
                    "move_speed": 0.0,
                    "finisher_slots_energy": 0.0,
                    "coins": 0,
                    "power": "???",
                    "power_id": "",
                    "power_level": 0,
                    "special_form_unlocked": False,
                    "special_form": False,
                    "armor_slots": 0,
                    "finisher_slots": 0,
                    "armors": [],
                    "armor_ids": [],
                    "finishers": [],
                    "finisher_ids": [],
                    "bag_armors": [],
                    "bag_finishers": [],
                    "bag_powers": [],
                    "near_vm": False,
                    "last_decision": "",
                    "statuses": [],
                })
                continue

            if f.z_layer == ZLayer.AIR and f.z_air_timer > 0 and f.z_air_max > 0:
                prog = max(0.0, min(1.0, 1.0 - (f.z_air_timer / f.z_air_max)))
                if f.z_mobility_kind == "FALL":
                    air_h = max(0.0, f.fall_start_elev * (1.0 - prog * prog))
                elif f.z_mobility_kind == "JUMP":
                    air_h = 3.4 * math.sin(math.pi * prog)
                else:
                    ramp = min(1.0, prog / 0.18, (1.0 - prog) / 0.18) if prog > 0.0 else 0.25
                    air_h = 4.4 * max(0.2, ramp)
                elev = max(f.standing_elev, air_h)
            else:
                elev = f.standing_elev
            weapon_id = self._primary_weapon_armor(f) or ""
            fighters_payload.append({
                "id": f.id,
                "name": f.name,
                "is_human": f.is_human_controlled,
                "visible": True,
                "x": round(f.x, 2),
                "y": round(f.y, 2),
                "z_layer": int(f.z_layer),
                "z_air_timer": f.z_air_timer,
                "z_air_max": f.z_air_max,
                "z_mobility_kind": f.z_mobility_kind,
                "elev": round(elev, 2),
                "standing_elev": round(f.standing_elev, 2),
                "fall_start_elev": round(f.fall_start_elev, 2),
                "vx": round(f.vx, 2),
                "vy": round(f.vy, 2),
                "facing_x": round(f.facing_x, 2),
                "facing_y": round(f.facing_y, 2),
                "form": f.form.value,
                "energy": round(f.energy, 1),
                "max_energy": f.max_energy,
                "low_energy_fx": f.is_low_energy_fx and f.driver.equipped_power != "invisible",
                "invuln": f.invuln_ticks > 0,
                "defending": f.defend_ticks > 0,
                "overdrive": f.overdrive_ticks > 0,
                "stealthed": self._is_stealthed(f),
                "stealth_ticks": f.stealth_ticks,
                "switching": f.switching_ticks > 0,
                "casting": f.casting_ticks > 0,
                "casting_ticks": f.casting_ticks,
                "casting_max": f.casting_max,
                "switching_ticks": f.switching_ticks,
                "switching_max": f.switching_max,
                "attack_anim_ticks": f.attack_anim_ticks,
                "attack_anim_max": f.attack_anim_max,
                "attack_anim_style": f.attack_anim_style,
                "attack_combo_step": f.attack_combo_step,
                "weapon_id": weapon_id,
                "active_range": round(self._current_active_range(f), 2),
                "dash_anim_ticks": f.dash_anim_ticks,
                "dash_kind": f.dash_kind,
                "dash_from_x": round(f.dash_from_x, 2),
                "dash_from_y": round(f.dash_from_y, 2),
                "hit_react_ticks": f.hit_react_ticks,
                "hit_dir_x": round(f.hit_dir_x, 2),
                "hit_dir_y": round(f.hit_dir_y, 2),
                "transform_anim_ticks": f.transform_anim_ticks,
                "attack_mode": f.attack_mode.value,
                "pending_finisher_id": f.pending_finisher_id,
                "pending_finisher_ticks": f.pending_finisher_ticks,
                "pending_finisher_max": f.pending_finisher_max,
                "move_speed": round(self._compute_move_speed(f) * TICK_RATE, 1),
                "xray_radius": round(self._has_xray(f), 1),
                "finisher_slots_energy": round(f.finisher_slots_energy, 2),
                "max_finisher_slots_energy": f.max_finisher_slots_energy,
                "coins": f.coins,
                "shop_costs": self._shop_costs_for(f),
                "power": POWER_POOL[f.driver.equipped_power].name,
                "power_id": f.driver.equipped_power,
                "power_level": f.driver.power_level,
                "special_form_unlocked": f.driver.special_form_unlocked,
                "special_form": f.driver.special_form_active,
                "armor_slots": f.driver.armor_slots,
                "finisher_slots": f.driver.finisher_slots,
                "armors": [ARMOR_POOL[a].name for a in f.driver.equipped_armors if a in ARMOR_POOL],
                "armor_ids": list(f.driver.equipped_armors),
                "armor_combos": self._armor_combo_names(f),
                "finishers": [FINISHER_POOL[x].name for x in f.driver.equipped_finishers if x in FINISHER_POOL],
                "finisher_ids": list(f.driver.equipped_finishers),
                "bag_armors": [{"id": a, "name": ARMOR_POOL[a].name} for a in f.bag_armors if a in ARMOR_POOL],
                "bag_finishers": [{"id": x, "name": FINISHER_POOL[x].name} for x in f.bag_finishers if x in FINISHER_POOL],
                "bag_powers": [{"id": p, "name": POWER_POOL[p].name} for p in f.bag_powers if p in POWER_POOL],
                "near_vm": any(math.hypot(vm.x - f.x, vm.y - f.y) <= 4.5 for vm in self.arena.vending_machines),
                "has_z_mobility": self._has_z_mobility(f),
                "power_active_name": POWER_POOL[f.driver.equipped_power].active_name,
                "has_armor_special": any(
                    ARMOR_POOL[a].has_armor_finisher or ARMOR_POOL[a].special_slot_cost > 0
                    for a in f.driver.equipped_armors if a in ARMOR_POOL
                ),
                "cooldowns": {
                    "attack": f.attack_cd,
                    "dodge": f.dodge_cd,
                    "power_active": f.power_active_cd,
                    "finisher": f.finisher_cd,
                    "armor_special": f.armor_special_cd,
                    "detransform": f.detransform_cd,
                },
                "last_decision": f.last_decision,
                "statuses": [s.value for s in f.statuses.keys()],
                "kills": f.kills,
            })

        if self._static_snap_obs_ver != self._obs_version:
            self._static_snap_obs = [
                {
                    "id": o.id,
                    "kind": o.kind,
                    "x": o.x,
                    "y": o.y,
                    "w": o.width,
                    "d": o.height,
                    "h": o.elev_h,
                    "is_high": o.is_high,
                    "destructible": o.destructible,
                    "hp": round(o.hp, 1),
                }
                for o in self.arena.obstacles
            ]
            self._static_snap_obs_ver = self._obs_version

        return {
            "tick": self.tick,
            "schedule_mode": self.schedule_mode,
            "finished": self.is_finished(),
            "winner_id": self.winner_id,
            "time_freeze_ticks": self.time_freeze_ticks,
            "map_size": MAP_SIZE,
            "cell_size": CELL_SIZE,
            "grid_status": [list(row) for row in self.arena.grid_status],
            "grid_countdown": [list(row) for row in self.arena.grid_countdown],
            "zone_layout": ZONE_LAYOUT,
            "fog_of_war": fog_of_war,
            "vfx": [
                dict(v) for v in self.vfx_queue
                if viewer is None or self._is_point_visible_to(viewer, v.get("x", 0.0), v.get("y", 0.0), check_los=False, vis_r=vis_r, xray_r=xray_r)
            ],
            "fighters": fighters_payload,
            "obstacles": self._static_snap_obs,
            "devices": [
                {"id": d.id, "kind": d.kind, "x": d.x, "y": d.y, "triggered": d.triggered}
                for d in self.arena.devices
            ],
            "terrains": [
                {"id": t.id, "kind": t.kind, "x": t.x, "y": t.y, "r": t.radius}
                for t in self.arena.terrains
            ],
            "vending_machines": self._known_vms_cache,
            "monsters": [
                {
                    "id": m.id, "kind": m.kind, "element": m.element.value, "is_boss": m.is_boss, "is_elite": m.is_elite,
                    "x": round(m.x, 2), "y": round(m.y, 2), "hp": round(m.hp, 1), "max_hp": m.max_hp,
                    "facing_x": round(m.facing_x, 2), "facing_y": round(m.facing_y, 2),
                    "attack_anim_ticks": m.attack_anim_ticks, "attack_anim_max": m.attack_anim_max,
                    "spawn_anim_ticks": m.spawn_anim_ticks, "spawn_anim_max": m.spawn_anim_max,
                    "statuses": [s.value for s in m.statuses.keys()],
                    "ai_state": m.ai_state,
                }
                for m in self.arena.monsters
                if m.hp > 0 and (viewer is None or self._is_point_visible_to(viewer, m.x, m.y, check_los=True, vis_r=vis_r, xray_r=xray_r))
            ],
            "drops": [
                {"id": d.id, "kind": d.kind, "item_id": d.item_id, "x": d.x, "y": d.y}
                for d in self.loot_drops
                if viewer is None or self._is_point_visible_to(viewer, d.x, d.y, check_los=True, vis_r=vis_r, xray_r=xray_r)
            ],
            "airdrops": [
                {"id": a.id, "x": a.x, "y": a.y, "eta": a.eta_ticks, "landed": a.landed}
                for a in self.airdrops
            ],
            "projectiles": [
                {
                    "id": p.id, "x": p.x, "y": p.y, "z": int(p.z_layer),
                    "vx": round(p.vx, 2), "vy": round(p.vy, 2),
                    "element": p.element.value, "style": p.style, "r": p.radius,
                }
                for p in self.projectiles
                if viewer is None or self._is_point_visible_to(viewer, p.x, p.y, check_los=True, vis_r=vis_r, xray_r=xray_r)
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
