from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ZLayer(int, Enum):
    GROUND = 0
    AIR = 1


class FormState(str, Enum):
    TRANSFORMED = "TRANSFORMED"
    HUMAN = "HUMAN"
    ELIMINATED = "ELIMINATED"


class Element(str, Enum):
    NONE = "NONE"
    FIRE = "FIRE"
    WATER = "WATER"
    ELECTRIC = "ELECTRIC"
    WIND = "WIND"
    ICE = "ICE"


class StatusType(str, Enum):
    WET = "WET"            # 潮濕：強化電傳導與麻痺
    BURN = "BURN"          # 灼燒：持續扣能 + 降防
    PARALYZE = "PARALYZE"  # 麻痺：定身 / 中斷動作
    POISON = "POISON"      # 中毒：緩速 + 延長冷卻
    FREEZE = "FREEZE"      # 凍結：無法移動 + 碎冰額外扣能
    SLEEP = "SLEEP"        # 睡眠：失去行動能力，受擊驚醒首擊加傷
    STUN = "STUN"          # 暈眩：切換被打斷或撞牆暈眩


class AttackMode(str, Enum):
    BASIC = "BASIC"
    ARMOR = "ARMOR"
    POWER = "POWER"


class ActionType(str, Enum):
    NONE = "NONE"
    ATTACK = "ATTACK"
    DODGE = "DODGE"
    DEFEND = "DEFEND"
    Z_MOBILITY = "Z_MOBILITY"
    POWER_ACTIVE = "POWER_ACTIVE"
    FINISHER = "FINISHER"
    ARMOR_SPECIAL = "ARMOR_SPECIAL"
    SWAP_ARMOR = "SWAP_ARMOR"
    SWAP_FINISHER = "SWAP_FINISHER"
    SWAP_POWER = "SWAP_POWER"
    SWITCH_ATTACK_MODE = "SWITCH_ATTACK_MODE"
    TRANSFORM = "TRANSFORM"
    DETRANSFORM = "DETRANSFORM"
    ACTIVATE_SPECIAL_FORM = "ACTIVATE_SPECIAL_FORM"
    INTERACT = "INTERACT"


@dataclass(frozen=True)
class PowerDef:
    id: str
    name: str
    theme: str
    tier: int  # 1, 2, 3
    atk_mult: float = 1.0
    def_mult: float = 1.0
    speed_mult: float = 1.0
    drain_mult: float = 1.0
    human_regen_mult: float = 1.0
    push_mult: float = 1.0
    vision_bonus: float = 0.0
    xray_radius: float = 0.0
    dodge_cd_mult: float = 1.0
    has_special_attack: bool = False
    special_attack_range: float = 0.0
    special_attack_damage: float = 0.0
    special_attack_element: Element = Element.NONE
    special_attack_3d: bool = False
    active_name: str = ""
    active_cooldown: int = 80
    cooldown_mult: float = 1.0
    status_dur_mult: float = 1.0
    pickup_radius_bonus: float = 0.0
    melee_range_bonus: float = 0.0
    melee_range_mult: float = 1.0
    inflict_status_dur_mult: float = 1.0
    knockback_resist: float = 0.0
    stealth_in_grass: bool = False
    grants_z_mobility: bool = False
    special_form_drain_mult: float = 2.5
    special_form_power_mult: float = 1.45
    active_range: float = 7.0
    active_aoe_radius: float = 0.0
    active_self_centered: bool = False
    active_instant: bool = False
    flyer_mobility: bool = False
    fly_duration: int = 38
    fly_takeoff_element: Element = Element.WIND
    air_speed_mult: float = 1.20
    wet_drain_mult: float = 1.0
    wet_speed_mult: float = 1.0
    stealth_speed_mult: float = 1.0
    dodge_invuln_ticks: int = 7
    finisher_regen_per_tick: float = 0.0008
    records_history: bool = False
    special_vision_mult: float = 1.0
    special_air_xray: bool = False
    hide_low_energy_fx: bool = False
    special_immune_statuses: tuple[StatusType, ...] = ()
    equip_random_enchant: bool = False
    enchant_element: Element = Element.NONE
    wake_crit_mult: float = 1.6
    special_shatter_mult: float = 1.45
    special_ignores_defense: bool = False
    vs_defend_dmg_mult: float = 1.0
    special_defend_reflect_push: float = 0.0
    passive_shock_paralyze: bool = False
    special_attack_poison_sleep: bool = False
    knockback_immune: bool = False
    wall_slam_damage: float = 4.0
    revert_reset_cds: bool = False
    revert_keep_energy: float = 0.0
    special_kill_energy_gain: float = 0.0
    special_kill_slot_gain: float = 0.0
    special_monster_kill_energy: float = 0.0


@dataclass(frozen=True)
class ArmorDef:
    id: str
    name: str
    category: str  # WEAPON, MOBILITY, SPECIAL, HIGH
    tier: int
    changes_basic_attack: bool = False
    attack_range: float = 2.6
    attack_damage: float = 9.0
    attack_cooldown: int = 10
    attack_element: Element = Element.NONE
    is_3d_ranged: bool = False
    push_force: float = 1.5
    sleep_build: float = 0.0
    poison_build: float = 0.0
    atk_bonus: float = 0.0
    def_bonus: float = 0.0
    speed_bonus: float = 0.0
    grants_z_mobility: bool = False
    projectile_immune: bool = False
    grants_xray: bool = False
    vision_bonus: float = 0.0
    auto_cleanse_cost: float = 0.0
    destruct_mult: float = 1.0
    pull_z_down: bool = False
    special_slot_cost: float = 0.0
    special_cooldown: int = 60
    special_range: float = 6.0
    special_aoe_radius: float = 0.0
    special_self_centered: bool = False
    special_instant: bool = False
    flyer_mobility: bool = False
    has_armor_finisher: bool = False
    armor_finisher_cost: float = 1.0
    attack_style: str = "SLASH"  # SLASH, THRUST, WHIP, SLAM, STAB, SHOOT, ARROW, SPREAD, FLAME, WAVE, CANNON
    proj_speed: float = 1.6
    proj_radius: float = 0.6
    spread_count: int = 1


@dataclass(frozen=True)
class FinisherDef:
    id: str
    name: str
    category: str
    is_enchant: bool = False
    is_high_tier: bool = False
    slot_cost: float = 1.0
    cooldown: int = 60
    damage: float = 26.0
    range_radius: float = 4.5
    element: Element = Element.NONE
    applies_status: StatusType | None = None
    status_duration: int = 40
    push_force: float = 3.0
    is_3d: bool = False
    jumps_z: bool = False
    ignores_defense: bool = False
    destruct_obstacles: bool = False
    dash_distance: float = 0.0
    freeze_time_ticks: int = 0
    aim_range: float = 0.0
    self_centered: bool = False
    prep_ticks: int = 60
    prep_pose: str = ""
    prep_xray: bool = False
    prep_jump_air: bool = False
    prep_color: str = "#f43f5e"
    enchant_profile: tuple[float, float, float, int, float] = (1.55, 1.5, 2.2, 2, 1.0)
    inherits_fighter_element: bool = False
    vfx_color: str = ""


@dataclass
class Driver:
    power_slots: int = 1
    armor_slots: int = 1
    finisher_slots: int = 1
    equipped_power: str = "fire_bird"
    power_level: int = 1
    max_power_level: int = 3
    special_form_unlocked: bool = False
    special_form_active: bool = False
    equipped_armors: list[str] = field(default_factory=list)
    equipped_finishers: list[str] = field(default_factory=list)


@dataclass
class GlideState:
    """通用持續型滑行／衝浪／潛行／衝鋒移動狀態（供武裝、Power、必殺共用，零特判）。"""
    ticks: int
    speed_bonus: float = 0.5
    ignore_low: bool = False
    auto_forward: bool = False
    cancel_on_attack: bool = False
    clears_untargetable: bool = False
    pause_cd_attr: str = ""
    element: Element = Element.NONE
    color: str = "#38bdf8"
    trail_terrain: str = ""
    trail_terrain_r: float = 3.2
    tick_interval: int = 5
    contact_dmg: float = 0.0
    contact_radius: float = 3.4
    contact_push: float = 2.5
    contact_status: StatusType | None = None
    contact_status_dur: int = 0
    contact_destruct: float = 1.0
    contact_force_destroy: bool = False
    end_dmg: float = 0.0
    end_radius: float = 3.8
    end_push: float = 2.5
    end_status: StatusType | None = None
    end_status_dur: int = 0
    end_destruct: float = 1.5
    end_force_destroy: bool = False
    end_label: str = ""
    anim_style: str = "SLASH"
    glide_style: str = "SURF"  # BURROW, SURF, SPIN, CHARGE
    elapsed: int = 0


@dataclass
class Fighter:
    id: str
    name: str
    is_human_controlled: bool = False
    x: float = 60.0
    y: float = 60.0
    z_layer: ZLayer = ZLayer.GROUND
    z_air_timer: int = 0
    z_air_max: int = 0
    z_mobility_kind: str = "JUMP"
    z_mobility_cd: int = 0
    standing_elev: float = 0.0
    fall_start_elev: float = 0.0
    facing_x: float = 1.0
    facing_y: float = 0.0
    vx: float = 0.0
    vy: float = 0.0

    form: FormState = FormState.TRANSFORMED
    energy: float = 100.0
    max_energy: float = 100.0
    finisher_slots_energy: float = 2.0
    max_finisher_slots_energy: float = 2.0
    coins: int = 20

    driver: Driver = field(default_factory=Driver)
    bag_powers: list[str] = field(default_factory=list)
    bag_armors: list[str] = field(default_factory=list)
    bag_finishers: list[str] = field(default_factory=list)
    has_final_enhancer: bool = False

    attack_mode: AttackMode = AttackMode.ARMOR
    enchant_charges: int = 0
    enchant_element: Element = Element.NONE
    enchant_source_id: str = ""
    enchant_status: StatusType | None = None
    enchant_status_dur: int = 0
    invuln_ticks: int = 0
    untargetable_ticks: int = 0
    glide: GlideState | None = None
    defend_ticks: int = 0
    stealth_ticks: int = 0
    super_armor_ticks: int = 0
    overdrive_ticks: int = 0
    crit_next_hit: bool = False
    dodge_cd: int = 0
    attack_cd: int = 0
    power_active_cd: int = 0
    finisher_cd: int = 0
    armor_special_cd: int = 0
    history_ring: list[tuple[float, float, float]] = field(default_factory=list)

    switching_ticks: int = 0
    switching_max: int = 0
    pending_switch_action: dict[str, Any] | None = None
    casting_ticks: int = 0
    casting_max: int = 0
    pending_cast_action: dict[str, Any] | None = None
    detransform_cd: int = 0
    attack_anim_ticks: int = 0
    attack_anim_max: int = 12
    attack_anim_style: str = "SLASH"
    attack_anim_range: float = 2.5
    attack_combo_step: int = 0
    dash_anim_ticks: int = 0
    dash_kind: str = "DASH"
    dash_from_x: float = 0.0
    dash_from_y: float = 0.0
    hit_react_ticks: int = 0
    hit_dir_x: float = 0.0
    hit_dir_y: float = 0.0
    transform_anim_ticks: int = 0
    xray_boost_ticks: int = 0
    pending_finisher_id: str | None = None
    pending_finisher_ticks: int = 0
    pending_finisher_max: int = 0
    pending_finisher_slot: int = 0
    action_timestamps: list[int] = field(default_factory=list)
    apm_throttled_count: int = 0
    last_decision: str = ""

    statuses: dict[StatusType, int] = field(default_factory=dict)
    sleep_progress: float = 0.0
    freeze_progress: float = 0.0
    freeze_immune_ticks: int = 0
    paralyze_immune_ticks: int = 0
    kills: int = 0
    damage_dealt: float = 0.0
    survived_ticks: int = 0
    elimination_order: int = 0
    action_counts: dict[str, int] = field(default_factory=dict)
    stuck_move_ticks: int = 0
    hits_landed: int = 0

    @property
    def is_low_energy_fx(self) -> bool:
        return self.form == FormState.TRANSFORMED and (self.energy / self.max_energy) <= 0.25


@dataclass(frozen=True)
class ObstacleDef:
    kind: str
    name: str
    standable: bool = True
    blocks_air: bool = False  # True 如 TREE，空中也不得穿越
    is_ramp: bool = False
    is_bridge: bool = False
    default_is_high: bool = True
    default_destructible: bool = False
    default_hp: float = 100.0
    default_elev_h: float = 2.0


@dataclass(frozen=True)
class TerrainDef:
    kind: str
    name: str
    stealth: bool = False
    slippery: bool = False
    blocks_los: bool = False
    dot_damage: float = 0.0
    applies_status: StatusType | None = None
    status_duration: int = 0
    freeze_rate: float = 0.0
    default_ttl: int = 120


@dataclass(frozen=True)
class DeviceDef:
    kind: str
    name: str
    default_radius: float = 1.8
    reusable: bool = False
    cooldown_ticks: int = 0
    trigger_on_step: bool = False
    trigger_on_hit: bool = False
    trigger_elements: tuple[Element, ...] = ()
    destructible_hp: float = 0.0
    description: str = ""


@dataclass
class Obstacle:
    id: str
    x: float
    y: float
    width: float
    height: float
    is_high: bool  # True = 高掩體, False = 矮掩體
    destructible: bool = False
    hp: float = 100.0
    kind: str = "CRATE"  # 見 engine.world_objects.OBSTACLE_DEFS
    elev_h: float = 2.0  # 實際 3D 頂面高度（供斜坡/跳躍/飛行登頂與前端建模對齊）
    base_elev: float = 0.0  # 底部高度（>0 表示高架天橋等下方可穿行結構）
    ramp_dir: str = ""  # "", "N", "S", "E", "W"（往該方向從 base_elev 平滑上升到 elev_h）
    style: str = ""  # 可選視覺風格標籤（如 NEON_TOWER / CONTAINER / PINE / PLAZA_DAIS）
    rot: int = 0  # 朝向角度（0 / 90 / 180 / 270）
    max_hp: float = 100.0

    def __post_init__(self) -> None:
        if self.max_hp < self.hp:
            self.max_hp = self.hp


@dataclass
class Device:
    id: str
    kind: str  # 見 engine.world_objects.DEVICE_DEFS
    x: float
    y: float
    radius: float = 1.6
    triggered: bool = False
    fuse_ticks: int = 0
    linked_ids: list[str] = field(default_factory=list)
    cooldown_ticks: int = 0
    hp: float = 0.0
    elev_h: float = 0.0
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class TerrainPatch:
    id: str
    kind: str  # "GRASS", "WATER", "FIRE", "ICE", "STEAM", "POISON_CLOUD"
    x: float
    y: float
    radius: float
    ttl_ticks: int = -1  # -1 = 永久
    owner_id: str = ""


@dataclass
class VendingMachine:
    id: str
    x: float
    y: float
    grid_pair: str
    cooldown_ticks: int = 0


@dataclass
class Monster:
    id: str
    is_boss: bool
    x: float
    y: float
    hp: float
    max_hp: float
    atk: float
    reward_coins: int
    respawn_ticks: int = 0
    is_elite: bool = False
    home_x: float = 0.0
    home_y: float = 0.0
    facing_x: float = 1.0
    facing_y: float = 0.0
    attack_cd: int = 0
    skill_cd: int = 40
    attack_anim_ticks: int = 0
    attack_anim_max: int = 14
    ai_state: str = "PATROL"
    kind: str = "NORMAL"  # "BOSS", "ELITE", "ELEMENTAL", "RANGED", "CHARGER", "NORMAL"
    element: Element = Element.NONE
    statuses: dict[StatusType, int] = field(default_factory=dict)
    sleep_progress: float = 0.0
    freeze_progress: float = 0.0
    freeze_immune_ticks: int = 0
    paralyze_immune_ticks: int = 0
    spawn_anim_ticks: int = 0
    spawn_anim_max: int = 20
    last_attacker_id: str | None = None
    aggro_ticks: int = 0
    patrol_hash: int = 0


@dataclass
class LootDrop:
    id: str
    kind: str  # "POWER", "ARMOR", "FINISHER", "FINAL_ENHANCER", "COINS"
    item_id: str
    x: float
    y: float
    amount: int = 0


@dataclass
class Airdrop:
    id: str
    x: float
    y: float
    eta_ticks: int
    landed: bool = False
    items: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class Projectile:
    id: str
    owner_id: str
    x: float
    y: float
    z_layer: ZLayer
    vx: float
    vy: float
    is_3d: bool
    damage: float
    element: Element
    push_force: float
    sleep_build: float = 0.0
    poison_build: float = 0.0
    ttl_ticks: int = 30
    radius: float = 0.6
    style: str = "SHOOT"
    destruct_mult: float = 1.0
    elev: float = 0.0
    vz: float = 0.0
    status: StatusType | None = None
    status_dur: int = 0


@dataclass
class BotAction:
    move_x: float = 0.0
    move_y: float = 0.0
    aim_x: float = 1.0
    aim_y: float = 0.0
    action: ActionType = ActionType.NONE
    slot_index: int = 0
    item_id: str = ""
    interact_kind: str = ""  # "DRAW_ITEM", "SELL_EXTRA", "UPGRADE_POWER", "UPGRADE_DRIVER", "PICKUP"
    target_x: float | None = None
    target_y: float | None = None
    reason: str = ""
