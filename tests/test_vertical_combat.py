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


def test_all_map_ramps_climb_descend_and_los() -> None:
    """驗證全地圖每一座樓梯／斜坡都能完整走上高台／屋頂、走回原層，且側邊不穿牆、登頂視線不被腳下高台遮擋。"""
    sim = _make_sim()
    f = sim.fighters[0]
    ramps = [o for o in sim.arena.obstacles if o.kind == "RAMP" and o.ramp_dir]
    assert len(ramps) >= 10, f"expected >= 10 ramps on map, got {len(ramps)}"

    dir_vec = {"E": (1.0, 0.0), "W": (-1.0, 0.0), "S": (0.0, 1.0), "N": (0.0, -1.0)}
    for r in ramps:
        dx, dy = dir_vec[r.ramp_dir]
        span = r.width if dx != 0 else r.height
        # 從斜坡底端往頂端（穿過銜接高台至少 2.5m）持續行走
        lead = 1.0 if r.base_elev < 0.1 else -0.3
        start_x = r.x - dx * (span * 0.5 + lead)
        start_y = r.y - dy * (span * 0.5 + lead)
        f.x, f.y = start_x, start_y
        f.z_layer = ZLayer.GROUND
        f.z_air_timer = 0
        f.standing_elev = r.base_elev
        for _ in range(40):
            sim._displace_fighter(f, dx * 0.42, dy * 0.42)
        assert f.standing_elev >= r.elev_h - 0.12, (
            f"Ramp {r.id} ({r.ramp_dir}, {r.base_elev}->{r.elev_h}) stuck at elev={f.standing_elev:.2f} pos=({f.x:.2f},{f.y:.2f})"
        )
        # 站上高台後，腳下高台不可遮擋朝前方的 3D 視線
        assert not sim._line_blocked_by_obstacle(
            f.x, f.y, f.x + dx * 6.0, f.y + dy * 6.0, high_only=True, ray_elev=f.standing_elev
        ), f"LOS blocked by own platform after climbing {r.id}"

        # 反向走下樓梯回 base_elev
        for _ in range(45):
            sim._displace_fighter(f, -dx * 0.42, -dy * 0.42)
        assert f.standing_elev <= r.base_elev + 0.25, (
            f"Ramp {r.id} failed to descend back to {r.base_elev}, got {f.standing_elev:.2f}"
        )

        # 側邊防穿牆：站在地面 (0m) 從高端側面硬擠 4.2m 樓梯必須被阻擋
        if r.base_elev < 0.1 and r.elev_h >= 3.8:
            side_x = -dy
            side_y = dx
            half_cross = (r.height if dx != 0 else r.width) * 0.5
            high_x = r.x + dx * (span * 0.35) + side_x * (half_cross + 0.5)
            high_y = r.y + dy * (span * 0.35) + side_y * (half_cross + 0.5)
            assert sim._is_blocked(high_x, high_y, ZLayer.GROUND, standing_elev=0.0), (
                f"High side of ramp {r.id} should block ground fighter!"
            )


def test_mole_claws_untargetable_and_sacred_dance_inherits_element_armor() -> None:
    """驗證鼴鼠爪潛影突進(0耗能+不可選中穿過投射物)、墜擊不可選中，以及神聖之舞繼承元素與武裝加成+不可選中。"""
    sim = _make_sim()
    f, enemy = sim.fighters[0], sim.fighters[1]
    f.x, f.y, f.facing_x, f.facing_y = 240.0, 250.0, 1.0, 0.0
    f.driver.equipped_armors = ["mole_claws"]
    f.finisher_slots_energy = 0.0
    f.armor_special_cd = 0

    # 1. 鼴鼠爪 0 必殺槽進入持續型不可選中狀態（原地啟動不強制瞬移、自由高速移動、不可選中穿彈、潛行期間不掉冷卻、出手破土傷害）
    sim._execute_action(f, BotAction(action=ActionType.ARMOR_SPECIAL))
    assert abs(f.x - 240.0) < 0.01, "mole_claws should enter duration state, not instant blink"
    assert f.untargetable_ticks == 36
    assert f.glide is not None and f.glide.speed_bonus >= 0.4 and f.glide.ignore_low is True
    cd_start = f.armor_special_cd
    assert cd_start >= 100

    # 潛行期間自由移動且不掉武裝冷卻，敵方子彈穿透不扣血
    sim._update_fighter_tick(f, BotAction())
    assert f.armor_special_cd == cd_start, "armor_special_cd should pause while untargetable burrow is active"
    sim._move_fighter(f, 1.0, 0.0)
    assert f.x > 240.8

    enemy.x, enemy.y, enemy.facing_x, enemy.facing_y = f.x + 2.5, f.y, -1.0, 0.0
    before_e = f.energy
    sim._spawn_projectile(enemy, 30.0, Element.FIRE, is_3d=True, speed=1.5, max_range=12.0)
    for _ in range(6):
        sim._update_projectiles()
    assert f.energy == before_e, "Untargetable fighter should not be hit by projectiles"

    # 主動普攻立即破土解除不可選中，並對周圍敵人造成破土 AoE
    enemy_before = enemy.energy
    sim._execute_action(f, BotAction(action=ActionType.ATTACK))
    assert f.untargetable_ticks == 0
    assert f.glide is None
    assert enemy.energy < enemy_before


def test_surf_and_glide_skills_without_untargetable() -> None:
    """驗證流水衝浪／永凍迴旋／水蛟奔騰／鐵御衝撞皆走通用 GlideState 持續滑行，且不賦予不可選中。"""
    sim = _make_sim()
    f, enemy = sim.fighters[0], sim.fighters[1]
    f.x, f.y, f.facing_x, f.facing_y = 240.0, 250.0, 1.0, 0.0
    enemy.x, enemy.y = 244.0, 250.0
    f.driver.equipped_finishers = ["tidal_surf"]
    f.finisher_slots_energy = 2.0
    f.pending_finisher_id = "tidal_surf"
    f.pending_finisher_ticks = 40
    sim._execute_finisher_stage2(f, BotAction(action=ActionType.ATTACK, target_x=enemy.x, target_y=enemy.y))
    assert f.glide is not None and f.glide.ticks == 30 and f.glide.auto_forward is True
    assert f.untargetable_ticks == 0, "tidal_surf should NOT grant untargetable"
    enemy_before = enemy.energy
    start_x = f.x
    for _ in range(8):
        sim._update_fighter_tick(f, BotAction())
    assert f.x > start_x + 4.0, "tidal_surf should auto-glide forward smoothly"
    assert enemy.energy < enemy_before, "tidal_surf contact wave should damage enemy"

    # 水蛟奔騰（Power Active）走同一套滑行，無不可選中
    f.glide = None
    f.driver.equipped_power = "water_dragon"
    f.power_active_cd = 0
    sim._execute_action(f, BotAction(action=ActionType.POWER_ACTIVE))
    assert f.glide is not None and f.glide.ticks == 24 and f.untargetable_ticks == 0

    # 鐵御衝撞（Power Active）走同一套滑行，帶霸體但無不可選中
    f.glide = None
    f.driver.equipped_power = "absolute_iron"
    f.power_active_cd = 0
    sim._execute_action(f, BotAction(action=ActionType.POWER_ACTIVE))
    assert f.glide is not None and f.glide.ticks == 20 and f.super_armor_ticks >= 20 and f.untargetable_ticks == 0

    # 2. 神聖之舞繼承元素盔甲與武裝加成，並於亂舞期間不可選中
    f.untargetable_ticks = 0
    f.driver.equipped_armors = []
    f.driver.equipped_finishers = ["sacred_dance"]
    f.finisher_slots_energy = 2.0
    f.pending_finisher_id = "sacred_dance"
    f.pending_finisher_ticks = 40
    sim.pending_strikes.clear()
    sim._execute_finisher_stage2(f, BotAction(action=ActionType.ATTACK, target_x=enemy.x, target_y=enemy.y))
    bare_dmg = [s for s in sim.pending_strikes if s.get("kind") == "DANCE_SLASH"][0]["damage"]

    f.untargetable_ticks = 0
    f.driver.armor_slots = 2
    f.driver.equipped_armors = ["fire_armor", "mole_claws"]
    f.pending_finisher_id = "sacred_dance"
    f.pending_finisher_ticks = 40
    sim.pending_strikes.clear()
    sim._execute_finisher_stage2(f, BotAction(action=ActionType.ATTACK, target_x=enemy.x, target_y=enemy.y))
    assert f.untargetable_ticks >= 10
    dance_strikes = [s for s in sim.pending_strikes if s.get("kind") == "DANCE_SLASH"]
    assert len(dance_strikes) == 4
    assert all(s["element"] == Element.FIRE for s in dance_strikes)
    assert dance_strikes[0]["damage"] > bare_dmg * 1.25

    # 3. 幻想墜擊：一段躍空選點全程不可選中、二段墜落期間不可選中、落地砸擊瞬間解除不可選中
    f.untargetable_ticks = 0
    f.finisher_cd = 0
    f.finisher_slots_energy = 2.0
    f.driver.equipped_finishers = ["fantasy_drop"]
    sim._execute_action(f, BotAction(action=ActionType.FINISHER, slot_index=0))
    assert f.pending_finisher_id == "fantasy_drop"
    assert f.untargetable_ticks > 0, "Stage 1 jump-air prep should be untargetable"
    for _ in range(10):
        sim._update_fighter_tick(f, BotAction())
    assert f.untargetable_ticks > 0, "Should stay untargetable throughout Stage 1 airborne aim"
    sim._execute_finisher_stage2(f, BotAction(action=ActionType.ATTACK, target_x=enemy.x, target_y=enemy.y))
    assert f.untargetable_ticks >= 6
    for _ in range(6):
        sim.step()
    assert f.untargetable_ticks == 0, "Should become targetable immediately upon DROP_SLAM landing"


def test_casual_bot_registry_and_multi_human_controls() -> None:
    """驗證 CasualBot 可正常決策、preset_roster 含 CasualBot，以及多真人 set_human_controls 與獨立操作。"""
    from pathlib import Path
    from arena.bot_registry import BotRegistry
    from bots.sample_bots import CasualBot

    sim = _make_sim()
    cb = CasualBot("CasualTest", seed=7)
    obs = sim.build_observation(sim.fighters[0])
    act = cb.decide(obs)
    assert isinstance(act, BotAction)

    reg = BotRegistry(Path(__file__).resolve().parent.parent)
    roster = reg.preset_roster(6)
    assert len(roster) == 6
    assert any(e.builtin_kind == "CasualBot" for e in roster)

    sim.set_human_controls({"f_1"})
    assert sim.fighter_by_id["f_1"].is_human_controlled is True
    assert sim.fighter_by_id["f_2"].is_human_controlled is False

    sim.set_human_controls({"f_1", "f_2"})
    assert sim.fighter_by_id["f_1"].is_human_controlled is True
    assert sim.fighter_by_id["f_2"].is_human_controlled is True

    x1_before = sim.fighter_by_id["f_1"].x
    x2_before = sim.fighter_by_id["f_2"].x
    sim.fighter_by_id["f_1"].x, sim.fighter_by_id["f_1"].y = 240.0, 250.0
    sim.fighter_by_id["f_2"].x, sim.fighter_by_id["f_2"].y = 260.0, 250.0
    x1_before, x2_before = sim.fighter_by_id["f_1"].x, sim.fighter_by_id["f_2"].x
    sim.submit_human_action("f_1", BotAction(move_x=1.0, move_y=0.0, aim_x=1.0, aim_y=0.0))
    sim.submit_human_action("f_2", BotAction(move_x=-1.0, move_y=0.0, aim_x=-1.0, aim_y=0.0))
    sim.step()
    assert sim.fighter_by_id["f_1"].x > x1_before
    assert sim.fighter_by_id["f_2"].x < x2_before


def test_multi_room_isolation() -> None:
    """驗證 RoomManager 多房間隔離與安全關閉釋放。"""
    import server

    ctrl_a = server.ROOMS.get_or_create("ROOM_A")
    ctrl_b = server.ROOMS.get_or_create("ROOM_B")
    assert ctrl_a is not None and ctrl_b is not None
    assert ctrl_a is not ctrl_b
    assert ctrl_a.sim is not ctrl_b.sim

    ctrl_a.reset(num_fighters=2, enter_draft=False)
    assert len(ctrl_a.sim.fighters) == 2
    assert len(ctrl_b.sim.fighters) == 6

    server.ROOMS.close_room("ROOM_A")
    server.ROOMS.close_room("ROOM_B")
    server.ROOMS.close_room("default")
    server.SHARED_REGISTRY.stop_background_sync()


if __name__ == "__main__":
    test_jump_and_fly_cooldowns_at_least_10s()
    test_roof_landing_unifies_to_ground_and_same_roof_melee_hits()
    test_jump_and_fly_dodge_flat_projectile()
    test_3d_projectile_respects_vertical_hitbox()
    test_roof_flat_projectile_clears_low_obstacle_and_skips_ground_monster()
    test_warning_ring_snaps_to_roof_elevation()
    test_all_map_ramps_climb_descend_and_los()
    test_mole_claws_untargetable_and_sacred_dance_inherits_element_armor()
    test_surf_and_glide_skills_without_untargetable()
    test_casual_bot_registry_and_multi_human_controls()
    test_multi_room_isolation()
    print("ALL VERTICAL COMBAT TESTS PASSED!")
