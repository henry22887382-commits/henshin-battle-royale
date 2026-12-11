"""《變身大亂鬥》官方子進程沙盒對戰與配對種子輪換積分賽引擎。"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from arena.sandbox import SubprocessBotAdapter
from engine.models import FormState
from engine.simulation import GameSimulation

PLACEMENT_POINTS = [10, 6, 4, 2, 1, 0]
KILL_POINTS = 2


@dataclass
class ContestantSpec:
    name: str
    bot_path: Path


def run_sandboxed_match(
    contestants: list[ContestantSpec],
    seed: int = 100,
    schedule_mode: str = "COMPACT",
    max_ticks: int = 8000,
    tick_timeout_ms: float = 20.0,
    save_replay_path: Path | None = None,
) -> dict[str, Any]:
    """啟動 6 個獨立子進程 Bot，完成開局海克斯抽卡與整場對局，回傳排名、積分與遙測。"""
    adapters: list[SubprocessBotAdapter] = [
        SubprocessBotAdapter(c.bot_path, name=c.name, tick_timeout_ms=tick_timeout_ms)
        for c in contestants
    ]

    # 讓引擎把 6 名參賽者都納入 draft 流程，由子進程決定開局選卡/重抽
    all_fids = {f"f_{i + 1}" for i in range(len(contestants))}
    sim = GameSimulation(
        num_fighters=len(contestants),
        schedule_mode=schedule_mode,
        seed=seed,
        bot_factories=[(a.name, a.decide) for a in adapters],
        skip_draft_ids=all_fids,
    )
    static_map = sim.get_static_map_info()
    replay_frames: list[dict[str, Any]] = []

    try:
        # 1. 啟動所有子進程並傳送 init + 執行開局海克斯抽卡
        for idx, adapter in enumerate(adapters):
            fid = f"f_{idx + 1}"
            adapter.start(fid, static_map)
            # 最多允許重抽 3 次
            for _ in range(4):
                d_state = sim.get_draft_state(fid)
                resp = adapter.draft_decide(d_state)
                if resp.get("decision") == "REROLL" and d_state.get("coins", 0) >= 10:
                    sim.reroll_power_draft(fid)
                    continue
                pid = str(resp.get("power_id", ""))
                cards = [c["id"] for c in d_state.get("cards", [])]
                if pid not in cards and cards:
                    pid = cards[0]
                sim.select_draft_power(fid, pid)
                break
            else:
                d_state = sim.get_draft_state(fid)
                cards = [c["id"] for c in d_state.get("cards", [])]
                if cards:
                    sim.select_draft_power(fid, cards[0])

        # 2. 主對戰迴圈
        t0 = time.perf_counter()
        if save_replay_path:
            replay_frames.append(sim.get_render_snapshot())

        while not sim.is_finished() and sim.tick < max_ticks:
            sim.step()
            if save_replay_path and (sim.tick % 5 == 0 or sim.is_finished()):
                if len(replay_frames) < 2400:
                    replay_frames.append(sim.get_render_snapshot())

        wall_s = time.perf_counter() - t0
    finally:
        for adapter in adapters:
            adapter.close()

    # 3. 結算排名與積分（存活者排前，再按淘汰順序逆排，最後比擊殺與剩餘能量）
    ranked = sorted(
        sim.fighters,
        key=lambda f: (
            1 if f.form != FormState.ELIMINATED else 0,
            f.elimination_order if f.form == FormState.ELIMINATED else 999,
            f.kills,
            f.energy,
        ),
        reverse=True,
    )
    rank_map: dict[str, int] = {f.id: idx + 1 for idx, f in enumerate(ranked)}

    results = []
    for idx, f in enumerate(sim.fighters):
        placement = rank_map[f.id]
        pts = PLACEMENT_POINTS[min(len(PLACEMENT_POINTS) - 1, placement - 1)] + f.kills * KILL_POINTS
        tel = adapters[idx].telemetry.summary()
        results.append({
            "fighter_id": f.id,
            "name": contestants[idx].name,
            "bot_path": str(contestants[idx].bot_path),
            "placement": placement,
            "points": pts,
            "kills": f.kills,
            "damage_dealt": round(f.damage_dealt, 1),
            "survived_ticks": f.survived_ticks,
            "final_form": f.form.value,
            "power": f.driver.equipped_power,
            "power_level": f.driver.power_level,
            "stuck_ticks": f.stuck_move_ticks,
            "apm_throttled": f.apm_throttled_count,
            "telemetry": tel,
        })

    if save_replay_path:
        save_replay_path.parent.mkdir(parents=True, exist_ok=True)
        save_replay_path.write_text(
            json.dumps({"seed": seed, "schedule_mode": schedule_mode, "frames": replay_frames}, ensure_ascii=False),
            encoding="utf-8",
        )

    return {
        "seed": seed,
        "schedule_mode": schedule_mode,
        "ticks": sim.tick,
        "wall_seconds": round(wall_s, 3),
        "winner_id": sim.winner_id,
        "results": results,
    }


def run_paired_tournament(
    contestants: list[ContestantSpec],
    seeds: list[int],
    schedule_mode: str = "COMPACT",
    rotate_seats: bool = True,
    tick_timeout_ms: float = 20.0,
) -> dict[str, Any]:
    """執行配對種子輪換制積分賽：同一 seed 輪換 6 個出生點，消除出生點方差。"""
    n = len(contestants)
    matches: list[dict[str, Any]] = []
    agg: dict[str, dict[str, Any]] = {
        c.name: {
            "name": c.name,
            "bot_path": str(c.bot_path),
            "matches": 0,
            "wins": 0,
            "total_points": 0,
            "total_kills": 0,
            "total_placement": 0,
            "total_timeouts": 0,
            "crashes": 0,
            "avg_ms_sum": 0.0,
            "max_p99_ms": 0.0,
        }
        for c in contestants
    }

    rotations = n if rotate_seats else 1
    for seed in seeds:
        for rot in range(rotations):
            lineup = contestants[rot:] + contestants[:rot]
            res = run_sandboxed_match(
                lineup,
                seed=seed,
                schedule_mode=schedule_mode,
                tick_timeout_ms=tick_timeout_ms,
            )
            matches.append(res)
            for row in res["results"]:
                st = agg[row["name"]]
                st["matches"] += 1
                if row["placement"] == 1:
                    st["wins"] += 1
                st["total_points"] += row["points"]
                st["total_kills"] += row["kills"]
                st["total_placement"] += row["placement"]
                tel = row["telemetry"]
                st["total_timeouts"] += tel["timeouts"]
                if tel["crashed"] or tel["disqualified"]:
                    st["crashes"] += 1
                st["avg_ms_sum"] += tel["avg_ms"]
                st["max_p99_ms"] = max(st["max_p99_ms"], tel["p99_ms"])

    leaderboard = []
    for st in agg.values():
        m = max(1, st["matches"])
        leaderboard.append({
            "name": st["name"],
            "matches": st["matches"],
            "points": st["total_points"],
            "avg_points": round(st["total_points"] / m, 2),
            "wins": st["wins"],
            "win_rate": round(st["wins"] / m * 100.0, 1),
            "avg_placement": round(st["total_placement"] / m, 2),
            "avg_kills": round(st["total_kills"] / m, 2),
            "timeouts": st["total_timeouts"],
            "crashes_or_dq": st["crashes"],
            "avg_ms": round(st["avg_ms_sum"] / m, 3),
            "max_p99_ms": round(st["max_p99_ms"], 3),
        })
    leaderboard.sort(key=lambda x: (-x["points"], x["avg_placement"], -x["wins"]))
    return {
        "schedule_mode": schedule_mode,
        "seeds": seeds,
        "rotate_seats": rotate_seats,
        "total_matches": len(matches),
        "leaderboard": leaderboard,
        "matches": matches,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="《變身大亂鬥》6 人配對種子積分賽裁判")
    parser.add_argument("--bots", nargs="+", required=True, help="6 個參賽 bot.py 檔案路徑（若不足 6 個會循環補齊）")
    parser.add_argument("--seeds", type=int, default=2, help="測試種子組數（每組輪換 6 個出生點）")
    parser.add_argument("--start-seed", type=int, default=100)
    parser.add_argument("--mode", choices=["COMPACT", "STANDARD"], default="COMPACT")
    parser.add_argument("--no-rotate", action="store_true", help="關閉 6 座位輪換（每個 seed 只打 1 場）")
    parser.add_argument("--out", type=str, default="tournament_report.json")
    args = parser.parse_args()

    paths = [Path(p).resolve() for p in args.bots]
    while len(paths) < 6:
        paths.append(paths[len(paths) % len(args.bots)])
    def _label(p: Path) -> str:
        # submission/bot.py -> 以參賽者資料夾命名（competitors/<name>/submission/bot.py）
        if p.stem == "bot" and p.parent.name == "submission":
            return p.parent.parent.name
        return p.stem

    contestants = [ContestantSpec(name=f"{_label(p)}#{i + 1}" if paths.count(p) > 1 else _label(p), bot_path=p) for i, p in enumerate(paths[:6])]
    seeds = [args.start_seed + i for i in range(args.seeds)]

    report = run_paired_tournament(contestants, seeds=seeds, schedule_mode=args.mode, rotate_seats=not args.no_rotate)
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n=== 《變身大亂鬥》積分賽結算 ({report['total_matches']} 場, 模式: {args.mode}) ===")
    print(f"{'名次':<4} {'參賽者':<18} {'總積分':>6} {'勝率%':>7} {'均名':>6} {'均殺':>6} {'超時':>5} {'均耗ms':>8} {'P99ms':>8}")
    for i, row in enumerate(report["leaderboard"], 1):
        print(f"{i:<4} {row['name']:<18} {row['points']:>6} {row['win_rate']:>6.1f}% {row['avg_placement']:>6.2f} {row['avg_kills']:>6.2f} {row['timeouts']:>5} {row['avg_ms']:>8.3f} {row['max_p99_ms']:>8.3f}")
    print(f"\n完整戰報已寫入: {args.out}")


if __name__ == "__main__":
    main()
