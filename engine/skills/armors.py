"""內建武裝特技／武裝必殺模組（統一透過 @register_armor 註冊，零 if/elif 鏈）。"""
from __future__ import annotations

import math

from engine.models import Element, FormState, GlideState, StatusType
from engine.skills import register_armor


@register_armor("mole_claws")
def _armor_mole_claws(sim, f, a_def, act) -> None:
    """鼴鼠爪主動機動：進入持續不可選中潛行狀態（1.8s 不可選中＋高速自由移動＋無視低矮掩體，結束或出手時破土揮爪）。"""
    elev = sim._fighter_air_elev(f)
    f.untargetable_ticks = max(f.untargetable_ticks, 36)
    sim._start_glide(f, GlideState(
        ticks=36,
        speed_bonus=0.45,
        ignore_low=True,
        auto_forward=False,
        cancel_on_attack=True,
        clears_untargetable=True,
        pause_cd_attr="armor_special_cd",
        element=Element.NONE,
        color="#f59e0b",
        tick_interval=6,
        end_dmg=12.0 * sim._effective_power_mult(f),
        end_radius=3.6,
        end_push=2.2,
        end_destruct=2.2,
        end_label="🐾 破土而出!",
        anim_style="SLASH",
        glide_style="BURROW",
    ))
    sim._emit_vfx({
        "kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "elev": round(elev, 2),
        "r": 3.0, "element": "NONE", "color": "#d97706", "label": "🐾 潛地不可選中!", "ttl": 12, "max_ttl": 12,
    })


@register_armor("immortal_rock_shield")
def _armor_immortal_rock_shield(sim, f, a_def, act) -> None:
    f.invuln_ticks = 24
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "CAST_CHANNEL"
    sim._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 3.8, "element": "NONE", "color": "#facc15", "label": "🛡 不朽無敵!", "ttl": 14, "max_ttl": 14})


@register_armor("blink_boots")
def _armor_blink_boots(sim, f, a_def, act) -> None:
    sx, sy = f.x, f.y
    tx, ty = sim._resolve_aim_point(f, act, 9.0, 9.0)
    sim._displace_fighter(f, tx - f.x, ty - f.y, ignore_low=True, slide=True)
    f.dash_anim_ticks, f.dash_kind, f.dash_from_x, f.dash_from_y = 5, "BLINK", sx, sy
    sim._emit_vfx({"kind": "DASH_TRAIL", "x": sx, "y": sy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "color": "#38bdf8", "ttl": 10, "max_ttl": 10})
    sim._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 3.0, "element": "WIND", "color": "#38bdf8", "label": "👟 瞬移閃步!", "ttl": 10, "max_ttl": 10})


@register_armor("reflect_cloak")
def _armor_reflect_cloak(sim, f, a_def, act) -> None:
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 10, 10, "CAST_ROAR"
    sim._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 5.5, "element": "WIND", "color": "#a855f7", "finisher_id": "reflect_cloak", "label": "🧥 反射衝擊!", "ttl": 14, "max_ttl": 14})
    sim._aoe_hit(f, f.x, f.y, 5.5, 24.0, Element.WIND, push_force=7.0, is_3d=True)


@register_armor("finisher_sword")
def _armor_finisher_sword(sim, f, a_def, act) -> None:
    ox, oy = f.x, f.y
    sim._displace_fighter(f, f.facing_x * 2.8, f.facing_y * 2.8, slide=True)
    f.dash_anim_ticks, f.dash_kind, f.dash_from_x, f.dash_from_y = 4, "DASH", ox, oy
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 12, 12, "SLASH"
    f.attack_combo_step = 1 - f.attack_combo_step
    sim._emit_vfx({"kind": "DASH_TRAIL", "x": ox, "y": oy, "tx": f.x, "ty": f.y, "z": int(f.z_layer), "ttl": 8, "max_ttl": 8})
    tx, ty = f.x + f.facing_x * 3.8, f.y + f.facing_y * 3.8
    sim._emit_vfx({"kind": "SLASH", "finisher_id": "finisher_sword", "x": f.x, "y": f.y, "tx": tx, "ty": ty, "z": int(f.z_layer), "r": 5.8, "element": "WIND", "label": "⚔ 必殺劍斬!", "ttl": 14, "max_ttl": 14})
    sim._aoe_hit(f, tx, ty, 5.2, 28.0, Element.WIND, push_force=4.0, is_3d=False, ignores_defense=True)


@register_armor("reaper_scythe")
def _armor_reaper_scythe(sim, f, a_def, act) -> None:
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 13, 13, "SLASH"
    f.attack_combo_step = 1 - f.attack_combo_step
    sim._emit_vfx({"kind": "SLASH", "finisher_id": "reaper_scythe", "x": f.x, "y": f.y, "tx": f.x + f.facing_x * 5.0, "ty": f.y + f.facing_y * 5.0, "z": int(f.z_layer), "r": 6.6, "element": "FIRE", "label": "☠ 死神處決!", "ttl": 14, "max_ttl": 14})
    for other in sim.fighters:
        if other.id != f.id and other.form == FormState.TRANSFORMED and other.invuln_ticks == 0 and other.untargetable_ticks == 0 and sim._vertical_hit_ok(f, other, is_3d=False) and math.hypot(other.x - f.x, other.y - f.y) <= 6.2:
            if other.is_low_energy_fx:
                sim._force_revert_to_human(other, "必殺鐮刀死神處決")
            else:
                sim._apply_damage(other, 30.0, f, Element.NONE, push_force=2.0, src_x=f.x, src_y=f.y)
                f.energy = min(f.max_energy, f.energy + 12.0)
    for m in sim.arena.monsters:
        if m.hp > 0 and math.hypot(m.x - f.x, m.y - f.y) <= 6.6:
            sim._damage_monster(m, 30.0, f, Element.NONE, push_force=2.0, src_x=f.x, src_y=f.y)


@register_armor("triple_cannon")
def _armor_triple_cannon(sim, f, a_def, act) -> None:
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 12, 12, "CANNON"
    sim._emit_vfx({"kind": "RING", "x": f.x, "y": f.y, "z": int(f.z_layer), "r": 4.0, "element": "FIRE", "color": "#f97316", "finisher_id": "triple_cannon", "label": "🔥 三連齊射!", "ttl": 12, "max_ttl": 12})
    for offset in (-0.22, 0.0, 0.22):
        ca, sa = math.cos(offset), math.sin(offset)
        vx = f.facing_x * ca - f.facing_y * sa
        vy = f.facing_x * sa + f.facing_y * ca
        sim._spawn_projectile(f, 16.5 * sim._effective_power_mult(f), Element.FIRE, True, push=3.5, radius=1.05, speed=2.3, max_range=24.0, style="CANNON", dir_override=(vx, vy))


@register_armor("creation_gauntlet")
def _armor_creation_gauntlet(sim, f, a_def, act) -> None:
    f.attack_anim_ticks, f.attack_anim_max, f.attack_anim_style = 13, 13, "SLAM"
    tx = f.x + f.facing_x * 4.5
    ty = f.y + f.facing_y * 4.5
    sim._emit_vfx({"kind": "SLAM", "finisher_id": "creation_gauntlet", "x": f.x, "y": f.y, "tx": tx, "ty": ty, "z": int(f.z_layer), "r": 5.4, "element": "NONE", "label": "🥊 造物震擊!", "ttl": 14, "max_ttl": 14})
    sim._aoe_hit(f, tx, ty, 5.0, 26.0, Element.NONE, push_force=5.5, is_3d=False, status=StatusType.SLEEP, status_dur=55, destruct_mult=2.5)
