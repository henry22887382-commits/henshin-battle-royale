"""從 4 強車輪賽選出最精彩的 4 場對局，重新錄製為可選存檔 (replays/*.replay.json)。"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from arena.quad_series import BOTS, COMPOSITIONS  # noqa: E402
from arena.tournament import ContestantSpec, run_sandboxed_match  # noqa: E402


def _record_one(item: tuple[str, str, dict]) -> dict:
    filename, label, rec = item
    kinds = COMPOSITIONS[rec["comp"]]
    base = [ContestantSpec(name=f"{kd}#{i + 1}", bot_path=BOTS[kd]) for i, kd in enumerate(kinds)]
    rot = rec["rot"]
    lineup = base[rot:] + base[:rot]
    out_path = ROOT / "replays" / filename
    res = run_sandboxed_match(lineup, seed=rec["seed"], schedule_mode="COMPACT", save_replay_path=out_path)

    # 寫入易讀 meta 供伺服器清單顯示
    data = json.loads(out_path.read_text(encoding="utf-8"))
    winner_row = next((r for r in res["results"] if r["placement"] == 1), res["results"][0])
    total_kills = sum(r["kills"] for r in res["results"])
    total_dmg = round(sum(r["damage_dealt"] for r in res["results"]), 1)
    data["meta"] = {
        "title": label,
        "winner": winner_row["name"],
        "total_kills": total_kills,
        "total_damage": total_dmg,
        "ticks": res["ticks"],
        "seed": rec["seed"],
        "results": [
            {"placement": r["placement"], "name": r["name"], "kills": r["kills"], "damage": r["damage_dealt"]}
            for r in sorted(res["results"], key=lambda x: x["placement"])
        ],
    }
    out_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return {"file": filename, **data["meta"]}


def main() -> None:
    log = ROOT / "competitors" / "quad_series" / "matches.jsonl"
    recs = [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines() if l.strip()]

    def score(rec: dict) -> tuple[float, int, float]:
        k = sum(r["kills"] for r in rec["rows"])
        d = sum(r.get("damage_dealt", 0.0) for r in rec["rows"])
        return (k * 45.0 + d - abs(rec["ticks"] - 3800) * 0.02, k, d)

    def pick(winner_kind: str) -> dict:
        cands = [r for r in recs if any(row["placement"] == 1 and row["kind"] == winner_kind for row in r["rows"])]
        return max(cands, key=score)

    targets = [
        ("01_sonnet_rampage.replay.json", "Sonnet 火力全開奪冠局", pick("sonnet")),
        ("02_gpt_62sol_clash.replay.json", "6.2sol(GPT) 激戰吃雞局", pick("6.2sol")),
        ("03_strongbot_clutch.replay.json", "StrongBot 逆襲奪冠局", pick("strong_bot")),
        ("04_opus_upset.replay.json", "Opus 爆冷生存奪冠局", pick("opus")),
    ]
    for fn, lbl, rec in targets:
        k = sum(r["kills"] for r in rec["rows"])
        d = sum(r.get("damage_dealt", 0.0) for r in rec["rows"])
        print(f"選定 {fn}: {lbl} (seed={rec['seed']}, ticks={rec['ticks']}, kills={k}, dmg={d:.1f})", flush=True)

    with ProcessPoolExecutor(max_workers=4) as ex:
        exported = list(ex.map(_record_one, targets))
    print("\n=== 已轉存可選存檔 ===")
    for e in exported:
        print(f"  {e['file']} -> {e['title']} | 冠軍={e['winner']} | 總擊殺={e['total_kills']} | 總傷害={e['total_damage']} | {e['ticks']} ticks")


if __name__ == "__main__":
    main()
