"""動作紀錄（Action Log）重播系統決定性與隨機跳轉回歸測試。"""
from __future__ import annotations

from pathlib import Path

from bots.sample_bots import SimpleTacticalBot, TacticalZBot
from engine.replay import ActionReplayPlayer, ActionReplayRecorder, REPLAY_FORMAT, apply_replay_setup
from engine.simulation import GameSimulation


def _fighter_signature(snap: dict) -> list[tuple]:
    return [
        (
            f["id"],
            round(f["x"], 6),
            round(f["y"], 6),
            round(f["energy"], 6),
            f["form"],
            f["kills"],
            f.get("power_id", f.get("power")),
            f["last_decision"],
        )
        for f in snap["fighters"]
    ]


def test_action_replay_determinism_and_seeking(tmp_path: Path) -> None:
    bots = [
        (f"B{i}", (TacticalZBot(f"B{i}", seed=100 + i) if i % 2 else SimpleTacticalBot(f"B{i}", seed=200 + i)).decide)
        for i in range(6)
    ]
    sim = GameSimulation(
        num_fighters=6,
        schedule_mode="COMPACT",
        seed=777,
        bot_factories=bots,
        skip_draft_ids={"f_1", "f_2"},
    )
    rec = ActionReplayRecorder.attach(sim)
    # 模擬開局重抽與選定
    sim.reroll_power_draft("f_1")
    d1 = sim.get_draft_state("f_1")
    assert sim.select_draft_power("f_1", d1["cards"][0]["id"])
    d2 = sim.get_draft_state("f_2")
    assert sim.select_draft_power("f_2", d2["cards"][-1]["id"])

    checkpoints: dict[int, list[tuple]] = {0: _fighter_signature(sim.get_render_snapshot())}
    for t in range(1, 260):
        sim.step()
        if t in (1, 50, 150, 200, 259):
            checkpoints[t] = _fighter_signature(sim.get_render_snapshot())

    out = tmp_path / "sample.replay.json"
    rec.save(out, meta={"title": "test", "ticks": sim.tick})

    player = ActionReplayPlayer(rec.to_payload())
    assert player.payload["format"] == REPLAY_FORMAT
    assert player.frame_count == sim.tick + 1

    # 順序播放 + 隨機前進 + 往回倒帶都必須 100% 一致
    for idx in (0, 1, 50, 200, 259, 150, 50, 259, 0):
        snap = player.get_frame(idx)
        assert snap["tick"] == idx
        assert _fighter_signature(snap) == checkpoints[idx]


def test_duel_arena_setup_action_replay() -> None:
    bots = [
        ("A", SimpleTacticalBot("A", seed=11).decide),
        ("B", TacticalZBot("B", seed=22).decide),
    ]
    loadout = {
        "power": "blink",
        "level": 3,
        "armors": ["reaper_scythe", "blink_boots"],
        "finishers": ["iaido_finisher", "assassin_art"],
        "special_unlocked": True,
    }
    setup = {"kind": "duel_arena", "loadout": loadout, "dist": 14.0}
    sim = GameSimulation(
        num_fighters=2,
        schedule_mode="STANDARD",
        seed=9502,
        bot_factories=bots,
        skip_draft_ids={"f_1", "f_2"},
    )
    rec = ActionReplayRecorder.attach(sim, setup=setup)
    sim.select_draft_power("f_1", loadout["power"])
    sim.select_draft_power("f_2", loadout["power"])
    apply_replay_setup(sim, setup)

    for _ in range(80):
        if sim.is_finished():
            break
        sim.step()
    final_tick = sim.tick
    final_sig = _fighter_signature(sim.get_render_snapshot())

    player = ActionReplayPlayer(rec.to_payload())
    snap = player.get_frame(final_tick)
    assert snap["tick"] == final_tick
    assert _fighter_signature(snap) == final_sig
