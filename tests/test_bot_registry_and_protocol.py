"""驗證自動產生 API 協議與 BotRegistry（上傳/抓取/背景同步/隨機抽籤）功能。"""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from arena.bot_registry import BotRegistry, MatchBotConfig
from arena.build_sdk import PROTOCOL_VERSION, build_arena_sdk, build_protocol_spec
from engine.models import ActionType


class TestProtocolAndBotRegistry(unittest.TestCase):
    def test_protocol_spec_syncs_engine_enums(self) -> None:
        spec = build_protocol_spec()
        self.assertEqual(spec["protocol_version"], PROTOCOL_VERSION)
        self.assertTrue(spec["protocol_hash"])
        for member in ActionType:
            self.assertIn(member.name, spec["enums"]["ActionType"])
            self.assertEqual(spec["enums"]["ActionType"][member.name], member.value)
        self.assertGreaterEqual(spec["counts"]["powers"], 24)
        self.assertGreaterEqual(spec["counts"]["armors"], 28)
        self.assertGreaterEqual(spec["counts"]["finishers"], 16)

    def test_build_arena_sdk_to_temp(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "arena_sdk.py"
            build_arena_sdk(output_path=out)
            txt = out.read_text(encoding="utf-8")
            self.assertIn('ACTIVATE_SPECIAL_FORM = "ACTIVATE_SPECIAL_FORM"', txt)
            self.assertIn("PROTOCOL_VERSION", txt)
            self.assertIn("OBS_SCHEMA", txt)

    def test_registry_upload_fetch_random_and_delete(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "bots" / "uploaded").mkdir(parents=True)
            (root / "workspace" / "sparring").mkdir(parents=True)
            (root / "workspace" / "submission").mkdir(parents=True)

            sample_bot = (
                "from arena_sdk import BaseArenaBot, BotAction, run_bot\n"
                "class DemoBot(BaseArenaBot):\n"
                "    name = 'DemoUploaded'\n"
                "    def decide(self, obs):\n"
                "        return BotAction()\n"
                "if __name__ == '__main__':\n"
                "    run_bot(DemoBot)\n"
            )
            reg = BotRegistry(root=root)

            # 1. 違規上傳應被 AST 攔截
            ok_bad, res_bad = reg.upload_bot("bad.py", "import socket\nprint(1)\n")
            self.assertFalse(ok_bad)
            self.assertIn("violations", res_bad)

            # 2. 合規上傳應成功並出現在清單
            ok_up, res_up = reg.upload_bot("demo_bot.py", sample_bot, display_name="DemoUploaded")
            self.assertTrue(ok_up, res_up)
            self.assertIsNotNone(reg.get_entry("uploaded:demo_bot"))

            # 3. 本機路徑抓取（含 auto_sync）
            src_file = root / "external_source.py"
            src_file.write_text(sample_bot.replace("DemoUploaded", "FetchedAlpha"), encoding="utf-8")
            ok_fetch, res_fetch = reg.fetch_bot(str(src_file), filename="fetched_alpha.py", auto_sync=True)
            self.assertTrue(ok_fetch, res_fetch)
            self.assertIsNotNone(reg.get_entry("uploaded:fetched_alpha"))

            # 4. 隨機抽籤 6 席
            cfg = MatchBotConfig(
                selection_mode="RANDOM",
                allow_duplicates=True,
                include_sources=["uploaded", "builtin"],
                seat_1_reserved=False,
            )
            roster = reg.draw_roster(cfg, seed=123)
            self.assertEqual(len(roster), 6)
            self.assertTrue(all(e.audit_ok for e in roster))

            # 5. incoming 自動收件匣管線（合規進 uploaded、違規進 rejected 並產 .error.txt）
            (root / "bots" / "incoming" / "good_drop.py").write_text(
                sample_bot.replace("DemoUploaded", "DropInGood"), encoding="utf-8"
            )
            (root / "bots" / "incoming" / "bad_drop.py").write_text(
                "import subprocess\n", encoding="utf-8"
            )
            accepted, rejected = reg.process_incoming_bots()
            self.assertEqual(accepted, 1)
            self.assertEqual(rejected, 1)
            self.assertTrue((root / "bots" / "uploaded" / "good_drop.py").is_file())
            self.assertTrue((root / "bots" / "rejected" / "bad_drop.py").is_file())
            self.assertTrue((root / "bots" / "rejected" / "bad_drop.error.txt").is_file())

            # 6. 刪除已上傳 Bot
            self.assertTrue(reg.delete_uploaded_bot("uploaded:demo_bot"))
            self.assertIsNone(reg.get_entry("uploaded:demo_bot"))

            shutil.rmtree(root / "bots", ignore_errors=True)


if __name__ == "__main__":
    unittest.main()


class TestAdjustableFighterCount(unittest.TestCase):
    def test_roster_follows_num_fighters_and_clamps_2_to_10(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            reg = BotRegistry(Path(td))
            for mode in ("PRESET", "RANDOM", "CUSTOM"):
                for req, want in ((2, 2), (6, 6), (10, 10), (1, 2), (99, 10)):
                    cfg = MatchBotConfig.from_dict({"selection_mode": mode, "num_fighters": req, "allow_duplicates": True})
                    self.assertEqual(cfg.num_fighters, want)
                    self.assertEqual(len(reg.draw_roster(cfg, seed=1)), want)
            self.assertEqual(MatchBotConfig().num_fighters, 6)

    def test_ten_fighter_simulation_spawns_apart(self) -> None:
        import math

        from engine.simulation import GameSimulation

        sim = GameSimulation(num_fighters=10, seed=3)
        self.assertEqual([f.id for f in sim.fighters], [f"f_{i}" for i in range(1, 11)])
        for i, a in enumerate(sim.fighters):
            for b in sim.fighters[i + 1:]:
                self.assertGreater(math.hypot(a.x - b.x, a.y - b.y), 30.0)
        for _ in range(40):
            sim.step()
