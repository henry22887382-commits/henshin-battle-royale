from __future__ import annotations

import argparse
import time
from collections import defaultdict

from bots.sample_bots import create_default_bot_roster
from engine.simulation import GameSimulation


def run_benchmark(num_matches: int = 10, schedule_mode: str = "COMPACT", show_telemetry: bool = False) -> None:
    t0 = time.perf_counter()
    total_ticks = 0
    stats: dict[str, dict[str, float]] = defaultdict(
        lambda: {"wins": 0.0, "kills": 0.0, "damage": 0.0, "survived": 0.0, "stuck": 0.0, "hits": 0.0}
    )
    action_totals: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    for m in range(num_matches):
        roster = create_default_bot_roster()
        sim = GameSimulation(
            num_fighters=len(roster),
            schedule_mode=schedule_mode,
            seed=100 + m,
            bot_factories=roster,
        )
        while not sim.is_finished():
            sim.step()
        total_ticks += sim.tick
        for row in sim.get_match_summary():
            s = stats[row["name"]]
            if row["won"]:
                s["wins"] += 1.0
            s["kills"] += row["kills"]
            s["damage"] += row["damage_dealt"]
            s["survived"] += row["survived_ticks"]
            s["stuck"] += row["stuck_ticks"]
            s["hits"] += row["hits"]
            for k, v in row["actions"].items():
                action_totals[row["name"]][k] += v

    elapsed = max(1e-6, time.perf_counter() - t0)
    print(f"=== 超高速模擬跑分完成：{num_matches} 場 | 總計 {total_ticks} Tick | 耗時 {elapsed:.3f}s ({total_ticks / elapsed:,.0f} Tick/s) ===")
    for name, s in stats.items():
        win_rate = (s["wins"] / num_matches) * 100.0
        avg_kills = s["kills"] / num_matches
        avg_dmg = s["damage"] / num_matches
        avg_sec = (s["survived"] / num_matches) / 20.0
        avg_stuck = s["stuck"] / num_matches
        avg_hits = s["hits"] / num_matches
        print(
            f"- {name}: 勝率 {win_rate:5.1f}% | 擊殺 {avg_kills:.2f} | 傷害 {avg_dmg:5.1f} "
            f"| 命中 {avg_hits:4.1f} | 卡牆Tick {avg_stuck:5.1f} | 存活 {avg_sec:5.1f}s"
        )
        if show_telemetry:
            acts = {k: round(v / num_matches, 1) for k, v in sorted(action_totals[name].items())}
            print(f"    動作統計(場均): {acts}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="《變身大亂鬥》超高速 Headless 模擬跑分器")
    parser.add_argument("--matches", type=int, default=10, help="模擬對戰場數")
    parser.add_argument("--mode", choices=["COMPACT", "STANDARD"], default="COMPACT", help="N 宮格縮圈節奏")
    parser.add_argument("--telemetry", action="store_true", help="顯示每個 Bot 的詳細動作紀錄統計")
    args = parser.parse_args()
    run_benchmark(num_matches=args.matches, schedule_mode=args.mode, show_telemetry=args.telemetry)
