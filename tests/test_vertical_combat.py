"""專項驗證：真 3D 垂直碰撞箱、跳躍/飛行躲子彈、高層攻擊 VFX 高度與 10s+ 機動冷卻。"""
from __future__ import annotations

from engine.models import (
    ActionType,
    AttackMode,
    BotAction,
    Element,
    FormState,
    Monster,
    Obstacle,
    Projectile,
    ZLayer,
)
from engine.pools import ARMOR_POOL, POWER_POOL
from engine.simulation import GameSimulation


def _make_sim() -> GameSimulation:
    sim = GameSimulation(seed=42, num_fighters=2, schedule_mode="STANDARD")
    for f in sim.fighters:
        f.form = FormState.TRANSFORMED
        f.energy = 100.0
        f.max_energy = 100.0
        f.x, f.y = 250.0, 250.0
        f.standing_elev = 0.0
        f.z_layer = ZLayer.GROUND
        f.z_air_timer = 0
        f.z_mobility_cd = 0
        f.invuln_ticks = 0
        f.statuses.clear()
        f.driver.equipped_armors.clear()
    sim.arena.monsters.clear()
    sim.projectiles.clear()
    sim.vfx_queue.clear()
    return sim


def test_jump_and_fly_cooldowns_at_least_10s() -> None:
    # 1. Pool 定義冷卻全達 10s (200 ticks) 以上
    assert POWER_POOL["fire_bird"].active_cooldown >= 200
    assert POWER_POOL["killer_rabbit"].active_cooldown >= 200
    assert POWER_POOL["silent_eagle"].active_cooldown >= 200
    assert ARMOR_POOL["angel_wings"].special_cooldown >= 200
    assert ARMOR_POOL["bounce_staff"].special_cooldown >= 200

    # 2. Z_MOBILITY JUMP 與 FLY 冷卻 >= 200 ticks，且提早取消飛行不重置冷卻
    sim = _make_sim()
    jumper, flyer = sim.fighters[0], sim.fighters[1]
    jumper.driver.equipped_power = "killer_rabbit"
    flyer.driver.equipped_power = "silent_eagle"

    sim._execute_action(jumper, BotAction(action=ActionType.Z_MOBILITY))
    assert jumper.z_layer == ZLayer.AIR and jumper.z_mobility_kind == "JUMP"
    assert jumper.z_air_timer == 18
    assert jumper.z_mobility_cd >= 200

    # 空中不掉冷卻，落地後才開始扣冷卻
    cd_before_air = jumper.z_mobility_cd
    for _ in range(5):
        sim._update_fighter_tick(jumper, BotAction())
    assert jumper.z_air_timer > 0
    assert jumper.z_mobility_cd == cd_before_air
    sim._land_fighter_to_ground(jumper, allow_roof=True)
    sim._update_fighter_tick(jumper, BotAction())
    assert jumper.z_mobility_cd == cd_before_air - 1

    sim._execute_action(flyer, BotAction(action=ActionType.Z_MOBILITY))
    assert flyer.z_layer == ZLayer.AIR and flyer.z_mobility_kind == "FLY"
    assert flyer.z_air_timer == 46
    assert flyer.z_mobility_cd >= 220

    # 飛行中再按一次取消飛行：不得將冷卻洗短至 10s 以下
    sim._execute_action(flyer, BotAction(action=ActionType.Z_MOBILITY))
    assert flyer.z_mobility_kind == "FALL"
    assert flyer.z_mobility_cd >= 200


def test_roof_landing_unifies_to_ground_and_same_roof_melee_hits() -> None:
    sim = _make_sim()
    roof = Obstacle(
        id="test_roof", kind="BUILDING", x=250.0, y=250.0,
        width=16.0, height=16.0, is_high=True, elev_h=4.2,
    )
    sim.arena.obstacles.append(roof)
    sim._obs_version += 1

    # f0 走斜坡上屋頂；f1 飛上屋頂後降落
    f0, f1 = sim.fighters[0], sim.fighters[1]
    f0.x, f0.y, f0.standing_elev, f0.z_layer = 248.0, 250.0, 4.2, ZLayer.GROUND
    f1.x, f1.y, f1.standing_elev, f1.z_layer = 250.5, 250.0, 0.0, ZLayer.AIR
    f1.z_air_timer = 1
    f1.z_air_max = 10
    f1.z_mobility_kind = "FLY"

    sim._land_fighter_to_ground(f1, allow_roof=True)
    assert f1.z_layer == ZLayer.GROUND
    assert abs(f1.standing_elev - 4.2) < 0.05

    # 同屋頂面對面近戰必可命中，且 VFX 與 HIT_SPARK 高度皆為 4.2m
    f0.facing_x, f0.facing_y = 1.0, 0.0
    before_e = f1.energy
    sim._melee_hit(f0, 3.8, 15.0, Element.FIRE, push=1.0, style="SLASH")
    assert f1.energy < before_e

    slash_vfx = [v for v in sim.vfx_queue if v.get("kind") == "SLASH"]
    hit_vfx = [v for v in sim.vfx_queue if v.get("kind") == "HIT_SPARK"]
    assert slash_vfx and abs(slash_vfx[-1]["elev"] - 4.2) < 0.1
    assert hit_vfx and abs(hit_vfx[-1]["elev"] - 4.2) < 0.1


def test_jump_and_fly_dodge_flat_projectile() -> None:
    sim = _make_sim()
    shooter, target = sim.fighters[0], sim.fighters[1]
    shooter.x, shooter.y, shooter.facing_x, shooter.facing_y = 240.0, 250.0, 1.0, 0.0
    target.x, target.y = 246.0, 250.0

    # 目標起跳至弧線高點（elev ≈ 4.3m），平射子彈在 1.15m 從腳下飛過不命中
    target.z_layer = ZLayer.AIR
    target.z_mobility_kind = "JUMP"
    target.z_air_max = 14
    target.z_air_timer = 7  # prog = 0.5 -> peak 4.3m
    sim._spawn_projectile(shooter, 20.0, Element.NONE, is_3d=False, speed=2.0, max_range=16.0)
    before = target.energy
    for _ in range(6):
        sim._update_projectiles()
    assert target.energy == before

    # 目標回地面，平射子彈正常命中
    sim.projectiles.clear()
    target.z_layer = ZLayer.GROUND
    target.z_air_timer = 0
    sim._spawn_projectile(shooter, 20.0, Element.NONE, is_3d=False, speed=2.0, max_range=16.0)
    for _ in range(6):
        sim._update_projectiles()
    assert target.energy < before


def test_3d_projectile_respects_vertical_hitbox() -> None:
    sim = _make_sim()
    shooter, target = sim.fighters[0], sim.fighters[1]
    shooter.x, shooter.y, shooter.facing_x, shooter.facing_y = 240.0, 250.0, 1.0, 0.0
    target.x, target.y = 248.0, 250.0

    # 地面目標未閃避時，3D 投射物正常命中
    sim._spawn_projectile(shooter, 18.0, Element.NONE, is_3d=True, speed=2.0, max_range=18.0)
    before = target.energy
    for _ in range(6):
        sim._update_projectiles()
    assert target.energy < before

    # 若子彈在 8.5m 高空水平飛過，地面目標不應被「無限高圓柱」憑空打中
    sim.projectiles.clear()
    after_first = target.energy
    sim.projectiles.append(
        Projectile(
            id="high_3d", owner_id=shooter.id, x=244.0, y=250.0, z_layer=ZLayer.AIR,
            vx=2.0, vy=0.0, is_3d=True, damage=25.0, element=Element.NONE,
            push_force=1.0, ttl_ticks=8, radius=0.6, elev=8.5, vz=0.0,
        )
    )
    for _ in range(6):
        sim._update_projectiles()
    assert target.energy == after_first


def test_roof_flat_projectile_clears_low_obstacle_and_skips_ground_monster() -> None:
    sim = _make_sim()
    low_box = Obstacle(
        id="low_crate", kind="CRATE", x=245.0, y=250.0,
        width=2.0, height=2.0, is_high=False, elev_h=1.5,
    )
    sim.arena.obstacles.append(low_box)
    sim._obs_version += 1

    mon = Monster(
        id="m1", kind="MELEE", element=Element.NONE, x=248.0, y=250.0,
        hp=50.0, max_hp=50.0, is_boss=False, atk=8.0, reward_coins=2,
    )
    sim.arena.monsters.append(mon)

    shooter, target = sim.fighters[0], sim.fighters[1]
    shooter.x, shooter.y, shooter.standing_elev = 240.0, 250.0, 4.2
    shooter.facing_x, shooter.facing_y = 1.0, 0.0
    target.x, target.y, target.standing_elev = 252.0, 250.0, 4.2

    # 屋頂 (4.2m) 平射子彈在 5.35m 飛過：越過 1.5m 矮箱、不打地面野怪、準確打中對面 4.2m 屋頂目標
    sim._spawn_projectile(shooter, 20.0, Element.NONE, is_3d=False, speed=2.0, max_range=20.0)
    before_tgt = target.energy
    for _ in range(10):
        sim._update_projectiles()
    assert mon.hp == 50.0
    assert target.energy < before_tgt


def test_warning_ring_snaps_to_roof_elevation() -> None:
    sim = _make_sim()
    roof = Obstacle(
        id="tall_roof", kind="BUILDING", x=260.0, y=260.0,
        width=12.0, height=12.0, is_high=True, elev_h=8.4,
    )
    sim.arena.obstacles.append(roof)
    sim._obs_version += 1

    sim._emit_vfx({"kind": "WARNING_RING", "x": 260.0, "y": 260.0, "z": 0, "r": 4.0, "ttl": 10, "max_ttl": 10})
    assert abs(sim.vfx_queue[-1]["elev"] - 8.4) < 0.05


if __name__ == "__main__":
    test_jump_and_fly_cooldowns_at_least_10s()
    test_roof_landing_unifies_to_ground_and_same_roof_melee_hits()
    test_jump_and_fly_dodge_flat_projectile()
    test_3d_projectile_respects_vertical_hitbox()
    test_roof_flat_projectile_clears_low_obstacle_and_skips_ground_monster()
    test_warning_ring_snaps_to_roof_elevation()
    print("ALL VERTICAL COMBAT TESTS PASSED!")
