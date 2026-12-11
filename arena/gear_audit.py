"""快速抽樣 12 場 4 強混編對局，統計最終裝備強度與資源管理（Power 等級、裝甲階級、必殺、剩餘金幣/能量）。"""
from __future__ import annotations

import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "workspace"))

from arena_sdk import ARMOR_DATA, FINISHER_DATA  # noqa: E402
from arena.quad_series import BOTS, COMPOSITIONS  # noqa: E402
from arena.sandbox import SubprocessBotAdapter  # noqa: E402
from arena.tournament import ContestantSpec  # noqa: E402
from engine.simulation import GameSimulation  # noqa: E402


def _one(args: tuple[int, int, int]) -> list[tuple]:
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

    out = []
    for i, f in enumerate(sim.fighters):
        kd = lineup[i].name.split("#")[0]
        arm_t = sum(ARMOR_DATA.get(x, {}).get("tier", 1) for x in f.driver.equipped_armors)
        fin_h = sum(1 for x in f.driver.equipped_finishers if FINISHER_DATA.get(x, {}).get("is_high_tier"))
        out.append((
            kd,
            f.driver.power_level,
            len(f.driver.equipped_armors),
            arm_t,
            f.driver.armor_slots,
            len(f.driver.equipped_finishers),
            fin_h,
            f.driver.finisher_slots,
            f.driver.special_form_active,
            f.coins,
            f.energy,
        ))
    return out


def main() -> None:
    jobs = [(ci, 0, 7100 + ci) for ci in range(6)] + [(ci, 3, 7200 + ci) for ci in range(6)]
    with ProcessPoolExecutor(max_workers=6) as ex:
        rows = [r for res in ex.map(_one, jobs) for r in res]

    agg: dict[str, list[tuple]] = defaultdict(list)
    for r in rows:
        agg[r[0]].append(r[1:])
    for k in ("sonnet", "strong_bot", "6.2sol", "opus"):
        vs = agg[k]
        n = len(vs)
        print(
            f"{k:<11} n={n} Lv3={sum(x[0]==3 for x in vs):>2}/{n} avgLv={sum(x[0] for x in vs)/n:.2f} "
            f"armN={sum(x[1] for x in vs)/n:.2f} armTier={sum(x[2] for x in vs)/n:.2f} armSlot={sum(x[3] for x in vs)/n:.2f} "
            f"finN={sum(x[4] for x in vs)/n:.2f} hiFin={sum(x[5] for x in vs)} spForm={sum(x[7] for x in vs)} "
            f"avgCoins={sum(x[8] for x in vs)/n:.1f} avgEn={sum(x[9] for x in vs)/n:.1f}"
        )


if __name__ == "__main__":
    main()
