"""Economy timeline Apex vs control (1v1). Usage: econ.py HERO N"""
import sys, math
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
ROOT = Path(r"D:/Henry/Documents/變身大亂鬥"); sys.path.insert(0, str(ROOT))
CONTROL = ROOT / "bots" / "uploaded" / "Goal_control.py"
CK = (1000, 2000, 3000, 4000, 6000, 8000)
WEP = {"triple_cannon", "creation_gauntlet", "finisher_sword", "agile_whip", "reaper_scythe", "stretch_spear", "breaker_hammer", "clumsy_musket", "flamethrower", "pew_bow"}

def one(args):
    i, hero = args
    from arena.sandbox import SubprocessBotAdapter
    from engine.simulation import GameSimulation
    paths = [("HERO", hero), ("CTL", CONTROL)]
    if i % 2: paths = paths[::-1]
    ads = [SubprocessBotAdapter(Path(p), name=nm) for nm, p in paths]
    sim = GameSimulation(num_fighters=2, schedule_mode="STANDARD", seed=5000 + i,
                         bot_factories=[(a.name, a.decide) for a in ads], skip_draft_ids={"f_1", "f_2"})
    sm = sim.get_static_map_info()
    for k, a in enumerate(ads):
        fid = f"f_{k + 1}"; a.start(fid, sm); ds = sim.get_draft_state(fid); r = a.draft_decide(ds)
        cards = [c["id"] for c in ds.get("cards", [])]
        sim.select_draft_power(fid, r.get("power_id") if r.get("power_id") in cards else cards[0])
    out = {"HERO": {}, "CTL": {}}
    gained = {"HERO": 0, "CTL": 0}
    last = {f.name: f.coins for f in sim.fighters}
    shop = {"HERO": defaultdict(int), "CTL": defaultdict(int)}
    orig = sim._handle_interact
    def hi(f, act):
        if act.interact_kind and act.interact_kind != "PICKUP":
            shop[f.name][act.interact_kind] += 1
        return orig(f, act)
    sim._handle_interact = hi
    try:
        while not sim.is_finished() and sim.tick <= max(CK):
            sim.step()
            for f in sim.fighters:
                if f.coins > last[f.name]:
                    gained[f.name] += f.coins - last[f.name]
                last[f.name] = f.coins
                if sim.tick in CK:
                    out[f.name][sim.tick] = (gained[f.name], f.driver.power_level + (10 if f.driver.special_form_active else 0) * 0, int(any(a in WEP for a in f.driver.equipped_armors + f.bag_armors)), f.form.value[:1])
    finally:
        for a in ads: a.close()
    return out, {k: dict(v) for k, v in shop.items()}

if __name__ == "__main__":
    hero, n = sys.argv[1], int(sys.argv[2])
    with ProcessPoolExecutor(max_workers=4) as ex:
        res = list(ex.map(one, [(i, hero) for i in range(n)]))
    for nm in ("HERO", "CTL"):
        print(nm)
        for t in CK:
            vals = [r[0][nm][t] for r in res if t in r[0][nm]]
            if vals:
                print(f"  t{t}: earned {sum(v[0] for v in vals)/len(vals):5.1f}  lvl {sum(v[1] for v in vals)/len(vals):.2f}  hasWeapon {sum(v[2] for v in vals)/len(vals)*100:4.0f}%  n{len(vals)}")
        tot = defaultdict(int)
        for r in res:
            for k, v in r[1][nm].items(): tot[k] += v
        print("  shop/interact:", {k: round(v / n, 2) for k, v in tot.items()})
