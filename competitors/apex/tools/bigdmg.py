import sys, math
from pathlib import Path
ROOT = Path(r"D:/Henry/Documents/變身大亂鬥"); sys.path.insert(0, str(ROOT))
CONTROL = ROOT / "bots" / "uploaded" / "Goal_control.py"
from arena.sandbox import SubprocessBotAdapter
from engine.simulation import GameSimulation
hero, i = sys.argv[1], int(sys.argv[2])
paths = [("HERO", hero), ("CTL", CONTROL)]
if i % 2: paths = paths[::-1]
ads = [SubprocessBotAdapter(Path(p), name=nm) for nm, p in paths]
sim = GameSimulation(num_fighters=2, schedule_mode="STANDARD", seed=5000 + i, bot_factories=[(a.name, a.decide) for a in ads], skip_draft_ids={"f_1", "f_2"})
sm = sim.get_static_map_info()
for k, a in enumerate(ads):
    fid = f"f_{k+1}"; a.start(fid, sm); ds = sim.get_draft_state(fid); r = a.draft_decide(ds)
    cards = [c["id"] for c in ds.get("cards", [])]
    sim.select_draft_power(fid, r.get("power_id") if r.get("power_id") in cards else cards[0])
H = next(f for f in sim.fighters if f.name == "HERO"); C = next(f for f in sim.fighters if f.name == "CTL")
orig = sim._apply_damage
def ad(target, raw, attacker, element, *a, **kw):
    e0 = target.energy
    orig(target, raw, attacker, element, *a, **kw)
    if target is H and e0 - target.energy > 12:
        print(f"t{sim.tick} raw{raw:.1f} lost{e0-target.energy:.1f} H{H.form.value[:1]} by {getattr(attacker,'name',None)} C:{str(C.last_decision)[:30]} fin{C.driver.equipped_finishers} pow{C.driver.equipped_power} lvl{C.driver.power_level} sf{C.driver.special_form_active} H:{str(H.last_decision)[:20]} Harm{H.driver.equipped_armors} Hdef{H.defend_ticks}")
sim._apply_damage = ad
try:
    while not sim.is_finished(): sim.step()
finally:
    for a in ads: a.close()
