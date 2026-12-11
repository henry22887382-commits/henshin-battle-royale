"""4 強混編車輪積分賽：StrongBot × 6.2sol(GPT) × Sonnet × Opus。

6 人場地中放入 4 名選手：C(4,2) = 6 種「2+2+1+1」編組，每種編組同 seed 輪換 6 個出生點 = 36 場為 1 輪。
跑 5 輪共 180 場，4 名選手出賽座位數完全相等（各 45 席）。

用法：
  python arena/quad_series.py --rounds 5 --workers 10
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from arena.tournament import ContestantSpec, run_sandboxed_match  # noqa: E402

BOTS = {
    "strong_bot": ROOT / "competitors" / "strong_bot" / "submission" / "bot.py",
    "6.2sol": ROOT / "competitors" / "6.2sol" / "submission" / "bot.py",
    "sonnet": ROOT / "competitors" / "sonnet" / "submission" / "bot.py",
    "opus": ROOT / "competitors" / "opus" / "submission" / "bot.py",
}
NAMES = list(BOTS.keys())
COMPOSITIONS: list[list[str]] = []
for pair in itertools.combinations(NAMES, 2):
    singles = [n for n in NAMES if n not in pair]
    COMPOSITIONS.append([pair[0], pair[1], singles[0], pair[0], pair[1], singles[1]])


def _job(rnd: int, comp_idx: int, rot: int, seed: int, mode: str) -> dict:
    kinds = COMPOSITIONS[comp_idx]
    base = [ContestantSpec(name=f"{kd}#{i + 1}", bot_path=BOTS[kd]) for i, kd in enumerate(kinds)]
    lineup = base[rot:] + base[:rot]
    res = run_sandboxed_match(lineup, seed=seed, schedule_mode=mode)
    rows = []
    for r in res["results"]:
        tel = r["telemetry"]
        rows.append({
            "kind": r["name"].split("#")[0],
            "placement": r["placement"],
            "points": r["points"],
            "kills": r["kills"],
            "damage_dealt": r["damage_dealt"],
            "timeouts": tel["timeouts"],
            "crashed": bool(tel["crashed"] or tel["disqualified"]),
            "avg_ms": tel["avg_ms"],
            "p99_ms": tel["p99_ms"],
        })
    return {"round": rnd, "comp": comp_idx, "rot": rot, "seed": seed, "ticks": res["ticks"], "rows": rows}


def summarize(records: list[dict]) -> dict:
    stats = {
        n: {
            "slots": 0, "wins": 0, "points": 0, "kills": 0, "placement": 0,
            "damage": 0.0, "timeouts": 0, "crashes": 0, "avg_ms_sum": 0.0, "max_p99_ms": 0.0,
        }
        for n in NAMES
    }
    for rec in records:
        for row in rec["rows"]:
            st = stats[row["kind"]]
            st["slots"] += 1
            st["wins"] += int(row["placement"] == 1)
            st["points"] += row["points"]
            st["kills"] += row["kills"]
            st["placement"] += row["placement"]
            st["damage"] += row.get("damage_dealt", 0.0)
            st["timeouts"] += row["timeouts"]
            st["crashes"] += int(row["crashed"])
            st["avg_ms_sum"] += row.get("avg_ms", 0.0)
            st["max_p99_ms"] = max(st["max_p99_ms"], row.get("p99_ms", 0.0))

    board = []
    for n, st in stats.items():
        s = max(1, st["slots"])
        board.append({
            "name": n,
            "slots": st["slots"],
            "points": st["points"],
            "avg_points": round(st["points"] / s, 2),
            "wins": st["wins"],
            "slot_win_rate": round(st["wins"] / s * 100.0, 1),
            "avg_placement": round(st["placement"] / s, 2),
            "avg_kills": round(st["kills"] / s, 2),
            "avg_damage": round(st["damage"] / s, 1),
            "timeouts": st["timeouts"],
            "crashes": st["crashes"],
            "avg_ms": round(st["avg_ms_sum"] / s, 3),
            "max_p99_ms": round(st["max_p99_ms"], 3),
        })
    board.sort(key=lambda x: (-x["points"], x["avg_placement"], -x["wins"]))
    return {"total_matches": len(records), "leaderboard": board}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--start-seed", type=int, default=7000)
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--mode", choices=["COMPACT", "STANDARD"], default="COMPACT")
    ap.add_argument("--out", default=str(ROOT / "competitors" / "quad_series"))
    args = ap.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    log = out_dir / "matches.jsonl"
    done: set[tuple[int, int, int]] = set()
    records: list[dict] = []
    if log.exists():
        for line in log.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                records.append(rec)
                done.add((rec["round"], rec["comp"], rec["rot"]))

    jobs = [(r, ci, rot, args.start_seed + r * 10 + ci, args.mode)
            for r in range(1, args.rounds + 1)
            for ci in range(len(COMPOSITIONS))
            for rot in range(6)
            if (r, ci, rot) not in done]
    total = args.rounds * len(COMPOSITIONS) * 6
    print(f"已完成 {len(done)} / {total} 場，剩餘 {len(jobs)} 場，workers={args.workers}", flush=True)

    with ProcessPoolExecutor(max_workers=args.workers) as ex, log.open("a", encoding="utf-8") as fh:
        futs = {ex.submit(_job, *j): j for j in jobs}
        for fut in as_completed(futs):
            j = futs[fut]
            try:
                rec = fut.result()
            except Exception as exc:  # noqa: BLE001
                print(f"[錯誤] round={j[0]} comp={j[1]} rot={j[2]}: {exc}", flush=True)
                continue
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            records.append(rec)
            if len(records) % 36 == 0:
                print(f"進度 {len(records)}/{total}", flush=True)

    summary = summarize(records)
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n=== 4 強混編車輪賽結算 ({summary['total_matches']} 場, 模式: {args.mode}) ===")
    print(f"{'名次':<4} {'參賽者':<12} {'席次':>4} {'總積分':>6} {'均分':>6} {'奪冠':>4} {'均名':>6} {'均殺':>6} {'均傷':>6} {'超時':>4} {'P99ms':>7}")
    for i, row in enumerate(summary["leaderboard"], 1):
        print(f"{i:<4} {row['name']:<12} {row['slots']:>4} {row['points']:>6} {row['avg_points']:>6.2f} {row['wins']:>4} "
              f"{row['avg_placement']:>6.2f} {row['avg_kills']:>6.2f} {row['avg_damage']:>6.1f} {row['timeouts']:>4} {row['max_p99_ms']:>7.3f}")
    print(f"\n逐場紀錄: {log}\n彙總: {out_dir / 'summary.json'}")


if __name__ == "__main__":
    main()
