"""驗證 AI 競技場 P0 觀測 API、AST 安全稽核與子進程 JSONL 沙盒對戰。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from arena.sandbox import audit_bot_source
from arena.tournament import ContestantSpec, run_sandboxed_match
from engine.models import Element, Projectile, ZLayer
from engine.simulation import GameSimulation

ROOT = Path(__file__).resolve().parent.parent
WS = ROOT / "workspace"


class TestArenaSandbox(unittest.TestCase):
    def test_p0_observation_fields(self) -> None:
        sim = GameSimulation(num_fighters=6, schedule_mode="COMPACT", seed=77)
        f1 = sim.fighters[0]
        # 放一顆可見飛行道具與一個延遲落雷預警
        sim.projectiles.append(
            Projectile("p_test", "f_2", f1.x + 5.0, f1.y, -1.0, 0.0, ZLayer.GROUND, 0.8, 10.0, Element.FIRE, False, 20, style="FLAME")
        )
        sim.pending_strikes.append({"x": f1.x + 3.0, "y": f1.y, "r": 4.0, "delay": 12})

        obs = sim.build_observation(f1)
        me = obs["self"]
        for key in ("vx", "vy", "facing_x", "facing_y", "apm_remaining", "casting_ticks", "switching_ticks", "invuln_ticks", "vision_radius", "xray_radius", "elev"):
            self.assertIn(key, me)
        self.assertEqual(len(obs["visible_projectiles"]), 1)
        self.assertEqual(obs["visible_projectiles"][0]["id"], "p_test")
        self.assertEqual(len(obs["visible_warnings"]), 1)
        self.assertEqual(obs["visible_warnings"][0]["kind"], "STRIKE")
        self.assertGreaterEqual(len(obs["known_vending_machines"]), 10)

    def test_ast_security_audit(self) -> None:
        for ok_file in (
            WS / "submission" / "bot.py",
            WS / "sparring" / "lv1_basic.py",
            WS / "sparring" / "lv2_eco.py",
            WS / "sparring" / "lv3_tactical.py",
        ):
            res = audit_bot_source(ok_file)
            self.assertTrue(res.ok, f"{ok_file} 應通過稽核，卻失敗: {res.violations}")

        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "cheat_bot.py"
            bad.write_text("import socket\nfrom engine.pools import POWER_POOL\neval('1+1')\n", encoding="utf-8")
            res = audit_bot_source(bad)
            self.assertFalse(res.ok)
            self.assertGreaterEqual(len(res.violations), 3)

    def test_subprocess_sandboxed_match_runs_cleanly(self) -> None:
        contestants = [
            ContestantSpec("Sub", WS / "submission" / "bot.py"),
            ContestantSpec("Lv1_A", WS / "sparring" / "lv1_basic.py"),
            ContestantSpec("Lv2_A", WS / "sparring" / "lv2_eco.py"),
            ContestantSpec("Lv3_A", WS / "sparring" / "lv3_tactical.py"),
            ContestantSpec("Lv2_B", WS / "sparring" / "lv2_eco.py"),
            ContestantSpec("Lv3_B", WS / "sparring" / "lv3_tactical.py"),
        ]
        res = run_sandboxed_match(contestants, seed=101, schedule_mode="COMPACT", max_ticks=600, tick_timeout_ms=50.0)
        self.assertEqual(len(res["results"]), 6)
        self.assertGreater(res["ticks"], 0)
        for row in res["results"]:
            tel = row["telemetry"]
            self.assertFalse(tel["crashed"], f"{row['name']} 子進程崩潰: {tel}")
            self.assertFalse(tel["disqualified"], f"{row['name']} 遭失格: {tel}")
            self.assertGreater(tel["ticks"], 0)


if __name__ == "__main__":
    unittest.main()
