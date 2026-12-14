"""內建必殺技二段執行模組（統一透過 @register_finisher 註冊，零 if/elif 鏈）。"""
from __future__ import annotations

import math

from engine.map_5x5 import MAP_SIZE
from engine.models import Element, FormState, GlideState, StatusType, ZLayer
from engine.pools import ARMOR_POOL
from engine.skills import register_finisher


def _apply_finisher_mobility(sim, f, fin) -> None:
    ox, oy = f.x, f.y
    if fin.jumps_z:
        sim._launch_air_layer(f, "JUMP", 14)
    if fin.dash_distance > 0.0:
        sim._displace_fighter(
            f, f.facing_x * fin.dash_distance, f.facing_y * fin.dash_distance,
            ignore_low=fin.jumps_z, slide=True,
        )
        f.dash_anim_ticks, f.dash_kind, f.dash_from_x, f.dash_from_y = 5, "DASH", ox, oy
        if not fin.jumps_z:
            sim._emit_vfx({"kind": "DASH_TRAIL", "x": ox, "y": oy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "ttl": 10, "max_ttl": 10})


@register_finisher("divine_judgment")
def _fin_divine_judgment(sim, f, fin, act, p_mult: float) -> bool:
    tx, ty = sim._resolve_aim_point(f, act, 28.0, 65.0, auto_lock_cone=True)
    sim.pending_strikes.append({
        "finisher_id": fin.id, "owner_id": f.id, "x": tx, "y": ty, "r": fin.range_radius,
        "damage": fin.damage * p_mult, "element": fin.element, "push": fin.push_force,
        "ignores_defense": fin.ignores_defense, "destruct": fin.destruct_obstacles,
        "delay": 10, "label": fin.name,
    })
    sim._emit_vfx({
        "kind": "WARNING_RING", "finisher_id": "divine_judgment", "x": tx, "y": ty, "z": 0,
        "r": fin.range_radius, "color": "#facc15", "ttl": 10, "max_ttl": 10,
    })
    sim.add_event("FINISHER", f"{f.name} 二段鎖定降下「{fin.name}」天罰落雷！", tx, ty, "#facc15")
    return True


@register_finisher("fantasy_drop", "true_final_fantasy_drop")
def _fin_fantasy_drop(sim, f, fin, act, p_mult: float) -> bool:
    tx, ty = sim._resolve_aim_point(f, act, fin.dash_distance, fin.dash_distance, auto_lock_cone=True)
    ox, oy = f.x, f.y
    f.untargetable_ticks = max(f.untargetable_ticks, 6)
    sim._displace_fighter(f, tx - f.x, ty - f.y, ignore_low=True, slide=True)
    f.dash_anim_ticks, f.dash_kind, f.dash_from_x, f.dash_from_y = 5, "DASH", ox, oy
    sim._emit_vfx({"kind": "DASH_TRAIL", "x": ox, "y": oy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "ttl": 8, "max_ttl": 8})
    col = "#facc15"
    weapon_bonus = 0.0
    if fin.id == "true_final_fantasy_drop":
        wid = sim._primary_weapon_armor(f)
        if wid and wid in ARMOR_POOL:
            weapon_bonus = ARMOR_POOL[wid].attack_damage * 0.65
    drop_elem = sim._resolve_fighter_enchant_element(f)
    sim.pending_strikes.append({
        "kind": "DROP_SLAM", "finisher_id": fin.id, "owner_id": f.id, "x": tx, "y": ty, "r": fin.range_radius,
        "damage": (fin.damage + weapon_bonus) * p_mult,
        "element": drop_elem,
        "push": fin.push_force, "ignores_defense": fin.ignores_defense, "destruct": fin.destruct_obstacles,
        "delay": 6, "label": fin.name,
    })
    sim._emit_vfx({
        "kind": "WARNING_RING", "finisher_id": fin.id, "x": tx, "y": ty, "z": 0,
        "r": fin.range_radius, "color": col, "label": f"⬇ {fin.name}", "ttl": 6, "max_ttl": 6,
    })
    sim.add_event("FINISHER", f"{f.name} 二段墜擊「{fin.name}」！", tx, ty, col)
    return True


@register_finisher("god_time_count")
def _fin_god_time_count(sim, f, fin, act, p_mult: float) -> bool:
    sim.time_freeze_owner = f.id
    sim.time_freeze_ticks = fin.freeze_time_ticks
    sim._emit_vfx({
        "kind": "TIME_FREEZE_RING", "finisher_id": "god_time_count", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 24.0,
        "color": "#a855f7", "label": f"⏳ {fin.name} (時停12.3s)", "ttl": 20, "max_ttl": 20,
    })
    sim.add_event("TIME_FREEZE", f"{f.name} 施放「{fin.name}」時間暫停 12.3 秒！", f.x, f.y, "#a855f7")
    return True


@register_finisher("assassin_art")
def _fin_assassin_art(sim, f, fin, act, p_mult: float) -> bool:
    ax, ay = sim._resolve_aim_point(f, act, fin.range_radius * 0.5, fin.range_radius)
    target = None
    best_d = 1e9
    for other in sim.fighters:
        if other.id != f.id and other.form != FormState.ELIMINATED and other.untargetable_ticks == 0:
            if math.hypot(other.x - f.x, other.y - f.y) <= fin.range_radius:
                d_aim = math.hypot(other.x - ax, other.y - ay)
                if d_aim < best_d:
                    best_d = d_aim
                    target = other
    if not target:
        return False
    to_attacker_x = f.x - target.x
    to_attacker_y = f.y - target.y
    dist_ta = max(1e-4, math.hypot(to_attacker_x, to_attacker_y))
    dot = (to_attacker_x / dist_ta) * target.facing_x + (to_attacker_y / dist_ta) * target.facing_y
    out_of_los = (
        dot < 0.2
        or sim._is_stealthed(f)
        or sim._line_blocked_by_obstacle(target.x, target.y, f.x, f.y, high_only=True)
        or sim._line_blocked_by_steam(target.x, target.y, f.x, f.y)
    )
    if out_of_los:
        bx = target.x - target.facing_x * 1.8
        by = target.y - target.facing_y * 1.8
        if not sim._is_blocked(bx, by, f.z_layer):
            ox, oy = f.x, f.y
            sim._emit_vfx({"kind": "DASH_TRAIL", "x": ox, "y": oy, "tx": bx, "ty": by, "z": int(f.z_layer), "ttl": 10, "max_ttl": 10})
            f.x, f.y = bx, by
            f.dash_anim_ticks, f.dash_kind, f.dash_from_x, f.dash_from_y = 5, "BLINK", ox, oy
        f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 8, 8, "STAB"
        sim._apply_damage(target, fin.damage * p_mult * 1.35, f, Element.NONE, push_force=1.5, src_x=f.x, src_y=f.y)
        sim._emit_vfx({"kind": "STAB", "finisher_id": "assassin_art", "subtype": "backstab", "x": f.x, "y": f.y, "tx": target.x, "ty": target.y, "z": int(f.z_layer), "element": "NONE", "label": fin.name, "ttl": 10, "max_ttl": 10})
        sim.add_event("FINISHER", f"{f.name} 自視線外發動「{fin.name}」瞬移背刺！", target.x, target.y, "#f43f5e")
    else:
        ox, oy = f.x, f.y
        sim._displace_fighter(f, f.facing_x * 4.5, f.facing_y * 4.5, slide=True)
        f.dash_anim_ticks, f.dash_kind, f.dash_from_x, f.dash_from_y = 4, "DASH", ox, oy
        sim._melee_hit(f, 3.6, fin.damage * p_mult * 0.75, Element.NONE, push=1.5, style="STAB")
        sim._emit_vfx({"kind": "STAB", "finisher_id": "assassin_art", "x": f.x, "y": f.y, "tx": f.x + f.facing_x * 3.0, "ty": f.y + f.facing_y * 3.0, "z": int(f.z_layer), "element": "NONE", "label": fin.name, "ttl": 10, "max_ttl": 10})
        sim.add_event("FINISHER", f"{f.name} 正面施放「{fin.name}」（未達視線外條件）", f.x, f.y, "#fb7185")
    return True


@register_finisher("final_impact")
def _fin_final_impact(sim, f, fin, act, p_mult: float) -> bool:
    if not sim._primary_weapon_armor(f):
        return False
    sim._apply_weapon_enchant(f, fin.id, sim._resolve_fighter_enchant_element(f))
    if fin.dash_distance > 0.0:
        ox, oy = f.x, f.y
        sim._displace_fighter(f, f.facing_x * fin.dash_distance, f.facing_y * fin.dash_distance, slide=True)
        f.dash_anim_ticks, f.dash_kind, f.dash_from_x, f.dash_from_y = 5, "DASH", ox, oy
        sim._emit_vfx({"kind": "DASH_TRAIL", "x": ox, "y": oy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "ttl": 10, "max_ttl": 10})
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "CAST_CHANNEL"
    sim._emit_vfx({
        "kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 3.4,
        "element": f.enchant_element.value, "finisher_id": fin.id, "color": "#facc15",
        "label": f"⚔ {fin.name}・武器強化!", "ttl": 14, "max_ttl": 14,
    })
    sim.add_event("FINISHER", f"{f.name} 施放「{fin.name}」大幅強化下一次武器攻擊！", f.x, f.y, "#facc15")
    return True


@register_finisher("iaido_finisher")
def _fin_iaido(sim, f, fin, act, p_mult: float) -> bool:
    tx, ty = sim._resolve_aim_point(f, act, fin.dash_distance, fin.dash_distance, auto_lock_cone=True)
    dx, dy = tx - f.x, ty - f.y
    d = math.hypot(dx, dy)
    if d > 1e-4:
        f.facing_x, f.facing_y = dx / d, dy / d
    ox, oy = f.x, f.y
    sim._displace_fighter(f, f.facing_x * min(fin.dash_distance, max(2.0, d)), f.facing_y * min(fin.dash_distance, max(2.0, d)), slide=True)
    f.dash_anim_ticks, f.dash_kind, f.dash_from_x, f.dash_from_y = 5, "DASH", ox, oy
    sim._emit_vfx({"kind": "DASH_TRAIL", "x": ox, "y": oy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "ttl": 8, "max_ttl": 8})
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 11, 11, "SLASH"
    f.attack_combo_step = 1 - f.attack_combo_step
    sx = max(2.0, min(MAP_SIZE - 2.0, f.x + f.facing_x * (fin.range_radius * 0.45)))
    sy = max(2.0, min(MAP_SIZE - 2.0, f.y + f.facing_y * (fin.range_radius * 0.45)))
    sim._emit_vfx({"kind": "SLASH", "finisher_id": "iaido_finisher", "x": f.x, "y": f.y, "tx": sx, "ty": sy, "z": int(f.z_layer), "r": fin.range_radius, "element": "NONE", "label": f"⚡ {fin.name}", "ttl": 10, "max_ttl": 10})
    revert_targets = [
        other for other in sim.fighters
        if other.id != f.id and other.form == FormState.TRANSFORMED and other.invuln_ticks == 0 and other.untargetable_ticks == 0 and sim._vertical_hit_ok(f, other, is_3d=False) and math.hypot(other.x - sx, other.y - sy) <= fin.range_radius
    ]
    sim._aoe_hit(f, sx, sy, fin.range_radius, fin.damage * p_mult, Element.NONE, push_force=fin.push_force, is_3d=False, ignores_defense=True)
    for other in revert_targets:
        if other.form == FormState.TRANSFORMED:
            sim._force_revert_to_human(other, "必殺拔刀打倒")
    mr2 = (fin.range_radius + 1.0) ** 2
    for m in sim.arena.monsters:
        if m.hp <= 0 or m.spawn_anim_ticks > 8:
            continue
        if (m.x - sx) ** 2 + (m.y - sy) ** 2 <= mr2:
            if not m.is_boss and not m.is_elite:
                bonus_dmg = m.hp
            elif m.is_elite:
                bonus_dmg = m.hp if m.hp <= m.max_hp * 0.35 else m.max_hp * 0.25
            else:
                bonus_dmg = m.hp if m.hp <= m.max_hp * 0.15 else m.max_hp * 0.15
            sim._damage_monster(m, bonus_dmg, f, Element.NONE)
    sim.add_event("FINISHER", f"{f.name} 突進揮出「{fin.name}」打倒範圍內敵人！", sx, sy, "#f43f5e")
    return True


@register_finisher("ki_fist")
def _fin_ki_fist(sim, f, fin, act, p_mult: float) -> bool:
    _apply_finisher_mobility(sim, f, fin)
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 11, 11, "CANNON"
    ki_elem = f.enchant_element if f.enchant_element != Element.NONE else sim._resolve_fighter_enchant_element(f)
    sim._spawn_projectile(f, fin.damage * p_mult, ki_elem, True, push=fin.push_force, radius=1.5, speed=2.2, max_range=fin.range_radius, style="KI_BLAST")
    sim._emit_vfx({"kind": "RING", "finisher_id": "ki_fist", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 2.4, "element": ki_elem.value, "color": "#38bdf8", "label": fin.name, "ttl": 10, "max_ttl": 10})
    sim.add_event("FINISHER", f"{f.name} 施放「{fin.name}」！", f.x, f.y, "#38bdf8")
    return True


@register_finisher("strangle_slam")
def _fin_strangle_slam(sim, f, fin, act, p_mult: float) -> bool:
    _apply_finisher_mobility(sim, f, fin)
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 13, 13, "SLAM"
    ax, ay = sim._resolve_aim_point(f, act, 2.0, fin.range_radius + 1.0)
    grab_target = None
    best_d = 1e9
    for other in sim.fighters:
        if other.id != f.id and other.form != FormState.ELIMINATED and other.untargetable_ticks == 0:
            if math.hypot(other.x - f.x, other.y - f.y) <= fin.range_radius + 1.2:
                d_aim = math.hypot(other.x - ax, other.y - ay)
                if d_aim < best_d:
                    best_d = d_aim
                    grab_target = other
    sx = grab_target.x if grab_target else max(2.0, min(MAP_SIZE - 2.0, f.x + f.facing_x * 1.8))
    sy = grab_target.y if grab_target else max(2.0, min(MAP_SIZE - 2.0, f.y + f.facing_y * 1.8))
    sim._emit_vfx({"kind": "SLAM", "finisher_id": "strangle_slam", "x": f.x, "y": f.y, "tx": sx, "ty": sy, "z": int(f.z_layer), "r": fin.range_radius, "element": "NONE", "label": f"💥 {fin.name}", "ttl": 14, "max_ttl": 14})
    if grab_target:
        sim._apply_damage(grab_target, fin.damage * p_mult, f, Element.NONE, push_force=fin.push_force, src_x=f.x, src_y=f.y, ignores_defense=True)
        sim._apply_status(grab_target, StatusType.STUN, 14)
    else:
        sim._aoe_hit(f, sx, sy, fin.range_radius, fin.damage * p_mult, Element.NONE, push_force=fin.push_force, ignores_defense=True)
    sim.add_event("FINISHER", f"{f.name} 發動「{fin.name}」破防重摔！", sx, sy, "#f97316")
    return True


@register_finisher("sacred_dance")
def _fin_sacred_dance(sim, f, fin, act, p_mult: float) -> bool:
    _apply_finisher_mobility(sim, f, fin)
    f.untargetable_ticks = max(f.untargetable_ticks, 13)
    tx, ty = sim._resolve_aim_point(f, act, 8.0, 18.0, auto_lock_cone=True)
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 14, 14, "SLASH"
    dance_elem = sim._resolve_fighter_enchant_element(f)
    if dance_elem == Element.NONE:
        dance_elem = fin.element
    a_stats = sim._armor_stats(f)
    wid = sim._primary_weapon_armor(f)
    weapon_bonus = ARMOR_POOL[wid].attack_damage * 0.5 if (wid and wid in ARMOR_POOL) else 0.0
    total_dmg = (fin.damage + weapon_bonus) * (1.0 + a_stats["atk_bonus"]) * p_mult
    sim._emit_vfx({"kind": "WARNING_RING", "finisher_id": "sacred_dance", "x": tx, "y": ty, "z": 0, "r": fin.range_radius, "element": dance_elem.value, "color": "#facc15", "label": f"✨ {fin.name}", "ttl": 14, "max_ttl": 14})
    sim._aoe_hit(f, tx, ty, fin.range_radius, 4.0 * (1.0 + a_stats["atk_bonus"]) * p_mult, dance_elem, push_force=0.5, is_3d=False, status=fin.applies_status, status_dur=fin.status_duration)
    hit_dmg = total_dmg * 0.28
    for idx, delay_t in enumerate((2, 5, 8, 11)):
        sim.pending_strikes.append({
            "kind": "DANCE_SLASH", "finisher_id": fin.id, "owner_id": f.id, "x": tx, "y": ty, "r": fin.range_radius,
            "damage": hit_dmg * (1.25 if idx == 3 else 1.0), "element": dance_elem,
            "push": fin.push_force if idx == 3 else 0.8,
            "ignores_defense": fin.ignores_defense,
            "destruct": fin.destruct_obstacles if idx == 3 else False,
            "delay": delay_t, "label": f"{fin.name}·段{idx + 1}",
        })
    sim.add_event("FINISHER", f"{f.name} 指定範圍發動「{fin.name}」四連亂舞！", tx, ty, "#f43f5e")
    return True


@register_finisher("venom_throw")
def _fin_venom_throw(sim, f, fin, act, p_mult: float) -> bool:
    _apply_finisher_mobility(sim, f, fin)
    tx, ty = sim._resolve_aim_point(f, act, 16.0, 16.0)
    sim._emit_vfx({"kind": "LOB_BOMB", "x": f.x, "y": f.y, "tx": tx, "ty": ty, "z": int(f.z_layer), "r": fin.range_radius, "color": "#a855f7", "label": f"☠ {fin.name}", "ttl": 10, "max_ttl": 10})
    sim.pending_strikes.append({
        "kind": "VENOM_BOMB", "finisher_id": fin.id, "owner_id": f.id, "x": tx, "y": ty, "r": fin.range_radius,
        "damage": fin.damage * p_mult, "element": fin.element, "push": fin.push_force,
        "ignores_defense": fin.ignores_defense, "destruct": fin.destruct_obstacles,
        "status": fin.applies_status, "status_dur": fin.status_duration, "delay": 10, "label": fin.name,
    })
    sim.add_event("FINISHER", f"{f.name} 投擲「{fin.name}」毒炸彈！", tx, ty, "#a855f7")
    return True


@register_finisher("tidal_surf")
def _fin_tidal_surf(sim, f, fin, act, p_mult: float) -> bool:
    """流水衝浪：持續 1.5s 高速踏浪滑行（自由轉向、沿途留水窪並衝撞擊退敵人，收尾巨浪爆裂，無不可選中）。"""
    elev = sim._fighter_air_elev(f)
    sim._add_dynamic_terrain("WATER", f.x, f.y, 4.2, ttl_ticks=140, owner_id=f.id)
    sim._start_glide(f, GlideState(
        ticks=30,
        speed_bonus=0.75,
        ignore_low=True,
        auto_forward=True,
        cancel_on_attack=False,
        pause_cd_attr="finisher_cd",
        element=Element.WATER,
        color="#38bdf8",
        trail_terrain="WATER",
        trail_terrain_r=3.4,
        tick_interval=5,
        contact_dmg=fin.damage * p_mult * 0.24,
        contact_radius=4.2,
        contact_push=fin.push_force * 0.65,
        contact_status=StatusType.WET,
        contact_status_dur=fin.status_duration,
        contact_destruct=2.0,
        contact_force_destroy=fin.destruct_obstacles,
        end_dmg=fin.damage * p_mult * 0.55,
        end_radius=fin.range_radius,
        end_push=fin.push_force,
        end_status=StatusType.WET,
        end_status_dur=fin.status_duration,
        end_destruct=2.5,
        end_force_destroy=fin.destruct_obstacles,
        end_label=f"🌊 {fin.name}・巨浪!",
        anim_style="SLAM",
        glide_style="SURF",
    ))
    sim._emit_vfx({
        "kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "elev": round(elev, 2),
        "r": 4.2, "element": "WATER", "color": "#38bdf8", "label": f"🌊 {fin.name}!", "ttl": 12, "max_ttl": 12,
    })
    sim.add_event("FINISHER", f"{f.name} 發動「{fin.name}」踏浪滑行！", f.x, f.y, "#38bdf8")
    return True


@register_finisher("permafrost_spin")
def _fin_permafrost_spin(sim, f, fin, act, p_mult: float) -> bool:
    """永凍迴旋：持續 1.2s 冰旋滑行（自由轉向、沿途結冰並持續凍結周圍敵人，無不可選中）。"""
    elev = sim._fighter_air_elev(f)
    sim._start_glide(f, GlideState(
        ticks=24,
        speed_bonus=0.50,
        ignore_low=False,
        auto_forward=True,
        cancel_on_attack=False,
        pause_cd_attr="finisher_cd",
        element=Element.ICE,
        color="#67e8f9",
        trail_terrain="ICE",
        trail_terrain_r=3.2,
        tick_interval=5,
        contact_dmg=fin.damage * p_mult * 0.26,
        contact_radius=fin.range_radius * 0.85,
        contact_push=fin.push_force * 0.6,
        contact_status=StatusType.FREEZE,
        contact_status_dur=fin.status_duration,
        end_dmg=fin.damage * p_mult * 0.5,
        end_radius=fin.range_radius,
        end_push=fin.push_force,
        end_status=StatusType.FREEZE,
        end_status_dur=fin.status_duration,
        end_label=f"❄ {fin.name}・極寒!",
        anim_style="SLASH",
        glide_style="SPIN",
    ))
    sim._emit_vfx({
        "kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "elev": round(elev, 2),
        "r": fin.range_radius, "element": "ICE", "color": "#67e8f9", "label": f"❄ {fin.name}!", "ttl": 12, "max_ttl": 12,
    })
    sim.add_event("FINISHER", f"{f.name} 發動「{fin.name}」冰旋滑行！", f.x, f.y, "#67e8f9")
    return True
