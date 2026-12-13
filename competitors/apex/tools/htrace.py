import sys, math
from pathlib import Path
ROOT = Path(r"D:/Henry/Documents/變身大亂鬥"); sys.path.insert(0, str(ROOT))
CONTROL = ROOT / "bots" / "uploaded" / "Goal_control.py"
from arena.sandbox import SubprocessBotAdapter
from engine.simulation import GameSimulation
from engine.models import FormState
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
log = []
try:
    while not sim.is_finished():
        sim.step()
        pj = [p for p in sim.projectiles if p.owner_id == C.id]
        pjd = min([math.hypot(p.x - H.x, p.y - H.y) for p in pj] or [99])
        log.append(f"t{sim.tick} H:{H.form.value[:1]} e{H.energy:5.1f} dcd{H.detransform_cd:2d} inv{H.invuln_ticks:2d} | C:{C.form.value[:1]} e{C.energy:5.1f} d{math.hypot(C.x-H.x,C.y-H.y):5.1f} pj{pjd:5.1f} {C.driver.equipped_armors} | H:{str(H.last_decision)[:16]} C:{str(C.last_decision)[:14]}")
        if H.form == FormState.ELIMINATED: break
finally:
    for a in ads: a.close()
print("\n".join(log[-int(sys.argv[3]):][::int(sys.argv[4])]))
