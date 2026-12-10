from __future__ import annotations

import unittest

from bots.sample_bots import create_default_bot_roster
from engine.models import (
    ActionType,
    BotAction,
    Element,
    FormState,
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
        self.assertEqual(sim.time_freeze_owner, f1.id)
        self.assertEqual(sim.time_freeze_ticks, 246)

    def test_headless_full_match_with_sample_bots(self) -> None:
        roster = create_default_bot_roster()
        sim = GameSimulation(num_fighters=len(roster), schedule_mode="COMPACT", seed=99, bot_factories=roster)
        while not sim.is_finished():
            sim.step()
        self.assertGreater(sim.tick, 0)
        self.assertEqual(len(sim.arena.vending_machines), 12)


if __name__ == "__main__":
    unittest.main()
