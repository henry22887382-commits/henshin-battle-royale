"""世界互動裝置與元素-地形反應的模組化行為註冊表（零 if/elif 鏈）。"""
from __future__ import annotations

import math
from typing import Callable

from engine.models import Device, Element, Fighter, FormState, StatusType, TerrainPatch, ZLayer
from engine.world_objects import DEVICE_DEFS

DeviceTriggerFn = Callable[..., None]
DeviceStepFn = Callable[..., None]
DeviceTickFn = Callable[..., None]
TerrainReactionFn = Callable[..., None]

DEVICE_TRIGGER_HANDLERS: dict[str, DeviceTriggerFn] = {}
DEVICE_STEP_HANDLERS: dict[str, DeviceStepFn] = {}
DEVICE_TICK_HANDLERS: dict[str, DeviceTickFn] = {}
TERRAIN_REACTION_HANDLERS: dict[tuple[Element, str], TerrainReactionFn] = {}


def register_device_trigger(*kinds: str):
    def deco(fn: DeviceTriggerFn) -> DeviceTriggerFn:
        for k in kinds:
            DEVICE_TRIGGER_HANDLERS[k] = fn
        return fn
    return deco


def register_device_step(*kinds: str):
    def deco(fn: DeviceStepFn) -> DeviceStepFn:
        for k in kinds:
            DEVICE_STEP_HANDLERS[k] = fn
        return fn
    return deco


def register_device_tick(*kinds: str):
    def deco(fn: DeviceTickFn) -> DeviceTickFn:
        for k in kinds:
            DEVICE_TICK_HANDLERS[k] = fn
        return fn
    return deco


def register_terrain_reaction(element: Element, terrain_kind: str):
    def deco(fn: TerrainReactionFn) -> TerrainReactionFn:
        TERRAIN_REACTION_HANDLERS[(element, terrain_kind)] = fn
        return fn
    return deco


# =========================================================================
# 裝置行為（CAR / HYDRANT / WIRE / JUMP_PAD / FUEL_BARREL / CRYO_TANK / HEAL_BEACON / STEAM_VENT）
# =========================================================================

@register_device_trigger("CAR")
def _trig_car(sim, dev: Device, element: Element, owner_id: str | None) -> None:
    if dev.triggered or element != Element.FIRE:
        return
    dev.triggered = True
    dev.fuse_ticks = 12  # 短引信後爆炸


@register_device_tick("CAR")
def _tick_car(sim, dev: Device) -> None:
    if not dev.triggered or dev.fuse_ticks <= 0:
        return
    dev.fuse_ticks -= 1
    if dev.fuse_ticks % 4 == 0:
        sim._emit_vfx({
            "kind": "WARNING_RING", "x": dev.x, "y": dev.y, "z": 0, "r": 6.0,
            "color": "#ef4444", "label": "🔥 汽車即將爆炸!", "ttl": 5, "max_ttl": 5,
        })
    if dev.fuse_ticks == 0:
        sim._explode_device(dev, radius=6.2, damage=36.0, element=Element.FIRE, push=6.5, label="汽車爆炸", color="#f97316")


@register_device_trigger("HYDRANT")
def _trig_hydrant(sim, dev: Device, element: Element, owner_id: str | None) -> None:
    if dev.triggered:
        return
    dev.triggered = True
    sim._add_dynamic_terrain("WATER", dev.x, dev.y, 4.8, ttl_ticks=180, owner_id=owner_id or "")
    sim._emit_vfx({
        "kind": "ELEM_REACTION", "reaction": "HYDRANT_BURST",
        "x": dev.x, "y": dev.y, "z": 0, "r": 4.8, "ttl": 16, "max_ttl": 16,
    })
    sim.add_event("DEVICE", "消防栓破裂噴出大片水窪！", dev.x, dev.y, "#38bdf8")


@register_device_trigger("WIRE")
def _trig_wire(sim, dev: Device, element: Element, owner_id: str | None) -> None:
    if element != Element.ELECTRIC or dev.cooldown_ticks > 0:
        return
    d_def = DEVICE_DEFS.get("WIRE")
    dev.cooldown_ticks = d_def.cooldown_ticks if d_def else 25
    sim._conduct_wire(dev, owner_id=owner_id)


@register_device_step("JUMP_PAD")
def _step_jump_pad(sim, dev: Device, f: Fighter) -> None:
    if dev.cooldown_ticks > 0 or f.form != FormState.TRANSFORMED:
        return
    if f.z_layer == ZLayer.AIR and f.z_air_timer > 4:
        return
    d_def = DEVICE_DEFS["JUMP_PAD"]
    dev.cooldown_ticks = d_def.cooldown_ticks
    ox, oy = f.x, f.y
    f.z_layer = ZLayer.AIR
    f.z_air_timer = 26
    f.z_air_max = 26
    f.z_mobility_kind = "JUMP"
    f.fall_start_elev = max(f.standing_elev, 4.8)
    sim._displace_fighter(f, f.facing_x * 6.5, f.facing_y * 6.5, ignore_low=True, slide=True)
    f.dash_anim_ticks, f.dash_kind, f.dash_from_x, f.dash_from_y = 6, "DASH", ox, oy
    sim._emit_vfx({
        "kind": "RING", "x": dev.x, "y": dev.y, "z": 0, "r": 3.4,
        "element": "WIND", "color": "#22d3ee", "ttl": 12, "max_ttl": 12,
    })
    sim._emit_vfx({
        "kind": "DASH_TRAIL", "x": ox, "y": oy, "tx": f.x, "ty": f.y,
        "z": 1, "ttl": 10, "max_ttl": 10,
    })
    sim.add_event("DEVICE", f"{f.name} 踩上彈跳氣墊一躍升空！", dev.x, dev.y, "#22d3ee")


@register_device_trigger("FUEL_BARREL")
def _trig_fuel_barrel(sim, dev: Device, element: Element, owner_id: str | None) -> None:
    if dev.triggered:
        return
    dev.triggered = True
    sim._add_dynamic_terrain("FIRE", dev.x, dev.y, 5.2, ttl_ticks=140, owner_id=owner_id or "")
    sim._explode_device(dev, radius=6.5, damage=30.0, element=Element.FIRE, push=5.5, label="高壓油桶爆炸", color="#fb923c", owner_id=owner_id)


@register_device_trigger("CRYO_TANK")
def _trig_cryo_tank(sim, dev: Device, element: Element, owner_id: str | None) -> None:
    if dev.triggered:
        return
    dev.triggered = True
    sim._add_dynamic_terrain("ICE", dev.x, dev.y, 6.4, ttl_ticks=150, owner_id=owner_id or "")
    sim._emit_vfx({
        "kind": "ELEM_REACTION", "reaction": "FREEZE_FIELD",
        "x": dev.x, "y": dev.y, "z": 0, "r": 6.4, "ttl": 18, "max_ttl": 18,
    })
    attacker = sim._fighter_by_id(owner_id) if owner_id else None
    for f in sim.fighters:
        if f.form == FormState.TRANSFORMED and math.hypot(f.x - dev.x, f.y - dev.y) <= 6.4:
            sim._apply_damage(f, 16.0, attacker, Element.ICE, push_force=2.0, src_x=dev.x, src_y=dev.y)
            sim._add_freeze_progress(f, 65.0, attacker=attacker)
    for m in sim.arena.monsters:
        if m.hp > 0 and math.hypot(m.x - dev.x, m.y - dev.y) <= 6.4:
            sim._damage_monster(m, 22.0, attacker, Element.ICE)
    sim.add_event("DEVICE", "液態氮罐爆裂！大片地面急速凍結", dev.x, dev.y, "#67e8f9")


@register_device_step("HEAL_BEACON")
def _step_heal_beacon(sim, dev: Device, f: Fighter) -> None:
    if dev.cooldown_ticks > 0 or f.form != FormState.TRANSFORMED:
        return
    if f.energy >= f.max_energy - 2.0 and f.finisher_slots_energy >= f.max_finisher_slots_energy - 0.05:
        return
    d_def = DEVICE_DEFS["HEAL_BEACON"]
    dev.cooldown_ticks = d_def.cooldown_ticks
    f.energy = min(f.max_energy, f.energy + 24.0)
    f.finisher_slots_energy = min(f.max_finisher_slots_energy, f.finisher_slots_energy + 0.35)
    sim._emit_vfx({
        "kind": "RING", "x": dev.x, "y": dev.y, "z": int(f.z_layer), "r": 3.2,
        "element": "NONE", "color": "#4ade80", "ttl": 14, "max_ttl": 14,
    })
    sim.add_event("DEVICE", f"{f.name} 奪取能量充能塔（+24 能量 / +0.35 必殺槽）", dev.x, dev.y, "#4ade80")


def _erupt_steam_vent(sim, dev: Device, owner_id: str | None = None) -> None:
    if dev.cooldown_ticks > 0:
        return
    d_def = DEVICE_DEFS["STEAM_VENT"]
    dev.cooldown_ticks = d_def.cooldown_ticks
    sim._add_dynamic_terrain("STEAM", dev.x, dev.y, 7.0, ttl_ticks=110, owner_id=owner_id or "")
    sim._emit_vfx({
        "kind": "ELEM_REACTION", "reaction": "EVAPORATE",
        "x": dev.x, "y": dev.y, "z": 0, "r": 7.0, "ttl": 18, "max_ttl": 18,
    })
    for f in sim.fighters:
        if f.form == FormState.TRANSFORMED and math.hypot(f.x - dev.x, f.y - dev.y) <= 4.2:
            f.z_layer = ZLayer.AIR
            f.z_air_timer = max(f.z_air_timer, 22)
            f.z_air_max = max(f.z_air_max, 22)
            f.z_mobility_kind = "JUMP"
            f.fall_start_elev = max(f.standing_elev, 4.2)
    sim.add_event("DEVICE", "地熱噴口湧出高壓蒸汽柱！遮蔽視線並托升氣流", dev.x, dev.y, "#e2e8f0")


@register_device_step("STEAM_VENT")
def _step_steam_vent(sim, dev: Device, f: Fighter) -> None:
    if f.form != FormState.TRANSFORMED:
        return
    _erupt_steam_vent(sim, dev, owner_id=f.id)


@register_device_trigger("STEAM_VENT")
def _trig_steam_vent(sim, dev: Device, element: Element, owner_id: str | None) -> None:
    if element in (Element.WATER, Element.FIRE):
        _erupt_steam_vent(sim, dev, owner_id=owner_id)


# =========================================================================
# 元素 - 地形反應註冊表
# =========================================================================

@register_terrain_reaction(Element.FIRE, "GRASS")
def _react_fire_grass(sim, ter: TerrainPatch, owner_id: str | None) -> None:
    ter.kind = "FIRE"
    ter.ttl_ticks = 120
    ter.owner_id = owner_id or ""
    sim._ter_version += 1
    sim._emit_vfx({"kind": "ELEM_REACTION", "reaction": "IGNITE", "x": ter.x, "y": ter.y, "z": 0, "r": ter.radius, "ttl": 14, "max_ttl": 14})


@register_terrain_reaction(Element.FIRE, "ICE")
def _react_fire_ice(sim, ter: TerrainPatch, owner_id: str | None) -> None:
    ter.kind = "WATER"
    ter.ttl_ticks = 140
    sim._ter_version += 1
    sim._emit_vfx({"kind": "ELEM_REACTION", "reaction": "EVAPORATE", "x": ter.x, "y": ter.y, "z": 0, "r": ter.radius, "ttl": 12, "max_ttl": 12})


def _react_steam_explosion(sim, ter: TerrainPatch, owner_id: str | None) -> None:
    if ter in sim.arena.terrains:
        sim.arena.terrains.remove(ter)
    steam_r = max(4.5, ter.radius)
    sim.arena.terrains.append(TerrainPatch(sim._next_id("ter"), "STEAM", ter.x, ter.y, steam_r, ttl_ticks=100))
    sim._ter_version += 1
    sim._emit_vfx({"kind": "ELEM_REACTION", "reaction": "EVAPORATE", "x": ter.x, "y": ter.y, "z": 0, "r": steam_r, "ttl": 18, "max_ttl": 18})
    for victim in sim.fighters:
        if victim.form == FormState.TRANSFORMED and math.hypot(victim.x - ter.x, victim.y - ter.y) <= steam_r:
            is_self = (owner_id is not None and victim.id == owner_id)
            sim._apply_damage(
                victim, 12.0 * (0.30 if is_self else 1.0), None,
                Element.NONE if is_self else Element.FIRE,
                push_force=0.0 if is_self else 2.5, src_x=ter.x, src_y=ter.y,
            )
    sim.add_event("EVAPORATE", "水火蒸發爆發！高熱蒸汽遮蔽視野", ter.x, ter.y, "#fde047")


@register_terrain_reaction(Element.FIRE, "WATER")
def _react_fire_water(sim, ter: TerrainPatch, owner_id: str | None) -> None:
    _react_steam_explosion(sim, ter, owner_id)


@register_terrain_reaction(Element.WATER, "FIRE")
def _react_water_fire(sim, ter: TerrainPatch, owner_id: str | None) -> None:
    _react_steam_explosion(sim, ter, owner_id)


@register_terrain_reaction(Element.ELECTRIC, "WATER")
def _react_electric_water(sim, ter: TerrainPatch, owner_id: str | None) -> None:
    sim._emit_vfx({"kind": "ELEM_REACTION", "reaction": "ELECTRO_WATER", "x": ter.x, "y": ter.y, "z": 0, "r": ter.radius, "ttl": 16, "max_ttl": 16})
    for f in sim.fighters:
        if f.form == FormState.TRANSFORMED and f.z_layer == ZLayer.GROUND:
            if owner_id is not None and f.id == owner_id:
                continue
            if math.hypot(f.x - ter.x, f.y - ter.y) <= ter.radius:
                sim._apply_status(f, StatusType.PARALYZE, 35)
                sim._emit_vfx({"kind": "LIGHTNING_ARC", "x": ter.x, "y": ter.y, "tx": f.x, "ty": f.y, "z": 0, "color": "#facc15", "ttl": 10, "max_ttl": 10})


@register_terrain_reaction(Element.WIND, "FIRE")
def _react_wind_fire(sim, ter: TerrainPatch, owner_id: str | None) -> None:
    ter.radius = min(14.0, ter.radius + 2.2)
    ter.ttl_ticks = max(ter.ttl_ticks, 120)
    sim._ter_version += 1
    sim._emit_vfx({"kind": "ELEM_REACTION", "reaction": "FIRE_SPREAD", "x": ter.x, "y": ter.y, "z": 0, "r": ter.radius, "ttl": 14, "max_ttl": 14})
    for grass in sim._query_ter_box(ter.x - 14.0, ter.x + 14.0, ter.y - 14.0, ter.y + 14.0):
        if grass.kind == "GRASS" and math.hypot(grass.x - ter.x, grass.y - ter.y) <= 14.0:
            grass.kind = "FIRE"
            grass.ttl_ticks = 120
            grass.owner_id = owner_id or ""
            sim._ter_version += 1


@register_terrain_reaction(Element.ICE, "WATER")
def _react_ice_water(sim, ter: TerrainPatch, owner_id: str | None) -> None:
    ter.kind = "ICE"
    ter.ttl_ticks = 120
    sim._ter_version += 1
    sim._emit_vfx({"kind": "ELEM_REACTION", "reaction": "FREEZE_FIELD", "x": ter.x, "y": ter.y, "z": 0, "r": ter.radius, "ttl": 16, "max_ttl": 16})
