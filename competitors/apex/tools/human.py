"""人類預設驗收：1v1 vs control，量人類時間佔比、人類狀態被淘汰次數、死因、金幣、勝負、錯誤。
Usage: human.py HERO N [MAXT]"""
import sys, os
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
ROOT = Path(r"D:/Henry/Documents/變身大亂鬥"); sys.path.insert(0, str(ROOT))
CONTROL = ROOT / "bots" / "uploaded" / "Goal_control.py"


def one(args):
    i, hero, maxt = args
    from arena.sandbox import SubprocessBotAdapter
    from engine.simulation import GameSimulation
    from engine.models import FormState
    paths = [("HERO", hero), ("CTL", CONTROL)]
    if i % 2:
        paths = paths[::-1]
    ads = [SubprocessBotAdapter(Path(p), name=nm) for nm, p in paths]
    sim = GameSimulation(num_fighters=2, schedule_mode="STANDARD", seed=5000 + i,
                         bot_factories=[(a.name, a.decide) for a in ads], skip_draft_ids={"f_1", "f_2"})
    sm = sim.get_static_map_info()
    for k, a in enumerate(ads):
        fid = f"f_{k + 1}"; a.start(fid, sm); ds = sim.get_draft_state(fid); r = a.draft_decide(ds)
        cards = [c["id"] for c in ds.get("cards", [])]
        sim.select_draft_power(fid, r.get("power_id") if r.get("power_id") in cards else cards[0])
    hero_f = next(f for f in sim.fighters if f.name == "HERO")
    last_src = {"v": ""}
    orig = sim._apply_damage

    def ad(target, raw_dmg, *a, **kw):
        if target is hero_f and raw_dmg > 0:
            src = kw.get("attacker") if "attacker" in kw else (a[0] if a else None)
            el = kw.get("element") if "element" in kw else (a[1] if len(a) > 1 else None)
            nm = getattr(src, "name", None) or f"mob/env-{getattr(el, 'value', el)}"
            last_src["v"] = f"{hero_f.form.value}:{nm}"
        return orig(target, raw_dmg, *a, **kw)
    sim._apply_damage = ad
    human_ticks = 0
    prev_form = hero_f.form
    death = ""
    earned, lastc = 0, hero_f.coins
    c2000 = None
    reasons = Counter()
    trans = []  # (tick, from, to, energy_before)
    e_prev = hero_f.energy
    try:
        while not sim.is_finished() and sim.tick < maxt:
            sim.step()
            if hero_f.form == FormState.HUMAN:
                human_ticks += 1
            if hero_f.form == FormState.ELIMINATED and not death:
                death = f"prev={prev_form.value} last={last_src['v']}"
            if hero_f.form != prev_form and hero_f.form != FormState.ELIMINATED:
                ctl = next(f for f in sim.fighters if f is not hero_f)
                trans.append((sim.tick, prev_form.value[:1], hero_f.form.value[:1], round(e_prev, 1),
                              round(((ctl.x - hero_f.x) ** 2 + (ctl.y - hero_f.y) ** 2) ** 0.5, 1), str(hero_f.last_decision)[:16]))
            e_prev = hero_f.energy
            if hero_f.form != FormState.ELIMINATED:
                prev_form = hero_f.form
                reasons[str(hero_f.last_decision)[:18]] += 1
            if hero_f.coins > lastc:
                earned += hero_f.coins - lastc
            lastc = hero_f.coins
            if sim.tick == 2000:
                c2000 = earned
        alive = [f.name for f in sim.fighters if f.form != FormState.ELIMINATED]
        win = "WIN" if alive == ["HERO"] else ("LOSS" if alive == ["CTL"] else "OPEN")
        tel = ads[1 if i % 2 else 0].telemetry
        return dict(win=win, ticks=sim.tick, human=human_ticks, death=death, c2000=c2000, earned=earned,
                    to=tel.timeouts, crash=bool(getattr(tel, "crashed", False)), inv=getattr(tel, "invalid_outputs", 0),
                    top=reasons.most_common(8), trans=trans[-2:])
    finally:
        for a in ads:
            a.close()


if __name__ == "__main__":
    hero, n = sys.argv[1], int(sys.argv[2])
    maxt = int(sys.argv[3]) if len(sys.argv) > 3 else 18000
    with ProcessPoolExecutor(max_workers=4) as ex:
        ids = [int(x) for x in os.environ["IDS"].split(",")] if os.environ.get("IDS") else list(range(n))
        res = list(ex.map(one, [(i, hero, maxt) for i in ids]))
    for i, r in enumerate(res):
        print(i, r["win"], r["ticks"], f"human {r['human'] / max(1, r['ticks']) * 100:.0f}%", "c2000", r["c2000"],
              "earned", r["earned"], "to", r["to"], "crash", r["crash"], "inv", r["inv"], "|", r["death"], r["trans"] if r["death"] else "")
    print("W/L/O", Counter(r["win"] for r in res))
    print("deaths", Counter(r["death"].split(" last=")[0] for r in res if r["death"]))
    print("death src", Counter(r["death"].split("last=")[-1] for r in res if r["death"]))
    c = [r["c2000"] for r in res if r["c2000"] is not None]
    print("avg c2000", sum(c) / max(1, len(c)), "avg human%", sum(r["human"] / max(1, r["ticks"]) for r in res) / len(res) * 100)
    tot = Counter()
    for r in res:
        for k, v in r["top"]:
            tot[k] += v
    print("top decisions", tot.most_common(15))
