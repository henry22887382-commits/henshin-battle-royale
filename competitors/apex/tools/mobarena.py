"""單怪測試場：HERO 對單一隻怪，量受傷、擊殺時間、能量消耗。
Usage: mobarena.py HERO TRIALS   (env MOBS=ELEMENTAL,RANGED,CHARGER,ELITE  WSET=none,triple_cannon,...)"""
import sys, os, math, random
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
ROOT = Path(r"D:/Henry/Documents/變身大亂鬥"); sys.path.insert(0, str(ROOT))
MOBS = os.environ.get("MOBS", "ELEMENTAL,RANGED,CHARGER,ELITE").split(",")
WSET = os.environ.get("WSET", "none,triple_cannon,finisher_sword,pew_bow,clumsy_musket,stretch_spear").split(",")
POWERS = ["bloody_wolf", "perfect_lion", "absolute_iron", "fire_bird", "metal_lion", "blink"]


def trial(args):
    i, hero, mk, wp = args
    from arena.sandbox import SubprocessBotAdapter
    from engine.simulation import GameSimulation
    from engine.models import FormState
    from engine.models import BotAction
    rng = random.Random(i)
    ad = SubprocessBotAdapter(Path(hero), name="HERO")
    sim = GameSimulation(num_fighters=2, schedule_mode="STANDARD", seed=9000 + i,
                         bot_factories=[("HERO", ad.decide), ("DUMMY", lambda o: BotAction())], skip_draft_ids={"f_1", "f_2"})
    sm = sim.get_static_map_info()
    try:
        ad.start("f_1", sm); ds = sim.get_draft_state("f_1"); ad.draft_decide(ds)
        sim.select_draft_power("f_1", ds["cards"][0]["id"])
        ds2 = sim.get_draft_state("f_2"); sim.select_draft_power("f_2", ds2["cards"][0]["id"])
        pool = [m for m in sim.arena.monsters if not m.is_boss and (m.is_elite if mk == "ELITE" else (m.kind == mk and not m.is_elite))
                and 120 < m.x < 380 and 120 < m.y < 380]
        if not pool:
            pool = [m for m in sim.arena.monsters if not m.is_boss and (m.is_elite if mk == "ELITE" else (m.kind == mk and not m.is_elite))]
        mob = rng.choice(pool)
        sim.arena.monsters[:] = [mob]
        h, dmy = sim.fighters[0], sim.fighters[1]
        ang = rng.uniform(0, math.tau)
        h.x, h.y = mob.x + math.cos(ang) * 24, mob.y + math.sin(ang) * 24
        h.x, h.y = sim._find_safe_spawn(h.x, h.y)
        h.driver.equipped_power = rng.choice(POWERS)
        h.driver.equipped_armors = [] if wp == "none" else [wp]
        h.driver.equipped_finishers = []
        h.energy = 100.0
        dmy.x, dmy.y = 480.0, 480.0 if mob.y < 250 else 20.0
        dmy.form = FormState.HUMAN
        hp0, c0 = mob.hp, h.coins
        taken = 0.0
        orig = sim._apply_damage

        def adm(target, raw, *a, **kw):
            nonlocal taken
            if target is h and target.invuln_ticks == 0 and raw > 0:
                taken += raw
            return orig(target, raw, *a, **kw)
        sim._apply_damage = adm
        start = sim.tick
        killed = None
        TR = os.environ.get("TRACE")
        while sim.tick - start < 900:
            hp_before = h.energy
            sim.step()
            if TR:
                print(f"t{sim.tick-start} d{math.hypot(mob.x-h.x,mob.y-h.y):5.2f} mob:{mob.ai_state[:5]} acd{mob.attack_cd:2d} scd{mob.skill_cd:2d} hp{mob.hp:5.1f} | H {h.form.value[:1]} e{h.energy:5.1f} {'HIT' if h.energy < hp_before - 1 else '   '} {str(h.last_decision)[:40]} pj{len(sim.projectiles)}")
            if mob.hp <= 0 or mob.respawn_ticks > 0:
                killed = sim.tick - start
                break
            if h.form == FormState.ELIMINATED:
                break
        return mk, wp, killed, taken, 100.0 - h.energy if h.form != FormState.ELIMINATED else 100.0, h.form.value, mob.hp
    finally:
        ad.close()


if __name__ == "__main__":
    hero, n = sys.argv[1], int(sys.argv[2])
    if os.environ.get("TRACE"):
        print(trial((int(os.environ["TRACE"]), hero, MOBS[0], WSET[0]))); sys.exit()
    jobs = [(i, hero, mk, wp) for i in range(n) for mk in MOBS for wp in WSET]
    with ProcessPoolExecutor(max_workers=4) as ex:
        res = list(ex.map(trial, jobs))
    agg = defaultdict(list)
    for r in res:
        agg[(r[0], r[1])].append(r)
    print(f"{'mob':10s} {'weapon':16s} kill%  avgT  dmgTaken  energyUsed  died")
    for (mk, wp), rs in sorted(agg.items()):
        k = [r for r in rs if r[2] is not None]
        print(f"{mk:10s} {wp:16s} {len(k)/len(rs)*100:4.0f}% {sum(r[2] for r in k)/max(1,len(k)):5.0f} {sum(r[3] for r in rs)/len(rs):8.1f} {sum(r[4] for r in rs)/len(rs):10.1f} {sum(1 for r in rs if r[5]=='ELIMINATED')}")
