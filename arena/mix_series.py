"""Sonnet × Opus 混編車輪戰。

一輪 = Sonnet 數量 k=1..5（其餘座位為 Opus）共 5 種陣容，每種陣容同一 seed 輪換 6 個出生點 → 30 場。
跑 N 輪，每輪使用不同 seed；結果逐場寫入 JSONL（可續跑），最後輸出彙總。

用法：
  python arena/mix_series.py --rounds 20 --workers 5
"""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from arena.tournament import ContestantSpec, run_sandboxed_match  # noqa: E402

BOTS = {
    "sonnet": ROOT / "competitors" / "sonnet" / "submission" / "bot.py",
    "opus": ROOT / "competitors" / "opus" / "submission" / "bot.py",
}


def _job(rnd: int, k: int, rot: int, seed: int, mode: str) -> dict:
    kinds = ["sonnet"] * k + ["opus"] * (6 - k)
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
            "timeouts": tel["timeouts"],
            "crashed": bool(tel["crashed"] or tel["disqualified"]),
        })
    return {"round": rnd, "k_sonnet": k, "rot": rot, "seed": seed, "ticks": res["ticks"], "rows": rows}


def summarize(records: list[dict]) -> dict:
    def blank():
        return {"slots": 0, "wins": 0, "points": 0, "kills": 0, "placement": 0, "timeouts": 0, "crashes": 0}

    overall = {"sonnet": blank(), "opus": blank()}
    by_k = {k: {"matches": 0, "sonnet": blank(), "opus": blank()} for k in range(1, 6)}
    by_round: dict[int, dict] = {}
    for rec in records:
        k = rec["k_sonnet"]
        by_k[k]["matches"] += 1
        rd = by_round.setdefault(rec["round"], {"matches": 0, "sonnet_wins": 0, "opus_wins": 0})
        rd["matches"] += 1
        for row in rec["rows"]:
            for bucket in (overall[row["kind"]], by_k[k][row["kind"]]):
                bucket["slots"] += 1
                bucket["wins"] += row["placement"] == 1
                bucket["points"] += row["points"]
                bucket["kills"] += row["kills"]
                bucket["placement"] += row["placement"]
                bucket["timeouts"] += row["timeouts"]
                bucket["crashes"] += row["crashed"]
            if row["placement"] == 1:
                rd[f"{row['kind']}_wins"] += 1

    def finish(b, matches=None):
        s = max(1, b["slots"])
        out = dict(b)
        out["avg_points"] = round(b["points"] / s, 2)
        out["avg_placement"] = round(b["placement"] / s, 2)
        out["avg_kills"] = round(b["kills"] / s, 2)
        if matches is not None:
            out["team_win_rate"] = round(b["wins"] / max(1, matches) * 100, 1)
        return out

    total = len(records)
    return {
        "total_matches": total,
        "overall": {kd: finish(b, total) for kd, b in overall.items()},
        "by_sonnet_count": {k: {"matches": v["matches"], "sonnet": finish(v["sonnet"], v["matches"]),
                                "opus": finish(v["opus"], v["matches"])} for k, v in by_k.items()},
        "by_round": dict(sorted(by_round.items())),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=20)
    ap.add_argument("--start-seed", type=int, default=5000)
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--mode", choices=["COMPACT", "STANDARD"], default="COMPACT")
    ap.add_argument("--out", default=str(ROOT / "competitors" / "mix_series"))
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
                done.add((rec["round"], rec["k_sonnet"], rec["rot"]))

    jobs = [(r, k, rot, args.start_seed + r, args.mode)
            for r in range(1, args.rounds + 1) for k in range(1, 6) for rot in range(6)
            if (r, k, rot) not in done]
    total = args.rounds * 30
    print(f"已完成 {len(done)} / {total} 場，剩餘 {len(jobs)} 場，workers={args.workers}", flush=True)

    with ProcessPoolExecutor(max_workers=args.workers) as ex, log.open("a", encoding="utf-8") as fh:
        futs = {ex.submit(_job, *j): j for j in jobs}
        for fut in as_completed(futs):
            j = futs[fut]
            try:
                rec = fut.result()
            except Exception as exc:  # noqa: BLE001
                print(f"[錯誤] round={j[0]} k={j[1]} rot={j[2]}: {exc}", flush=True)
                continue
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            records.append(rec)
            if len(records) % 30 == 0:
                print(f"進度 {len(records)}/{total}", flush=True)

    summary = summarize(records)
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n=== Sonnet × Opus 混編車輪戰：{summary['total_matches']} 場 ===")
    for kd, b in summary["overall"].items():
        print(f"{kd:<7} 奪冠 {b['wins']:>4} ({b['team_win_rate']:>5.1f}%)  均分 {b['avg_points']:>5}  均名 {b['avg_placement']:>4}  "
              f"均殺 {b['avg_kills']:>4}  超時 {b['timeouts']}  崩潰 {b['crashes']}")
    print("\nSonnet 數量 | 場數 | Sonnet 奪冠率 | Sonnet 單人均分 | Opus 單人均分")
    for k, v in summary["by_sonnet_count"].items():
        print(f"  {k}S/{6 - int(k)}O    | {v['matches']:>4} | {v['sonnet']['team_win_rate']:>6.1f}% | "
              f"{v['sonnet']['avg_points']:>6} | {v['opus']['avg_points']:>6}")
    print(f"\n逐場紀錄: {log}\n彙總: {out_dir / 'summary.json'}")


if __name__ == "__main__":
    main()
