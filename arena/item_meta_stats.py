"""實戰裝備／能力勝率統計：跑一輪對稱 4 強車輪賽（36 場 = 216 席次），統計各 Power / Armor / Finisher 的實際吃雞率、均名、均分與均殺。"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "workspace"))

from arena_sdk import ARMOR_DATA, FINISHER_DATA, POWER_DATA  # noqa: E402
from arena.quad_series import BOTS, COMPOSITIONS  # noqa: E402
from arena.sandbox import SubprocessBotAdapter  # noqa: E402
from arena.tournament import ContestantSpec, KILL_POINTS, PLACEMENT_POINTS  # noqa: E402
from engine.models import FormState  # noqa: E402
from engine.simulation import GameSimulation  # noqa: E402


def _run_one(args: tuple[int, int, int]) -> list[dict]:
    ci, rot, seed = args
    kinds = COMPOSITIONS[ci]
    base = [ContestantSpec(name=f"{kd}#{i + 1}", bot_path=BOTS[kd]) for i, kd in enumerate(kinds)]
    lineup = base[rot:] + base[:rot]
    adapters = [SubprocessBotAdapter(c.bot_path, name=c.name) for c in lineup]
    sim = GameSimulation(
        num_fighters=6,
        schedule_mode="COMPACT",
        seed=seed,
        bot_factories=[(a.name, a.decide) for a in adapters],
        skip_draft_ids={f"f_{i + 1}" for i in range(6)},
    )
    sm = sim.get_static_map_info()
    try:
        for i, a in enumerate(adapters):
            fid = f"f_{i + 1}"
            a.start(fid, sm)
            for _ in range(4):
                ds = sim.get_draft_state(fid)
                r = a.draft_decide(ds)
                if r.get("decision") == "REROLL" and ds.get("coins", 0) >= 10:
                    sim.reroll_power_draft(fid)
                    continue
                pid = str(r.get("power_id", ""))
                cards = [c["id"] for c in ds.get("cards", [])]
                sim.select_draft_power(fid, pid if pid in cards else cards[0])
                break
        while not sim.is_finished() and sim.tick < 8000:
            sim.step()
    finally:
        for a in adapters:
            a.close()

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
    rmap = {f.id: idx + 1 for idx, f in enumerate(ranked)}
    out = []
    for i, f in enumerate(sim.fighters):
        pl = rmap[f.id]
        pts = PLACEMENT_POINTS[min(len(PLACEMENT_POINTS) - 1, pl - 1)] + f.kills * KILL_POINTS
        out.append({
            "bot": lineup[i].name.split("#")[0],
            "placement": pl,
            "points": pts,
            "kills": f.kills,
            "damage": round(f.damage_dealt, 1),
            "power": f.driver.equipped_power,
            "power_level": f.driver.power_level,
            "armors": list(f.driver.equipped_armors),
            "finishers": list(f.driver.equipped_finishers),
        })
    return out


def _summarize_group(rows: list[dict], key_fn, name_map: dict, min_n: int = 3) -> list[dict]:
    agg: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        for k in key_fn(r):
            if k:
                agg[k].append(r)
    table = []
    for k, vs in agg.items():
        if len(vs) < min_n:
            continue
        n = len(vs)
        wins = sum(1 for x in vs if x["placement"] == 1)
        table.append({
            "id": k,
            "name": name_map.get(k, {}).get("name", k),
            "n": n,
            "wins": wins,
            "win_rate": round(wins / n * 100.0, 1),
            "avg_pts": round(sum(x["points"] for x in vs) / n, 2),
            "avg_pl": round(sum(x["placement"] for x in vs) / n, 2),
            "avg_kills": round(sum(x["kills"] for x in vs) / n, 2),
        })
    table.sort(key=lambda x: (-x["avg_pts"], -x["win_rate"], x["avg_pl"]))
    return table


def main() -> None:
    jobs = [(ci, rot, 7300 + ci) for ci in range(6) for rot in range(6)]
    with ProcessPoolExecutor(max_workers=10) as ex:
        rows = [r for res in ex.map(_run_one, jobs) for r in res]

    out = {
        "total_matches": len(jobs),
        "total_slots": len(rows),
        "power": _summarize_group(rows, lambda r: [r["power"]], POWER_DATA, min_n=3),
        "armor": _summarize_group(rows, lambda r: r["armors"], ARMOR_DATA, min_n=3),
        "finisher": _summarize_group(rows, lambda r: r["finishers"], FINISHER_DATA, min_n=3),
    }
    Path("competitors/item_meta_stats.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

    for title, key in (("Power 實戰排行 (n>=3)", "power"), ("Armor 實戰排行 (n>=3)", "armor"), ("Finisher 實戰排行 (n>=3)", "finisher")):
        print(f"\n=== {title} ===")
        for item in out[key][:8]:
            print(f"  {item['name']:<10} ({item['id']:<22}) n={item['n']:>2} 勝={item['wins']:>2} ({item['win_rate']:>5.1f}%) 均分={item['avg_pts']:>5.2f} 均名={item['avg_pl']:>4.2f} 均殺={item['avg_kills']:>4.2f}")


if __name__ == "__main__":
    main()
