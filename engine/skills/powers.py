"""內建 24 種 Power 主動技能模組（統一透過 @register_power 註冊，零 if/elif 鏈）。"""
from __future__ import annotations

import math

from engine.map_5x5 import MAP_SIZE
from engine.models import Element, FormState, GlideState, Obstacle, StatusType, ZLayer
from engine.skills import register_power

NON_NONE_ELEMENTS = (Element.FIRE, Element.WATER, Element.ELECTRIC, Element.WIND, Element.ICE)


@register_power("fire_bird")
def _power_fire_bird(sim, f, p, act) -> None:
    sim._launch_air_layer(f, "FLY", 70 if f.driver.special_form_active else 60)
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "CAST_ROAR"
    sim._add_dynamic_terrain("FIRE", f.x, f.y, 2.8, ttl_ticks=80, owner_id=f.id)
    sim._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": 0, "elev": round(f.standing_elev, 2), "r": 3.2, "element": "FIRE", "color": "#f97316", "label": "🔥 烈焰升空!", "ttl": 12, "max_ttl": 12})


@register_power("wood_turtle")
def _power_wood_turtle(sim, f, p, act) -> None:
    f.super_armor_ticks = 45
    f.defend_ticks = 45
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "CAST_CHANNEL"
    sim._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 5.5, "element": "WIND", "color": "#22c55e", "label": "🛡 龜甲催眠!", "ttl": 12, "max_ttl": 12})
    for other in sim.fighters:
        if other.id != f.id and other.form != FormState.ELIMINATED:
            if math.hypot(other.x - f.x, other.y - f.y) <= 5.5:
                sim._add_sleep_progress(other, 55.0, attacker=f)
    for m in sim.arena.monsters:
        if m.hp > 0 and math.hypot(m.x - f.x, m.y - f.y) <= 5.5:
            sim._add_monster_sleep_progress(m, 55.0, attacker=f)


@register_power("earth_dragon")
def _power_earth_dragon(sim, f, p, act) -> None:
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 12, 12, "SLAM"
    wx, wy = sim._resolve_aim_point(f, act, 4.0, 10.0)
    wx = max(3.0, min(MAP_SIZE - 3.0, wx))
    wy = max(3.0, min(MAP_SIZE - 3.0, wy))
    new_obs = Obstacle(sim._next_id("obs"), wx, wy, 4.0, 2.5, is_high=False, destructible=True, hp=80.0)
    sim.arena.obstacles.append(new_obs)
    sim._obs_version += 1
    sim._emit_vfx({"kind": "SLAM", "x": f.x, "y": f.y, "tx": wx, "ty": wy, "z": 0, "r": 3.6, "element": "NONE", "label": "🪨 岩壁隆起!", "ttl": 12, "max_ttl": 12})
    for other in sim.fighters:
        if other.form != FormState.ELIMINATED and other.z_layer == ZLayer.GROUND:
            if abs(other.x - new_obs.x) <= new_obs.width * 0.5 + 0.7 and abs(other.y - new_obs.y) <= new_obs.height * 0.5 + 0.7:
                other.x, other.y = sim._find_safe_spawn(other.x, other.y)


@register_power("metal_lion")
def _power_metal_lion(sim, f, p, act) -> None:
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 12, 12, "CAST_ROAR"
    sim._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 6.0, "element": "NONE", "color": "#facc15", "label": "🦁 獅吼破防!", "ttl": 12, "max_ttl": 12})
    sim._aoe_hit(f, f.x, f.y, 6.0, 12.0, Element.NONE, push_force=4.0, is_3d=False, ignores_defense=True)
    for other in sim.fighters:
        if other.id != f.id and other.form != FormState.ELIMINATED and math.hypot(other.x - f.x, other.y - f.y) <= 6.0:
            if other.switching_ticks > 0:
                other.switching_ticks = 0
                other.pending_switch_action = None
                sim._apply_status(other, StatusType.STUN, 35)


@register_power("water_dragon")
def _power_water_dragon(sim, f, p, act) -> None:
    elev = sim._fighter_air_elev(f)
    sim._add_dynamic_terrain("WATER", f.x, f.y, 4.0, ttl_ticks=140, owner_id=f.id)
    sim._start_glide(f, GlideState(
        ticks=24,
        speed_bonus=0.60,
        ignore_low=True,
        auto_forward=True,
        cancel_on_attack=False,
        pause_cd_attr="power_active_cd",
        element=Element.WATER,
        color="#38bdf8",
        trail_terrain="WATER",
        trail_terrain_r=3.4,
        tick_interval=5,
        contact_dmg=5.5,
        contact_radius=3.6,
        contact_push=3.5,
        contact_status=StatusType.WET,
        contact_status_dur=70,
        end_dmg=9.0,
        end_radius=4.5,
        end_push=4.5,
        end_status=StatusType.WET,
        end_status_dur=80,
        end_label="🌊 水蛟奔騰!",
        anim_style="THRUST",
        glide_style="SURF",
    ))
    sim._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "elev": round(elev, 2), "r": 4.2, "element": "WATER", "color": "#38bdf8", "label": "🌊 水蛟奔騰!", "ttl": 12, "max_ttl": 12})


@register_power("invisible")
def _power_invisible(sim, f, p, act) -> None:
    f.stealth_ticks = 80
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 8, 8, "CAST_CHANNEL"
    sim._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 2.6, "element": "NONE", "color": "#818cf8", "label": "👻 光學隱形!", "ttl": 12, "max_ttl": 12})


@register_power("stretch")
def _power_stretch(sim, f, p, act) -> None:
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "WHIP"
    tx, ty = f.x + f.facing_x * 4.5, f.y + f.facing_y * 4.5
    sim._emit_vfx({"kind": "THRUST", "x": f.x, "y": f.y, "tx": tx, "ty": ty, "z": int(f.z_layer), "element": "NONE", "label": "💥 伸縮拉扯!", "ttl": 10, "max_ttl": 10})
    sim._aoe_hit(f, tx, ty, 3.5, 11.0, Element.NONE, push_force=-3.5, is_3d=True)


@register_power("giant_strength")
def _power_giant_strength(sim, f, p, act) -> None:
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 13, 13, "SLAM"
    tx, ty = f.x + f.facing_x * 2.5, f.y + f.facing_y * 2.5
    sim._emit_vfx({"kind": "SLAM", "x": f.x, "y": f.y, "tx": tx, "ty": ty, "z": int(f.z_layer), "r": 4.5, "element": "FIRE", "label": "💪 巨力轟飛!", "ttl": 12, "max_ttl": 12})
    sim._aoe_hit(f, tx, ty, 4.5, 15.0, Element.NONE, push_force=9.0, is_3d=False, destruct_mult=2.5)


@register_power("mind_read")
def _power_mind_read(sim, f, p, act) -> None:
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 12, 12, "CAST_CHANNEL"
    sim._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 9.5, "element": "NONE", "color": "#c084fc", "label": "👁 讀心催眠!", "ttl": 14, "max_ttl": 14})
    for other in sim.fighters:
        if other.id != f.id and other.form != FormState.ELIMINATED:
            if math.hypot(other.x - f.x, other.y - f.y) <= 14.0:
                sim._add_sleep_progress(other, 45.0, attacker=f)
    for m in sim.arena.monsters:
        if m.hp > 0 and math.hypot(m.x - f.x, m.y - f.y) <= 14.0:
            sim._add_monster_sleep_progress(m, 45.0, attacker=f)


@register_power("blink")
def _power_blink(sim, f, p, act) -> None:
    sx, sy = f.x, f.y
    tx, ty = sim._resolve_aim_point(f, act, 9.0, 9.0)
    sim._displace_fighter(f, tx - f.x, ty - f.y, ignore_low=True, slide=True)
    f.dash_anim_ticks, f.dash_kind, f.dash_from_x, f.dash_from_y = 4, "BLINK", sx, sy
    sim._emit_vfx({"kind": "DASH_TRAIL", "x": sx, "y": sy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "color": "#67e8f9", "ttl": 10, "max_ttl": 10})
    sim._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 2.6, "element": "NONE", "color": "#67e8f9", "label": "⚡ 空間瞬移!", "ttl": 10, "max_ttl": 10})
    if f.driver.special_form_active:
        f.crit_next_hit = True


@register_power("telekinesis")
def _power_telekinesis(sim, f, p, act) -> None:
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 11, 11, "CAST_CHANNEL"
    tx, ty = sim._resolve_aim_point(f, act, 6.0, 12.0)
    sim._aoe_hit(f, tx, ty, 5.5, 10.0, Element.WIND, push_force=5.5, is_3d=True)
    sim._emit_vfx({"kind": "RING", "x": tx, "y": ty, "z": int(f.z_layer), "r": 5.5, "element": "WIND", "color": "#4ade80", "label": "🌀 念力暴風!", "ttl": 12, "max_ttl": 12})
    if f.driver.special_form_active:
        for other in sim.fighters:
            if other.id != f.id and other.form != FormState.ELIMINATED and math.hypot(other.x - tx, other.y - ty) <= 5.5:
                sim._land_fighter_to_ground(other, allow_roof=False)


@register_power("motor")
def _power_motor(sim, f, p, act) -> None:
    f.overdrive_ticks = 60
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 8, 8, "CAST_ROAR"
    sim._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 3.0, "element": "ELECTRIC", "color": "#facc15", "label": "⚙ 渦輪超頻!", "ttl": 12, "max_ttl": 12})


@register_power("engine_core")
def _power_engine_core(sim, f, p, act) -> None:
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 8, 8, "CAST_CHANNEL"
    if f.coins >= 10:
        f.coins -= 10
        f.energy = min(f.max_energy, f.energy + 30.0)
    else:
        f.energy = min(f.max_energy, f.energy + 15.0)
    sim._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 3.2, "element": "FIRE", "color": "#f97316", "label": "🔋 核心充能!", "ttl": 12, "max_ttl": 12})


@register_power("iron_shell")
def _power_iron_shell(sim, f, p, act) -> None:
    f.super_armor_ticks = 50
    f.defend_ticks = 30
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 9, 9, "SLAM"
    sim._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 3.0, "element": "NONE", "color": "#94a3b8", "label": "🛡 鐵殼霸體!", "ttl": 12, "max_ttl": 12})


@register_power("circuit")
def _power_circuit(sim, f, p, act) -> None:
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "CAST_ROAR"
    sim._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 5.5, "element": "ELECTRIC", "color": "#facc15", "label": "⚡ 過載放電!", "ttl": 12, "max_ttl": 12})
    sim._aoe_hit(f, f.x, f.y, 5.5, 11.0, Element.ELECTRIC, push_force=1.5, is_3d=False)


@register_power("forest_cat")
def _power_forest_cat(sim, f, p, act) -> None:
    sx, sy = f.x, f.y
    sim._displace_fighter(f, f.facing_x * 5.0, f.facing_y * 5.0, slide=True)
    f.dash_anim_ticks, f.dash_from_x, f.dash_from_y = 5, sx, sy
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 9, 9, "SLASH"
    f.invuln_ticks = max(f.invuln_ticks, 10)
    f.crit_next_hit = True
    sim._emit_vfx({"kind": "DASH_TRAIL", "x": sx, "y": sy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "color": "#4ade80", "ttl": 10, "max_ttl": 10})
    sim._emit_vfx({"kind": "SLASH", "x": f.x, "y": f.y, "tx": f.x + f.facing_x * 3.0, "ty": f.y + f.facing_y * 3.0, "z": int(f.z_layer), "element": "WIND", "label": "🐱 幻影突襲!", "ttl": 10, "max_ttl": 10})


@register_power("killer_rabbit")
def _power_killer_rabbit(sim, f, p, act) -> None:
    sx, sy = f.x, f.y
    start_e = round(sim._fighter_air_elev(f), 2)
    sim._launch_air_layer(f, "JUMP", 30)
    sim._displace_fighter(f, f.facing_x * 4.5, f.facing_y * 4.5, ignore_low=True, slide=True)
    f.dash_anim_ticks, f.dash_from_x, f.dash_from_y = 5, sx, sy
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "THRUST"
    sim._emit_vfx({"kind": "DASH_TRAIL", "x": sx, "y": sy, "tx": f.x, "ty": f.y, "z": 1, "elev": start_e, "telev": round(sim._fighter_air_elev(f), 2), "color": "#f43f5e", "ttl": 10, "max_ttl": 10})
    sim._emit_vfx({"kind": "RING", "x": sx, "y": sy, "z": 0, "elev": round(f.standing_elev, 2), "r": 2.6, "element": "WIND", "color": "#f43f5e", "label": "🐰 迅猛跳躍!", "ttl": 10, "max_ttl": 10})


@register_power("silent_eagle")
def _power_silent_eagle(sim, f, p, act) -> None:
    if f.finisher_slots_energy >= 0.5:
        f.finisher_slots_energy -= 0.5
        sim._launch_air_layer(f, "FLY", 130 if f.driver.special_form_active else 95)
        f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "CAST_ROAR"
        sim._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": 0, "elev": round(f.standing_elev, 2), "r": 3.5, "element": "WIND", "color": "#38bdf8", "label": "🦅 鷹翼翔空!", "ttl": 12, "max_ttl": 12})


@register_power("deadly_snake")
def _power_deadly_snake(sim, f, p, act) -> None:
    sx, sy = f.x, f.y
    sim._displace_fighter(f, f.facing_x * 4.5, f.facing_y * 4.5, slide=True)
    f.dash_anim_ticks, f.dash_from_x, f.dash_from_y = 5, sx, sy
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "STAB"
    sim._emit_vfx({"kind": "DASH_TRAIL", "x": sx, "y": sy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "color": "#84cc16", "ttl": 10, "max_ttl": 10})
    sim._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 3.2, "element": "NONE", "color": "#a855f7", "label": "🐍 毒牙突刺!", "ttl": 12, "max_ttl": 12})
    sim._aoe_hit(f, f.x, f.y, 3.0, 10.0, Element.NONE, push_force=1.0, is_3d=False, status=StatusType.POISON, status_dur=100)


@register_power("bloody_wolf")
def _power_bloody_wolf(sim, f, p, act) -> None:
    sx, sy = f.x, f.y
    sim._displace_fighter(f, f.facing_x * 6.0, f.facing_y * 6.0, slide=True)
    f.dash_anim_ticks, f.dash_from_x, f.dash_from_y = 5, sx, sy
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "SLASH"
    sim._emit_vfx({"kind": "DASH_TRAIL", "x": sx, "y": sy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "color": "#ef4444", "ttl": 10, "max_ttl": 10})
    sim._emit_vfx({"kind": "SLASH", "x": f.x, "y": f.y, "tx": f.x + f.facing_x * 3.5, "ty": f.y + f.facing_y * 3.5, "z": int(f.z_layer), "element": "FIRE", "label": "🐺 血爪猛撲!", "ttl": 10, "max_ttl": 10})
    sim._aoe_hit(f, f.x, f.y, 3.5, 16.0, Element.NONE, push_force=2.5, is_3d=False)


@register_power("time_power")
def _power_time_power(sim, f, p, act) -> None:
    if f.history_ring:
        sx, sy = f.x, f.y
        hx, hy, he = f.history_ring[0]
        if not sim._is_blocked(hx, hy, f.z_layer):
            f.x, f.y = hx, hy
        f.energy = max(f.energy, he)
        f.dash_anim_ticks, f.dash_kind, f.dash_from_x, f.dash_from_y = 6, "BLINK", sx, sy
        f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "CAST_CHANNEL"
        sim._emit_vfx({"kind": "DASH_TRAIL", "x": sx, "y": sy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "color": "#818cf8", "ttl": 12, "max_ttl": 12})
        sim._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 3.5, "element": "NONE", "color": "#818cf8", "label": "⏳ 時光倒流!", "ttl": 14, "max_ttl": 14})


@register_power("perfect_lion")
def _power_perfect_lion(sim, f, p, act) -> None:
    f.statuses.clear()
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 12, 12, "CAST_ROAR"
    sim._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 6.0, "element": "WIND", "color": "#facc15", "label": "👑 王者淨化!", "ttl": 14, "max_ttl": 14})
    sim._aoe_hit(f, f.x, f.y, 6.0, 14.0, Element.WIND, push_force=7.0, is_3d=True)


@register_power("chaos_qilin")
def _power_chaos_qilin(sim, f, p, act) -> None:
    elem = sim.rng.choice(NON_NONE_ELEMENTS)
    tx, ty = sim._resolve_aim_point(f, act, 6.0, 12.0)
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 12, 12, "CAST_CHANNEL"
    sim._emit_vfx({"kind": "RING", "x": tx, "y": ty, "z": int(f.z_layer), "r": 5.5, "element": elem.value, "color": "#c084fc", "label": "✨ 混沌天象!", "ttl": 14, "max_ttl": 14})
    sim._aoe_hit(f, tx, ty, 5.5, 16.0, elem, push_force=3.5, is_3d=True)


@register_power("absolute_iron")
def _power_absolute_iron(sim, f, p, act) -> None:
    elev = sim._fighter_air_elev(f)
    f.super_armor_ticks = max(f.super_armor_ticks, 22)
    sim._start_glide(f, GlideState(
        ticks=20,
        speed_bonus=0.65,
        ignore_low=False,
        auto_forward=True,
        cancel_on_attack=False,
        pause_cd_attr="power_active_cd",
        element=Element.NONE,
        color="#f97316",
        tick_interval=5,
        contact_dmg=7.0,
        contact_radius=3.5,
        contact_push=5.5,
        contact_destruct=3.0,
        end_dmg=14.0,
        end_radius=4.2,
        end_push=7.0,
        end_destruct=3.0,
        end_label="🚜 鐵御衝撞!",
        anim_style="SLAM",
        glide_style="CHARGE",
    ))
    sim._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "elev": round(elev, 2), "r": 4.0, "element": "FIRE", "color": "#f97316", "label": "🚜 鐵御衝撞!", "ttl": 12, "max_ttl": 12})
