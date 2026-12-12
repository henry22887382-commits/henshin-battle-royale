from __future__ import annotations

import math
import unittest

from bots.sample_bots import create_default_bot_roster
from engine.models import (
    ActionType,
    AttackMode,
    BotAction,
    Element,
    FormState,
    Monster,
    Obstacle,
    StatusType,
    TerrainPatch,
    ZLayer,
)
from engine.pools import ARMOR_POOL, FINISHER_POOL, POWER_POOL
from engine.simulation import GameSimulation, RETRANSFORM_THRESHOLD


class TestGameEngine(unittest.TestCase):
    def test_full_three_pools_registered(self) -> None:
        self.assertEqual(len(POWER_POOL), 24)
        self.assertEqual(len(ARMOR_POOL), 28)
        self.assertEqual(len(FINISHER_POOL), 16)

    def test_human_revert_retransform_threshold_and_elimination(self) -> None:
        sim = GameSimulation(num_fighters=2, seed=1, human_delay_ticks=0)
        f1, f2 = sim.fighters[0], sim.fighters[1]
        f1.x, f1.y = 50.0, 50.0
        f2.x, f2.y = 51.0, 50.0

        # 能量歸零強制退回肉身
        sim._apply_damage(f1, 200.0, f2, Element.NONE)
        self.assertEqual(f1.form, FormState.HUMAN)
        self.assertEqual(f1.energy, 0.0)

        # 低於 60% 無法變身
        f1.energy = RETRANSFORM_THRESHOLD - 5.0
        sim._execute_action(f1, BotAction(action=ActionType.TRANSFORM))
        self.assertEqual(f1.form, FormState.HUMAN)

        # 達 60% 可變身、具無敵幀且回滿必殺槽
        f1.finisher_slots_energy = 0.0
        f1.energy = RETRANSFORM_THRESHOLD
        sim._execute_action(f1, BotAction(action=ActionType.TRANSFORM))
        self.assertEqual(f1.form, FormState.TRANSFORMED)
        self.assertGreater(f1.invuln_ticks, 0)
        self.assertEqual(f1.finisher_slots_energy, f1.max_finisher_slots_energy)

        # 肉身受擊立即淘汰且勝者奪取持有物（金幣不掉落）
        f1.form = FormState.HUMAN
        f1.invuln_ticks = 0
        f1.coins = 99
        f1_power = f1.driver.equipped_power
        sim._apply_damage(f1, 1.0, f2, Element.NONE)
        self.assertEqual(f1.form, FormState.ELIMINATED)
        self.assertEqual(f2.kills, 1)
        self.assertIn(f1_power, f2.bag_powers)
        self.assertNotEqual(f2.coins, 20 + 99)

    def test_switch_armor_interrupted_and_stunned(self) -> None:
        sim = GameSimulation(num_fighters=2, seed=2, human_delay_ticks=0)
        f1, f2 = sim.fighters[0], sim.fighters[1]
        f1.driver.equipped_armors = ["reinforce_armor"]
        f1.bag_armors.append("pew_bow")

        sim._execute_action(f1, BotAction(action=ActionType.SWAP_ARMOR, item_id="pew_bow", slot_index=0))
        self.assertGreater(f1.switching_ticks, 0)

        sim._apply_damage(f1, 5.0, f2, Element.NONE)
        self.assertEqual(f1.switching_ticks, 0)
        self.assertIn(StatusType.STUN, f1.statuses)

    def test_swap_power_forces_human_revert(self) -> None:
        sim = GameSimulation(num_fighters=2, seed=3, human_delay_ticks=0)
        f1 = sim.fighters[0]
        f1.bag_powers.append("absolute_iron")
        sim._execute_action(f1, BotAction(action=ActionType.SWAP_POWER, item_id="absolute_iron"))
        self.assertEqual(f1.driver.equipped_power, "absolute_iron")
        self.assertEqual(f1.form, FormState.HUMAN)

    def test_z_layer_evasion_and_element_reactions(self) -> None:
        sim = GameSimulation(num_fighters=2, seed=4, human_delay_ticks=0)
        f1, f2 = sim.fighters[0], sim.fighters[1]
        f1.x, f1.y = 40.0, 40.0
        f2.x, f2.y = 41.5, 40.0
        f2.driver.equipped_armors = ["reinforce_armor"]
        f2.z_layer = ZLayer.AIR
        f2.energy = 100.0

        # 地面近戰無法命中高 Z 軸單位
        sim._aoe_hit(f1, 41.5, 40.0, 3.0, 20.0, Element.NONE, is_3d=False)
        self.assertEqual(f2.energy, 100.0)

        # 水地形 + 電元素觸發麻痺
        f2.z_layer = ZLayer.GROUND
        sim.arena.terrains.append(TerrainPatch("t_w", "WATER", 41.5, 40.0, 4.0, ttl_ticks=100))
        sim._trigger_element_on_area(41.5, 40.0, 3.0, Element.ELECTRIC)
        self.assertIn(StatusType.PARALYZE, f2.statuses)

    def test_defend_freeze_shatter_and_holy_armor_cleanse(self) -> None:
        sim = GameSimulation(num_fighters=2, seed=5, human_delay_ticks=0)
        f1, f2 = sim.fighters[0], sim.fighters[1]
        f1.driver.equipped_power = "water_dragon"
        f2.driver.equipped_power = "water_dragon"
        f2.driver.equipped_armors = ["reinforce_armor"]

        # 格擋顯著減傷
        f2.energy = 100.0
        sim._execute_action(f2, BotAction(action=ActionType.DEFEND))
        self.assertGreater(f2.defend_ticks, 0)
        sim._apply_damage(f2, 20.0, f1, Element.NONE)
        dmg_defending = 100.0 - f2.energy

        f2.defend_ticks = 0
        f2.energy = 100.0
        sim._apply_damage(f2, 20.0, f1, Element.NONE)
        dmg_normal = 100.0 - f2.energy
        self.assertLess(dmg_defending, dmg_normal)

        # 碎冰額外扣能
        f2.energy = 100.0
        f2.statuses[StatusType.FREEZE] = 30
        sim._apply_damage(f2, 20.0, f1, Element.NONE)
        dmg_shatter = 100.0 - f2.energy
        self.assertGreater(dmg_shatter, dmg_normal)
        self.assertNotIn(StatusType.FREEZE, f2.statuses)

        # 聖潔盔甲耗 0.5 必殺槽自動淨化異常
        f2.driver.equipped_armors = ["holy_armor"]
        f2.finisher_slots_energy = 1.0
        sim._apply_status(f2, StatusType.PARALYZE, 40)
        self.assertNotIn(StatusType.PARALYZE, f2.statuses)
        self.assertAlmostEqual(f2.finisher_slots_energy, 0.5)

    def test_wall_collision_wall_slam_and_destructible_obstacle(self) -> None:
        sim = GameSimulation(num_fighters=2, seed=6, human_delay_ticks=0)
        f1, f2 = sim.fighters[0], sim.fighters[1]
        f2.driver.equipped_power = "water_dragon"
        f2.driver.equipped_armors = ["reinforce_armor"]
        wall = Obstacle("test_wall", x=100.0, y=100.0, width=6.0, height=6.0, is_high=True, destructible=True, hp=20.0)
        sim.arena.obstacles.append(wall)

        # 擊退撞牆不可穿牆且觸發撞牆暈眩
        f2.x, f2.y = 95.5, 100.0
        sim._apply_damage(f2, 5.0, f1, Element.NONE, push_force=6.0, src_x=90.0, src_y=100.0)
        self.assertLess(f2.x, 97.0)
        self.assertIn(StatusType.STUN, f2.statuses)

        # 可破壞掩體受範圍攻擊擊碎
        sim._aoe_hit(f1, 100.0, 100.0, 4.0, 30.0, Element.NONE)
        self.assertNotIn(wall, sim.arena.obstacles)

    def test_observation_includes_obstacles_and_terrains(self) -> None:
        sim = GameSimulation(num_fighters=2, seed=7, human_delay_ticks=0)
        obs = sim.build_observation(sim.fighters[0])
        self.assertIn("visible_obstacles", obs)
        self.assertIn("visible_terrains", obs)
        self.assertIn("has_z_mobility", obs["self"])

    def test_god_time_count_freezes_time(self) -> None:
        sim = GameSimulation(num_fighters=2, seed=8, human_delay_ticks=0)
        f1 = sim.fighters[0]
        f1.driver.equipped_finishers = ["god_time_count"]
        f1.finisher_slots_energy = 2.0
        sim._execute_action(f1, BotAction(action=ActionType.FINISHER, slot_index=0))
        self.assertEqual(f1.pending_finisher_id, "god_time_count")
        sim._execute_action(f1, BotAction(action=ActionType.ATTACK))
        self.assertEqual(sim.time_freeze_owner, f1.id)
        self.assertEqual(sim.time_freeze_ticks, 246)

    def test_strangle_slam_grab_does_not_crash(self) -> None:
        # 回歸：抓取命中時曾以錯誤關鍵字 ignore_defense 呼叫 _apply_damage 而丟 TypeError，整場中止
        sim = GameSimulation(num_fighters=2, seed=8, human_delay_ticks=0)
        f1, f2 = sim.fighters[0], sim.fighters[1]
        f2.x, f2.y = f1.x + f1.facing_x * 1.0, f1.y + f1.facing_y * 1.0
        f1.driver.equipped_finishers = ["strangle_slam"]
        f1.finisher_slots_energy = 2.0
        f2.invuln_ticks = 0
        sim._execute_action(f1, BotAction(action=ActionType.FINISHER, slot_index=0, aim_x=f1.facing_x, aim_y=f1.facing_y))
        self.assertEqual(f1.pending_finisher_id, "strangle_slam")
        # 第 2 段觸發抓取重摔（修正前此處拋 TypeError）
        sim._execute_action(f1, BotAction(action=ActionType.ATTACK, aim_x=f1.facing_x, aim_y=f1.facing_y))
        self.assertIsNone(f1.pending_finisher_id)
        self.assertIn(StatusType.STUN, f2.statuses)

    def test_detransform_and_speed_difference(self) -> None:
        sim = GameSimulation(num_fighters=2, seed=11, human_delay_ticks=0)
        f1 = sim.fighters[0]
        spd_trans = sim._compute_move_speed(f1)
        sim._execute_action(f1, BotAction(action=ActionType.DETRANSFORM))
        self.assertEqual(f1.form, FormState.HUMAN)
        spd_human = sim._compute_move_speed(f1)
        self.assertGreater(spd_trans, spd_human * 1.25)

    def test_elite_monsters_and_vending_cast_risk(self) -> None:
        sim = GameSimulation(num_fighters=2, seed=12, human_delay_ticks=0)
        elites = [m for m in sim.arena.monsters if m.is_elite]
        self.assertEqual(len(elites), 4)

        f1, f2 = sim.fighters[0], sim.fighters[1]
        vm = sim.arena.vending_machines[0]
        f1.x, f1.y = vm.x + 1.0, vm.y
        f1.coins = 50
        sim._execute_action(f1, BotAction(action=ActionType.INTERACT, interact_kind="DRAW_ITEM"))
        self.assertGreater(f1.casting_ticks, 0)
        # 操作販賣機期間受擊被打斷並暈眩
        sim._apply_damage(f1, 5.0, f2, Element.NONE)
        self.assertEqual(f1.casting_ticks, 0)
        self.assertIn(StatusType.STUN, f1.statuses)

    def test_weapon_range_spread_and_draft(self) -> None:
        sim = GameSimulation(num_fighters=2, seed=13, human_delay_ticks=0)
        f1 = sim.fighters[0]
        f1.driver.equipped_armors = ["clumsy_musket"]
        f1.attack_mode = AttackMode.ARMOR
        sim._execute_action(f1, BotAction(action=ActionType.ATTACK))
        self.assertEqual(len(sim.projectiles), 3)

        draft = sim.get_draft_state(f1.id)
        self.assertEqual(len(draft["cards"]), 3)
        chosen = draft["cards"][0]["id"]
        self.assertTrue(sim.select_draft_power(f1.id, chosen))
        self.assertEqual(f1.driver.equipped_power, chosen)

    def test_finisher_requires_slot_and_explicit_equip(self) -> None:
        sim = GameSimulation(num_fighters=2, seed=14, human_delay_ticks=0)
        f1 = sim.fighters[0]
        f1.driver.finisher_slots = 1
        f1.driver.equipped_finishers = ["final_impact"]
        f1.finisher_slots_energy = 2.0
        # 獲得新必殺先進背包，不可直接未裝備就施放槽位 1
        sim._grant_finisher(f1, "ki_fist")
        self.assertIn("ki_fist", f1.bag_finishers)
        self.assertEqual(len(f1.driver.equipped_finishers), 1)
        sim._execute_action(f1, BotAction(action=ActionType.FINISHER, slot_index=1))
        self.assertEqual(f1.finisher_slots_energy, 2.0)

        # 擴充至 2 槽後，必須經由 SWAP_FINISHER 切換讀條裝備進槽位 1 才能施放
        f1.driver.finisher_slots = 2
        sim._execute_action(f1, BotAction(action=ActionType.SWAP_FINISHER, item_id="ki_fist", slot_index=1))
        self.assertEqual(f1.switching_ticks, 6)
        for _ in range(6):
            sim._update_fighter_tick(f1, BotAction())
        self.assertEqual(f1.driver.equipped_finishers, ["final_impact", "ki_fist"])
        sim._execute_action(f1, BotAction(action=ActionType.FINISHER, slot_index=1))
        self.assertLess(f1.finisher_slots_energy, 2.0)

    def test_apm_cap_and_ice_sliding(self) -> None:
        sim = GameSimulation(num_fighters=2, seed=15, human_delay_ticks=0)
        f1 = sim.fighters[0]
        f1.x, f1.y = 250.0, 250.0
        # 連續 10 個 Tick 狂按切換攻擊模式，應在超過每秒 6 次後觸發 APM 節流
        for _ in range(10):
            sim.tick += 1
            sim._update_fighter_tick(f1, BotAction(action=ActionType.SWITCH_ATTACK_MODE))
        self.assertGreaterEqual(f1.apm_throttled_count, 4)

        # ICE 地形滑行慣性測試：加速後放開方向鍵仍應繼續滑行一段距離
        sim.arena.obstacles.clear()
        sim.arena.terrains.append(TerrainPatch("ice_test", "ICE", 250.0, 250.0, 12.0, ttl_ticks=200))
        f1.x, f1.y = 250.0, 250.0
        for _ in range(6):
            sim._move_fighter(f1, 1.0, 0.0)
        x_after_accel = f1.x
        sim._move_fighter(f1, 0.0, 0.0)
        self.assertGreater(f1.x, x_after_accel)

    def test_steam_vision_block_wind_fire_and_armor_combos(self) -> None:
        sim = GameSimulation(num_fighters=2, seed=16, human_delay_ticks=0)
        sim.arena.obstacles.clear()
        sim.arena.terrains.clear()
        f1, f2 = sim.fighters[0], sim.fighters[1]
        f1.driver.equipped_power = "fire_bird"
        f2.driver.equipped_power = "fire_bird"
        f1.x, f1.y = 240.0, 250.0
        f2.x, f2.y = 260.0, 250.0

        # 水火蒸發生成 STEAM 煙霧，遮蔽無透視視線
        sim.arena.terrains.append(TerrainPatch("w1", "WATER", 250.0, 250.0, 4.0, ttl_ticks=100))
        sim._trigger_element_on_area(250.0, 250.0, 3.0, Element.FIRE)
        self.assertTrue(any(t.kind == "STEAM" for t in sim.arena.terrains))
        obs = sim.build_observation(f1)
        self.assertEqual(len(obs["visible_fighters"]), 0)

        # WIND 吹過 FIRE 會蔓延引燃鄰近 GRASS
        sim.arena.terrains.clear()
        sim.arena.terrains.append(TerrainPatch("f1", "FIRE", 200.0, 200.0, 3.0, ttl_ticks=100))
        sim.arena.terrains.append(TerrainPatch("g1", "GRASS", 208.0, 200.0, 3.0, ttl_ticks=-1))
        sim._trigger_element_on_area(200.0, 200.0, 4.0, Element.WIND)
        self.assertTrue(all(t.kind == "FIRE" for t in sim.arena.terrains))

        # 多槽 Armor 組合協同效果
        f1.driver.armor_slots = 2
        f1.driver.equipped_armors = ["flamethrower", "holy_armor"]
        combos = sim._armor_combo_names(f1)
        self.assertIn("攻守一體", combos)

    def test_divine_judgment_delay_assassin_los_and_bot_draft(self) -> None:
        from bots.sample_bots import SimpleTacticalBot

        bot = SimpleTacticalBot("SimpleTest", seed=1)
        sim = GameSimulation(
            num_fighters=2,
            seed=17,
            human_delay_ticks=0,
            bot_factories=[(bot.name, bot.decide), ("Dummy", lambda _o: BotAction())],
        )
        f1, f2 = sim.fighters[0], sim.fighters[1]
        # Bot 開局應已完成海克斯選卡
        self.assertIn(f1.driver.equipped_power, sim.draft_options.get(f1.id, [f1.driver.equipped_power]))

        # 聖裁兩段式：一段賦予 5x 透視倒數，二段建立延遲落雷預警
        f1.driver.equipped_finishers = ["divine_judgment"]
        f1.finisher_slots_energy = 2.0
        sim._perform_finisher(f1, 0)
        self.assertEqual(f1.xray_boost_ticks, 70)
        self.assertGreaterEqual(sim._vision_radius(f1), 120.0)
        self.assertGreaterEqual(sim._has_xray(f1), sim._vision_radius(f1) - 1e-6)
        sim._perform_finisher(f1, 0)
        self.assertEqual(len(sim.pending_strikes), 1)
        # 背後視野應小於身前視野
        self.assertLess(sim._directional_vision(f1, -f1.facing_x, -f1.facing_y, 26.0), 20.0)

        # 暗殺心法：敵人背對我方（視線外）時觸發瞬移背刺（兩段式：E 裝備 → 左鍵釋放）
        sim.arena.obstacles.clear()
        f1.x, f1.y = 250.0, 250.0
        f2.x, f2.y = 258.0, 250.0
        f2.facing_x, f2.facing_y = 1.0, 0.0  # f2 面向右，f1 在其身後
        f1.driver.equipped_finishers = ["assassin_art"]
        f1.finisher_slots_energy = 2.0
        f1.finisher_cd = 0
        e_before = f2.energy
        sim._perform_finisher(f1, 0)
        sim._execute_action(f1, BotAction(action=ActionType.ATTACK))
        self.assertLess(f2.energy, e_before)
        self.assertLess(math.hypot(f1.x - f2.x, f1.y - f2.y), 4.0)
        self.assertEqual(f1.dash_kind, "BLINK")

    def test_player_mode_render_snapshot_fog_of_war(self) -> None:
        from bots.sample_bots import SimpleTacticalBot

        b1 = SimpleTacticalBot("P1", seed=1)
        sim = GameSimulation(
            num_fighters=2,
            seed=18,
            human_delay_ticks=0,
            bot_factories=[(b1.name, b1.decide), ("P2", lambda _o: BotAction())],
            skip_draft_ids={"f_1"},
        )
        f1, f2 = sim.fighters[0], sim.fighters[1]
        # f_1 保留給玩家選卡，不應被 Bot 預先扣光初始金幣
        self.assertEqual(f1.coins, 20)

        sim.arena.obstacles.clear()
        sim.arena.terrains.clear()
        f1.driver.equipped_power = "fire_bird"
        f2.driver.equipped_power = "fire_bird"
        f1.x, f1.y = 200.0, 250.0
        f2.x, f2.y = 220.0, 250.0

        # 無阻擋時在 36m 視野內可見
        snap_clear = sim.get_render_snapshot(viewer_id=f1.id)
        self.assertTrue(snap_clear["fog_of_war"]["enabled"])
        f2_clear = next(x for x in snap_clear["fighters"] if x["id"] == f2.id)
        self.assertTrue(f2_clear["visible"])

        # 中間放置高掩體後，玩家快照應阻攔 f2 的可見性與座標
        sim.arena.obstacles.append(Obstacle("wall_block", 210.0, 250.0, 4.0, 12.0, is_high=True))
        snap_blocked = sim.get_render_snapshot(viewer_id=f1.id)
        f2_blocked = next(x for x in snap_blocked["fighters"] if x["id"] == f2.id)
        self.assertFalse(f2_blocked["visible"])
        self.assertEqual(f2_blocked["power"], "???")

        # 驗證快照深拷貝防污染與持續移動/離散指令 FIFO 不被 NONE 覆蓋
        snap_before = sim.get_render_snapshot()
        sim.arena.grid_status[0][0] = "DROPPED"
        self.assertNotEqual(snap_before["grid_status"][0][0], "DROPPED")

        sim.set_human_control(f1.id)
        sim.submit_human_action(f1.id, BotAction(move_x=1.0, move_y=0.0, action=ActionType.DODGE))
        # 後續送來的移動封包（action=NONE）不應覆蓋排隊中的 DODGE，且 NaN 應被過濾
        sim.submit_human_action(f1.id, BotAction(move_x=float("nan"), move_y=0.0, action=ActionType.NONE))
        self.assertEqual(len(sim.human_action_queue[f1.id]), 1)
        self.assertEqual(sim.human_action_queue[f1.id][0].action, ActionType.DODGE)
        self.assertEqual(sim.human_move_state[f1.id][0], 0.0)

    def test_starter_gear_rooftop_landing_and_monster_ai(self) -> None:
        sim = GameSimulation(num_fighters=2, schedule_mode="STANDARD", seed=42)
        f1, f2 = sim.fighters[0], sim.fighters[1]
        # 1. 開局不白送武裝與必殺（需靠地圖探索、打怪與經濟抽獎取得）
        self.assertEqual(f1.driver.equipped_armors, [])
        self.assertEqual(f1.driver.equipped_finishers, [])
        self.assertEqual(sim.boss_spawn_tick, 8400)  # 10-15 分鐘標準節奏

        # 2. 跳躍/飛行能登上建築物屋頂並在滯空結束後穩穩站立於高處
        bld = next(o for o in sim.arena.obstacles if o.kind == "BUILDING")
        f1.x, f1.y = bld.x, bld.y
        f1.z_layer = ZLayer.AIR
        f1.z_air_timer = 1
        sim.step()
        self.assertEqual(f1.z_layer, ZLayer.AIR)
        self.assertGreater(f1.standing_elev, 5.0)

        # 3. 區域菁英怪具備主動追擊 AI 與烈焰震地紅圈技能
        elite = next(m for m in sim.arena.monsters if m.is_elite)
        f2.x, f2.y = elite.x + 6.0, elite.y
        elite.skill_cd = 0
        init_energy = f2.energy
        for _ in range(22):
            sim.step()
        self.assertIn(elite.ai_state, ("CHASE", "ATTACK"))
        self.assertLess(f2.energy, init_energy)

    def test_power_armor_finisher_wiring(self) -> None:
        sim = GameSimulation(num_fighters=2, schedule_mode="COMPACT", seed=123)
        f1, f2 = sim.fighters[0], sim.fighters[1]
        f1.x, f1.y = 50.0, 50.0
        f2.x, f2.y = 55.2, 50.0
        f1.facing_x, f1.facing_y = 1.0, 0.0

        # 1. 伸縮近戰範圍倍率
        f1.driver.equipped_power = "stretch"
        f1.attack_mode = AttackMode.BASIC
        sim._perform_attack(f1)
        self.assertGreaterEqual(f1.attack_anim_range, 5.5)  # 3.2 * 1.5 + 1.0 = 5.8

        # 2. 鐵甲抗推力 + 電路普攻感電 + 致命蛇異常延長
        f2.driver.equipped_power = "iron_shell"
        x_before = f2.x
        sim._apply_damage(f2, 5.0, f1, Element.NONE, push_force=4.0, src_x=f1.x, src_y=f1.y)
        self.assertLess(f2.x - x_before, 2.5)  # 4.0 * (1 - 0.55) = 1.8

        f1.driver.equipped_power = "circuit"
        f2.statuses.clear()
        sim._apply_damage(f2, 5.0, f1, Element.NONE, push_force=0.0, src_x=f1.x, src_y=f1.y)
        self.assertIn(StatusType.PARALYZE, f2.statuses)

        f1.driver.equipped_power = "deadly_snake"
        f2.statuses.clear()
        f2.driver.equipped_power = "fire_bird"
        sim._apply_status(f2, StatusType.POISON, 40, attacker=f1)
        self.assertGreater(f2.statuses[StatusType.POISON], 40)

        # 3. 閃現退回肉身重置 dodge_cd 與 power_active_cd
        f1.driver.equipped_power = "blink"
        f1.dodge_cd = 20
        f1.power_active_cd = 30
        sim._force_revert_to_human(f1, "測試")
        self.assertEqual(f1.dodge_cd, 0)
        self.assertEqual(f1.power_active_cd, 0)

        # 4. 混沌麒麟切換 Armor 觸發附魔 + 聖潔盔甲自動淨化 + 附魔必殺統一
        f1.form = FormState.TRANSFORMED
        f1.energy = 100.0
        f1.driver.equipped_power = "chaos_qilin"
        f1.bag_armors.append("stretch_spear")
        f1.enchant_charges = 0
        sim._complete_switch_equip(f1, {"kind": "ARMOR", "slot": 0, "item_id": "stretch_spear"})
        self.assertGreaterEqual(f1.enchant_charges, 1)

        f2.driver.equipped_armors = ["holy_armor"]
        f2.finisher_slots_energy = 1.0
        f2.statuses.clear()
        sim._apply_status(f2, StatusType.PARALYZE, 30)
        self.assertNotIn(StatusType.PARALYZE, f2.statuses)
        self.assertAlmostEqual(f2.finisher_slots_energy, 0.5, places=3)

        f1.driver.equipped_finishers = ["blazing_strike"]
        f1.finisher_slots_energy = 2.0
        f1.enchant_charges = 0
        f2.x, f2.y = 51.0, 50.0
        e2_before = f2.energy
        sim._perform_finisher(f1, 0)
        sim._execute_action(f1, BotAction(action=ActionType.ATTACK))
        self.assertEqual(f1.enchant_charges, 1)
        self.assertEqual(f1.enchant_element, Element.FIRE)
        self.assertEqual(f2.energy, e2_before)  # 純武器附魔，不直接 AoE

    def test_two_stage_finishers_and_recalibrated_ranges(self) -> None:
        sim = GameSimulation(num_fighters=2, schedule_mode="COMPACT", seed=202)
        f1, f2 = sim.fighters[0], sim.fighters[1]
        f1.x, f1.y = 20.0, 20.0
        f2.x, f2.y = 65.0, 20.0  # 45m away (within 65m divine_judgment X-ray snipe range)
        f1.facing_x, f1.facing_y = 1.0, 0.0
        f1.finisher_slots_energy = 2.0

        # 1. 聖裁兩段式：一段開 5× 透視，二段依瞄準點降下天罰落雷
        f1.driver.equipped_finishers = ["divine_judgment"]
        sim._perform_finisher(f1, 0, BotAction(action=ActionType.FINISHER))
        self.assertEqual(f1.pending_finisher_id, "divine_judgment")
        self.assertGreater(f1.xray_boost_ticks, 0)
        self.assertEqual(len(sim.pending_strikes), 0)

        sim._perform_finisher(f1, 0, BotAction(action=ActionType.FINISHER, target_x=65.0, target_y=20.0))
        self.assertIsNone(f1.pending_finisher_id)
        self.assertEqual(len(sim.pending_strikes), 1)
        self.assertAlmostEqual(sim.pending_strikes[0]["x"], 65.0, places=1)
        self.assertAlmostEqual(sim.pending_strikes[0]["r"], 8.5, places=1)

        # 2. 幻想墜擊兩段式：一段躍空，二段位移重砸
        sim.pending_strikes.clear()
        f1.finisher_cd = 0
        f1.finisher_slots_energy = 2.0
        f1.z_layer = ZLayer.GROUND
        f1.driver.equipped_finishers = ["fantasy_drop"]
        sim._perform_finisher(f1, 0, BotAction(action=ActionType.FINISHER))
        self.assertEqual(f1.pending_finisher_id, "fantasy_drop")
        self.assertEqual(f1.z_layer, ZLayer.AIR)
        sim._perform_finisher(f1, 0, BotAction(action=ActionType.FINISHER, target_x=28.0, target_y=20.0))
        self.assertIsNone(f1.pending_finisher_id)
        self.assertEqual(len(sim.pending_strikes), 1)
        self.assertEqual(sim.pending_strikes[0]["kind"], "DROP_SLAM")

        # 3. 氣功拳射程提升至 28m、必殺・拔刀（亂舞圈＋低血斬殺）、神聖之舞（指定圓圈多段亂舞）、流水衝浪（推動＋位移）
        sim.projectiles.clear()
        f1.finisher_cd = 0
        f1.finisher_slots_energy = 2.0
        f1.driver.equipped_finishers = ["ki_fist"]
        sim._perform_finisher(f1, 0, BotAction(action=ActionType.FINISHER))
        sim._execute_action(f1, BotAction(action=ActionType.ATTACK))
        self.assertEqual(len(sim.projectiles), 1)
        self.assertGreater(sim.projectiles[0].ttl_ticks, 10)  # 28 / 2.2 = 13 ticks

        # 必殺・拔刀：單段高速突進揮刀，打倒範圍內敵人（強制退回肉身，非多段亂舞）
        sim.pending_strikes.clear()
        f1.z_layer = ZLayer.GROUND
        f1.z_air_timer = 0
        f1.standing_elev = 0.0
        f1.x, f1.y = 50.0, 50.0
        f2.x, f2.y = 58.0, 50.0
        f2.form = FormState.TRANSFORMED
        f2.energy = 85.0
        f2.invuln_ticks = 0
        mob = Monster(id="test_mob_iaido", is_boss=False, x=59.0, y=50.0, hp=72.0, max_hp=72.0, atk=10.0, reward_coins=12, home_x=59.0, home_y=50.0)
        boss = Monster(id="test_boss_iaido", is_boss=True, kind="BOSS", x=60.0, y=50.0, hp=360.0, max_hp=360.0, atk=22.0, reward_coins=180, home_x=60.0, home_y=50.0)
        sim.arena.monsters.extend([mob, boss])
        f1.finisher_cd = 0
        f1.finisher_slots_energy = 2.0
        f1.driver.equipped_finishers = ["iaido_finisher"]
        sim._perform_finisher(f1, 0)
        sim._execute_action(f1, BotAction(action=ActionType.ATTACK, target_x=58.0, target_y=50.0))
        self.assertEqual(len(sim.pending_strikes), 0)
        self.assertGreater(f1.x, 54.0)
        self.assertEqual(f2.form, FormState.HUMAN)  # 命中即強制解除變身退回肉身
        self.assertLessEqual(mob.hp, 0.0)  # 一般怪物直接斬殺
        self.assertLess(boss.hp, 270.0)    # Boss 受到基礎傷 + 15% 最大生命額外傷害
        self.assertGreater(boss.hp, 0.0)   # 滿血 Boss 不會被一刀秒殺

        # 神聖之舞：指定圓圈多段亂舞
        sim.pending_strikes.clear()
        f1.finisher_cd = 0
        f1.finisher_slots_energy = 2.0
        f1.driver.equipped_finishers = ["sacred_dance"]
        sim._perform_finisher(f1, 0)
        sim._execute_action(f1, BotAction(action=ActionType.ATTACK, target_x=60.0, target_y=50.0))
        self.assertEqual(len(sim.pending_strikes), 4)
        self.assertAlmostEqual(sim.pending_strikes[0]["x"], 60.0, places=1)

        # 流水衝浪：持武器時仍保留位移與推動效果
        f1.x, f1.y = 50.0, 50.0
        f1.facing_x, f1.facing_y = 1.0, 0.0
        f1.driver.equipped_armors = ["finisher_sword"]
        f1.finisher_cd = 0
        f1.finisher_slots_energy = 2.0
        f1.driver.equipped_finishers = ["tidal_surf"]
        sim._perform_finisher(f1, 0)
        sim._execute_action(f1, BotAction(action=ActionType.ATTACK, target_x=56.0, target_y=50.0))
        self.assertGreater(f1.x, 53.0)
        self.assertEqual(f1.dash_kind, "DASH")

        # 武裝必殺（必殺劍）：一段進入 armor:finisher_sword + 指示射程 8.0m，二段左鍵依瞄準轉向突進斬擊
        f1.x, f1.y = 50.0, 50.0
        f1.facing_x, f1.facing_y = 1.0, 0.0
        f1.armor_special_cd = 0
        f1.finisher_slots_energy = 2.0
        sim._execute_action(f1, BotAction(action=ActionType.ARMOR_SPECIAL, slot_index=0))
        self.assertEqual(f1.pending_finisher_id, "armor:finisher_sword")
        self.assertAlmostEqual(sim._current_active_range(f1), 8.0, places=1)
        sim._execute_action(f1, BotAction(action=ActionType.ATTACK, target_x=50.0, target_y=58.0))
        self.assertIsNone(f1.pending_finisher_id)
        self.assertGreater(f1.facing_y, 0.9)
        self.assertGreater(f1.y, 52.0)

        # Power 主動（土龍岩壁）：一段進入 power:earth_dragon + 射程 10.0m，二段左鍵於指定落點造牆
        f1.driver.equipped_power = "earth_dragon"
        f1.x, f1.y = 50.0, 50.0
        f1.power_active_cd = 0
        obs_before = len(sim.arena.obstacles)
        sim._execute_action(f1, BotAction(action=ActionType.POWER_ACTIVE))
        self.assertEqual(f1.pending_finisher_id, "power:earth_dragon")
        self.assertAlmostEqual(sim._current_active_range(f1), 10.0, places=1)
        sim._execute_action(f1, BotAction(action=ActionType.ATTACK, target_x=58.0, target_y=50.0))
        self.assertIsNone(f1.pending_finisher_id)
        self.assertEqual(len(sim.arena.obstacles), obs_before + 1)
        self.assertAlmostEqual(sim.arena.obstacles[-1].x, 58.0, places=1)

        # 4. 元素盔甲不應把普攻改成發波，而是直接為普攻與武器附帶對應元素
        sim.projectiles.clear()
        f2.form = FormState.TRANSFORMED
        f2.energy = 100.0
        f1.z_layer = ZLayer.GROUND
        f1.x, f1.y = 50.0, 50.0
        f2.x, f2.y = 52.5, 50.0
        f1.driver.equipped_armors = ["fire_armor"]
        f1.attack_mode = AttackMode.BASIC
        f2.statuses.clear()
        sim._perform_attack(f1)
        self.assertEqual(len(sim.projectiles), 0)  # 不再發射 11m 投射物波
        self.assertIn(StatusType.BURN, f2.statuses)  # 普攻直接附帶火元素灼燒

        # 5. 肉身狀態也可以先切換／裝好 Armor 與 Finisher 道具
        f1.form = FormState.HUMAN
        f1.bag_armors = ["reinforce_armor"]
        f1.bag_finishers = ["final_impact"]
        sim._execute_action(f1, BotAction(action=ActionType.SWAP_ARMOR, slot_index=0, item_id="reinforce_armor"))
        self.assertEqual(f1.switching_ticks, 6)
        self.assertIsNotNone(f1.pending_switch_action)

        # 6. 立體機動高度分級：普通跳躍(JUMP)不可穿過 11m 高樓，飛行(FLY)可飛越並登頂；高地提供額外視野與跨層近戰保護
        bld = next(o for o in sim.arena.obstacles if o.kind == "BUILDING" and o.elev_h >= 8.0)
        self.assertTrue(sim._is_blocked(bld.x, bld.y, ZLayer.AIR, standing_elev=0.0, mobility_kind="JUMP"))
        self.assertFalse(sim._is_blocked(bld.x, bld.y, ZLayer.AIR, standing_elev=0.0, mobility_kind="FLY"))
        f1.standing_elev = 5.2
        self.assertGreater(sim._vision_radius(f1), 40.0)
        f2.standing_elev = 0.0
        f2.z_layer = ZLayer.GROUND
        f1.x, f1.y = 50.0, 50.0
        f2.x, f2.y = 51.0, 50.0
        e2_before = f2.energy
        sim._aoe_hit(f1, f1.x, f1.y, 4.0, 20.0, Element.NONE, is_3d=False)
        self.assertEqual(f2.energy, e2_before)  # 5.2m 高地平面近戰不可跨層打到地面

        # 7. 元素飛行道具應沿途／命中觸發地形反應（如噴火槍點燃草地、火弓引爆汽車）
        from engine.models import TerrainPatch, Device
        sim.arena.terrains.append(TerrainPatch("t_grass_proj", "GRASS", 56.0, 50.0, 3.0))
        car = Device("d_car_proj", "CAR", 60.0, 50.0, radius=2.6)
        sim.arena.devices.append(car)
        f1.z_layer = ZLayer.GROUND
        f1.standing_elev = 0.0
        f1.x, f1.y = 50.0, 50.0
        f1.facing_x, f1.facing_y = 1.0, 0.0
        sim._spawn_projectile(f1, 10.0, Element.FIRE, False, speed=2.0, max_range=14.0)
        for _ in range(7):
            sim._update_projectiles()
        grass_patch = next(t for t in sim.arena.terrains if t.id == "t_grass_proj")
        self.assertEqual(grass_patch.kind, "FIRE")
        self.assertTrue(car.triggered)

        # 8. 在高樓屋頂主動解除變身或能量歸零退肉身時，應穩穩留在屋頂上，不可掉下或傳送走
        f1.x, f1.y = bld.x, bld.y
        f1.standing_elev = bld.elev_h
        f1.z_layer = ZLayer.AIR
        f1.form = FormState.TRANSFORMED
        f1.detransform_cd = 0
        sim._execute_action(f1, BotAction(action=ActionType.DETRANSFORM))
        self.assertEqual(f1.form, FormState.HUMAN)
        self.assertAlmostEqual(f1.standing_elev, bld.elev_h, places=1)
        self.assertAlmostEqual(f1.x, bld.x, places=1)

        # 9. 怪物吃元素異常、具備多樣生態與元素掉落、受擊防風箏與重生動畫
        fire_mob = Monster(id="test_fire_mob", is_boss=False, kind="ELEMENTAL", element=Element.FIRE, x=50.0, y=50.0, hp=60.0, max_hp=60.0, atk=10.0, reward_coins=20, home_x=50.0, home_y=50.0)
        sim.arena.monsters.append(fire_mob)
        sim._damage_monster(fire_mob, 10.0, f1, Element.ICE, push_force=2.0, src_x=48.0, src_y=50.0)
        self.assertIn(StatusType.FREEZE, fire_mob.statuses)
        self.assertEqual(fire_mob.last_attacker_id, f1.id)
        self.assertGreater(fire_mob.aggro_ticks, 0)
        # 碎冰額外 1.45× 傷害
        hp_before_shatter = fire_mob.hp
        sim._damage_monster(fire_mob, 10.0, f1, Element.NONE)
        self.assertAlmostEqual(hp_before_shatter - fire_mob.hp, 14.5, places=1)
        # 重生倒數歸零時觸發 spawn_anim_ticks
        fire_mob.hp = 0.0
        fire_mob.respawn_ticks = 1
        sim._update_monsters()
        self.assertEqual(fire_mob.hp, fire_mob.max_hp)
        self.assertEqual(fire_mob.spawn_anim_ticks, 20)

        # 10. 方案三：觸發者自身對自己引發的水火蒸發只吃 30% 低自傷且免擊退、對電水導通免自麻
        f1.driver.equipped_power = "fire_bird"
        f2.driver.equipped_power = "fire_bird"
        f1.form = FormState.TRANSFORMED
        f2.form = FormState.TRANSFORMED
        f1.z_layer = ZLayer.GROUND
        f2.z_layer = ZLayer.GROUND
        f1.x, f1.y = 60.0, 60.0
        f2.x, f2.y = 61.0, 60.0
        f1.energy = 100.0
        f2.energy = 100.0
        f1.statuses.clear()
        f2.statuses.clear()
        sim.arena.terrains.append(TerrainPatch("t_water_self", "WATER", 60.5, 60.0, 3.0))
        sim._trigger_element_on_area(60.5, 60.0, 2.5, Element.ELECTRIC, owner_id=f1.id)
        self.assertNotIn(StatusType.PARALYZE, f1.statuses)
        self.assertIn(StatusType.PARALYZE, f2.statuses)
        sim._trigger_element_on_area(60.5, 60.0, 2.5, Element.FIRE, owner_id=f1.id)
        self.assertGreater(f1.energy, 95.0)  # 30% 低自傷 (3.6)
        self.assertLess(f2.energy, 90.0)     # 敵方吃滿 12.0 蒸發傷

        # 11. 伸縮槍 / 靈動鞭 / 必殺鐮刀應走近戰判定而非發波（靈動鞭可把空中敵人拉下）
        sim.projectiles.clear()
        f1.driver.equipped_armors = ["agile_whip"]
        f1.attack_mode = AttackMode.ARMOR
        f1.x, f1.y = 50.0, 50.0
        f1.facing_x, f1.facing_y = 1.0, 0.0
        f2.x, f2.y = 55.0, 50.0
        f2.z_layer = ZLayer.AIR
        f2.z_air_timer = 20
        sim._perform_attack(f1)
        self.assertEqual(len(sim.projectiles), 0)
        self.assertEqual(f2.z_layer, ZLayer.GROUND)

    def test_lullaby_sleeps_monster_and_ice_freeze_buildup_prevents_infinite_freeze(self) -> None:
        from engine.models import Monster
        sim = GameSimulation(num_fighters=2, seed=61)
        f1, f2 = sim.fighters[0], sim.fighters[1]
        for f in (f1, f2):
            f.form = FormState.TRANSFORMED
            f.energy = 100.0
            f.driver.equipped_power = "fire_bird"
            f.driver.equipped_armors = []
            f.statuses.clear()
        f1.x, f1.y = 80.0, 80.0
        f2.x, f2.y = 200.0, 200.0
        f1.driver.equipped_finishers = ["requiem_lullaby"]
        f1.finisher_cd = 0
        f1.finisher_slots_energy = 2.0

        mob = Monster(id="test_sleep_mob", is_boss=False, kind="ELEMENTAL", element=Element.FIRE, x=83.0, y=80.0, hp=100.0, max_hp=100.0, atk=10.0, reward_coins=20, home_x=83.0, home_y=80.0)
        sim.arena.monsters.append(mob)

        # 1. 安魂搖籃曲應使怪物進入睡眠（兩段式：E 裝備 → 左鍵釋放），且睡眠期間不可移動／攻擊
        sim._perform_finisher(f1, 0, BotAction(action=ActionType.FINISHER))
        sim._execute_action(f1, BotAction(action=ActionType.ATTACK))
        self.assertIn(StatusType.SLEEP, mob.statuses)
        mx0, my0 = mob.x, mob.y
        sim._update_monsters()
        self.assertEqual((mob.x, mob.y), (mx0, my0))

        # 2. 受擊驚醒暴擊（1.6x）並移除睡眠
        hp_before = mob.hp
        sim._damage_monster(mob, 10.0, f1, Element.NONE)
        self.assertNotIn(StatusType.SLEEP, mob.statuses)
        self.assertAlmostEqual(hp_before - mob.hp, 16.0, places=2)

        # 3. 冰凍值累積：單次 ICE 攻擊不會直接凍結，累積 3 次才凍結，碎冰後獲短暫抗凍結防止無限連凍
        sim._apply_damage(f2, 10.0, None, Element.ICE)
        self.assertNotIn(StatusType.FREEZE, f2.statuses)
        self.assertGreater(f2.freeze_progress, 0.0)
        sim._apply_damage(f2, 10.0, None, Element.ICE)
        self.assertNotIn(StatusType.FREEZE, f2.statuses)
        sim._apply_damage(f2, 10.0, None, Element.ICE)
        self.assertIn(StatusType.FREEZE, f2.statuses)
        # 碎冰後立即再吃冰傷，應處於抗凍結期而不會瞬間再凍
        sim._apply_damage(f2, 10.0, None, Element.ICE)
        self.assertNotIn(StatusType.FREEZE, f2.statuses)
        self.assertGreater(f2.freeze_immune_ticks, 0)

        # 4. 風屬性菁英震地不應附加燃燒
        sim.pending_strikes.append({"owner_id": "ELITE", "x": f2.x, "y": f2.y, "r": 5.0, "damage": 5.0, "element": Element.WIND, "delay": 1})
        sim._update_terrains_and_devices()
        self.assertNotIn(StatusType.BURN, f2.statuses)

    def test_headless_full_match_with_sample_bots(self) -> None:
        roster = create_default_bot_roster()
        sim = GameSimulation(num_fighters=len(roster), schedule_mode="COMPACT", seed=99, bot_factories=roster)
        while not sim.is_finished():
            sim.step()
        self.assertGreater(sim.tick, 0)
        self.assertEqual(len(sim.arena.vending_machines), 12)


if __name__ == "__main__":
    unittest.main()
