"""最後一場交手的逐事件紀錄：雙方非 NONE 動作、受到的傷害、能量、距離、必殺槽。"""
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
log = []
orig = sim._apply_damage
def ad(target, raw, attacker, element, *a, **kw):
    e0 = target.energy
    orig(target, raw, attacker, element, *a, **kw)
    if target in (H, C) and e0 - target.energy > 0.5:
        log.append((sim.tick, "DMG", target.name, round(e0 - target.energy, 1), getattr(attacker, 'name', 'env'), round(raw, 1)))
sim._apply_damage = ad
prev = {}
while not sim.is_finished():
    sim.step()
    d = math.hypot(H.x - C.x, H.y - C.y)
    for f in (H, C):
        ld = str(f.last_decision)
        if d < 40 and ("ActionType.NONE" not in ld and "NONE" not in ld.split("(")[-1][:6]):
            pass
        st = (f.form.value, f.driver.special_form_active)
        if prev.get(f.name) != st:
            log.append((sim.tick, "FORM", f.name, st, round(f.energy, 1), round(d, 1)))
            prev[f.name] = st
    if d < 35:
        log.append((sim.tick, "S", round(H.energy, 1), round(C.energy, 1), round(d, 1), H.form.value[:1], C.form.value[:1],
                    round(H.finisher_slots_energy, 2), round(C.finisher_slots_energy, 2), C.driver.power_level, H.driver.power_level,
                    str(C.last_decision)[:34], str(H.last_decision)[:34]))
for a in ads: a.close()
end = sim.tick
print("end", end, "winner", [f.name for f in sim.fighters if f.form.value != "ELIMINATED"])
print("CTL", C.driver.equipped_power, C.driver.equipped_armors, C.driver.equipped_finishers, "lvl", C.driver.power_level)
print("HERO", H.driver.equipped_power, H.driver.equipped_armors, H.driver.equipped_finishers, "lvl", H.driver.power_level)
# 最後一次 CTL 進入 35m 起的紀錄
start = end - 500
lastS = None
for row in log:
    if row[0] < start: continue
    if row[1] == "S":
        if lastS is None or row[0] - lastS >= 10 or row[11] != prevc:
            print(row); lastS = row[0]
        prevc = row[11]
    else:
        print(row)
