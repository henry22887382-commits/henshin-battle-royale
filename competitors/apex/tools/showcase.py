"""無狀態同裝備隨機對決（Apex vs Goal_control）+ 精彩錄影 Show + 極端配裝自己打自己。"""
from __future__ import annotations

import json
import math
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(r"D:/Henry/Documents/變身大亂鬥")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from arena.sandbox import SubprocessBotAdapter
from engine.models import FormState
from engine.replay import ActionReplayRecorder, apply_replay_setup
from engine.simulation import GameSimulation
from workspace.arena_sdk import ARMOR_DATA, FINISHER_DATA, POWER_DATA

APEX = ROOT / "competitors" / "apex" / "submission" / "bot.py"
CTL = ROOT / "bots" / "uploaded" / "Goal_control.py"
REPLAY_DIR = ROOT / "replays"

REGULAR_POWERS = [k for k, v in POWER_DATA.items() if not v.get("is_final_only")]
ALL_ARMORS = list(ARMOR_DATA.keys())
WEAPON_ARMORS = [k for k, v in ARMOR_DATA.items() if v.get("changes_basic_attack")]
PASSIVE_ARMORS = [k for k, v in ARMOR_DATA.items() if not v.get("changes_basic_attack")]
ALL_FINISHERS = list(FINISHER_DATA.keys())


def apply_loadout(sim: GameSimulation, loadout: dict[str, Any], dist: float = 18.0) -> None:
    """把雙方設為完全相同的無狀態起手：中格 (2,2) 100×100m 決鬥場、視野內 18m 對稱起手、滿能滿槽、同裝備、清怪。"""
    sim.arena.monsters.clear()
    if hasattr(sim.arena, "drops"):
        sim.arena.drops.clear()
    if hasattr(sim, "drops"):
        sim.drops.clear()
    # 鎖定中格 (2,2) 為唯一安全格，避免雙方往 500×500 大地圖四散逛街導致 0 傷害平手
    for r in range(5):
        for c in range(5):
            if (r, c) != (2, 2):
                sim.arena.grid_status[r][c] = "DROPPED"
                sim.arena.grid_countdown[r][c] = 0
            else:
                sim.arena.grid_status[r][c] = "SAFE"
                sim.arena.grid_countdown[r][c] = 0
    # 找中格內不被障礙擋住的對稱起點
    half = dist * 0.5
    cx, cy = 250.0, 250.0
    obs = getattr(sim.arena, "obstacles", [])
    def clear(x: float, y: float) -> bool:
        for o in obs:
            hw = getattr(o, "w", 3.0) * 0.5 + 1.5
            hh = getattr(o, "d", getattr(o, "h", 3.0)) * 0.5 + 1.5
            if abs(x - o.x) < hw and abs(y - o.y) < hh:
                return False
        return True
    for dy in (0.0, 12.0, -12.0, 24.0, -24.0, 32.0, -32.0):
        if clear(cx - half, cy + dy) and clear(cx + half, cy + dy):
            cy = cy + dy
            break
    positions = [(cx - half, cy, 1.0, 0.0), (cx + half, cy, -1.0, 0.0)]
    for idx, f in enumerate(sim.fighters):
        px, py, fx, fy = positions[idx % 2]
        f.x, f.y = px, py
        f.facing_x, f.facing_y = fx, fy
        f.vx, f.vy = 0.0, 0.0
        f.form = FormState.TRANSFORMED
        f.energy = float(loadout.get("energy", 100.0))
        f.finisher_slots_energy = float(loadout.get("slots", 2.0))
        f.invuln_ticks = 0
        f.driver.equipped_power = loadout["power"]
        lvl = int(loadout.get("level", 2))
        f.driver.power_level = lvl
        f.driver.special_form_unlocked = bool(loadout.get("special_unlocked", lvl >= 3))
        f.driver.special_form_active = False
        armors = list(loadout.get("armors", []))
        finishers = list(loadout.get("finishers", []))
        f.driver.armor_slots = max(1, len(armors))
        f.driver.finisher_slots = max(1, len(finishers))
        f.driver.equipped_armors = armors
        f.driver.equipped_finishers = finishers
        f.driver.bag_armors = []
        f.driver.bag_finishers = []
        f.driver.bag_powers = []


def random_loadout(seed: int) -> dict[str, Any]:
    rng = random.Random(seed)
    power = rng.choice(REGULAR_POWERS)
    lvl = rng.choice([1, 2, 3])
    n_arm = rng.choice([1, 2])
    armors = [rng.choice(WEAPON_ARMORS)]
    if n_arm == 2:
        pool = [a for a in ALL_ARMORS if a != armors[0]]
        armors.append(rng.choice(pool))
    n_fin = rng.choice([1, 2])
    finishers = rng.sample(ALL_FINISHERS, k=n_fin)
    return {
        "power": power,
        "level": lvl,
        "armors": armors,
        "finishers": finishers,
        "special_unlocked": lvl >= 3,
    }


def run_duel(
    bot_a: Path,
    name_a: str,
    bot_b: Path,
    name_b: str,
    loadout: dict[str, Any],
    seed: int,
    max_ticks: int = 2400,
    dist: float = 18.0,
    record_replay: Path | None = None,
    replay_title: str = "",
) -> dict[str, Any]:
    ads = [
        SubprocessBotAdapter(bot_a, name=name_a),
        SubprocessBotAdapter(bot_b, name=name_b),
    ]
    sim = GameSimulation(
        num_fighters=2,
        schedule_mode="STANDARD",
        seed=seed,
        bot_factories=[(a.name, a.decide) for a in ads],
        skip_draft_ids={"f_1", "f_2"},
    )
    setup = {"kind": "duel_arena", "loadout": loadout, "dist": dist}
    recorder = ActionReplayRecorder.attach(sim, setup=setup) if record_replay is not None else None
    sm = sim.get_static_map_info()
    for k, a in enumerate(ads):
        fid = f"f_{k + 1}"
        a.start(fid, sm)
        sim.select_draft_power(fid, loadout["power"])
    apply_replay_setup(sim, setup)

    dmg_dealt = {name_a: 0.0, name_b: 0.0}
    orig_dmg = sim._apply_damage

    def hooked_dmg(target, raw, attacker, element, *args, **kwargs):
        e0 = target.energy
        orig_dmg(target, raw, attacker, element, *args, **kwargs)
        dealt = max(0.0, e0 - target.energy)
        an = getattr(attacker, "name", "")
        if an in dmg_dealt:
            dmg_dealt[an] += dealt

    sim._apply_damage = hooked_dmg

    while not sim.is_finished() and sim.tick < max_ticks:
        sim.step()

    alive = [f.name for f in sim.fighters if f.form != FormState.ELIMINATED]
    winner = alive[0] if len(alive) == 1 else "DRAW"
    ticks = sim.tick
    crashes = {a.name: getattr(getattr(a, "stats", None), "crashed", False) for a in ads}
    timeouts = {a.name: getattr(getattr(a, "stats", None), "timeouts", 0) for a in ads}
    for a in ads:
        a.close()

    if record_replay is not None and recorder is not None:
        REPLAY_DIR.mkdir(parents=True, exist_ok=True)
        recorder.save(
            record_replay,
            meta={
                "title": replay_title or record_replay.stem,
                "winner": winner,
                "total_kills": 1 if winner != "DRAW" else 0,
                "total_damage": round(sum(dmg_dealt.values()), 1),
                "ticks": ticks,
                "loadout": loadout,
            },
        )

    return {
        "seed": seed,
        "winner": winner,
        "ticks": ticks,
        "dmg": {k: round(v, 1) for k, v in dmg_dealt.items()},
        "loadout": loadout,
        "crashes": crashes,
        "timeouts": timeouts,
    }


def _worker_equal(args: tuple[int, int]) -> dict[str, Any]:
    pair_idx, swap = args
    lo = random_loadout(9000 + pair_idx)
    if swap == 0:
        res = run_duel(APEX, "APEX", CTL, "CTL", lo, seed=9100 + pair_idx * 2)
    else:
        res = run_duel(CTL, "CTL", APEX, "APEX", lo, seed=9100 + pair_idx * 2 + 1)
    res["pair"] = pair_idx
    res["swap"] = swap
    return res


EXTREME_MIRRORS: list[tuple[str, str, dict[str, Any], int]] = [
    (
        "apex_mirror_01_gods_timestop_divine.replay.json",
        "【極端鏡像1】神明對決：時間之力×時停×聖裁×三連砲",
        {
            "power": "time_power",
            "level": 3,
            "armors": ["triple_cannon", "reflect_cloak"],
            "finishers": ["god_time_count", "divine_judgment"],
            "special_unlocked": True,
        },
        9501,
    ),
    (
        "apex_mirror_02_oneshot_iaido_assassin.replay.json",
        "【極端鏡像2】一擊必殺刺客戰：瞬移×拔刀×刺客秘術×死神鐮刀",
        {
            "power": "blink",
            "level": 3,
            "armors": ["reaper_scythe", "blink_boots"],
            "finishers": ["iaido_finisher", "assassin_art"],
            "special_unlocked": True,
        },
        9502,
    ),
    (
        "apex_mirror_03_sky_meteor_nuke.replay.json",
        "【極端鏡像3】空中核爆對轟：混沌麒麟×真最終幻想墜擊×聖潔之舞×創世拳套",
        {
            "power": "chaos_qilin",
            "level": 3,
            "armors": ["creation_gauntlet", "angel_wings"],
            "finishers": ["true_final_fantasy_drop", "sacred_dance"],
            "special_unlocked": True,
        },
        9503,
    ),
    (
        "apex_mirror_04_cc_element_hell.replay.json",
        "【極端鏡像4】控場元素地獄：完美雄獅×火焰槍×電擊棒×安魂搖籃曲×永凍旋風×雷鳴領域",
        {
            "power": "perfect_lion",
            "level": 3,
            "armors": ["flamethrower", "stun_baton", "clairvoyance"],
            "finishers": ["requiem_lullaby", "permafrost_spin", "thunder_circle"],
            "special_unlocked": True,
        },
        9508,
    ),
]


def main() -> None:
    n_pairs = int(sys.argv[1]) if len(sys.argv) > 1 else 24
    print(f"=== Part 1: 無狀態同裝備隨機對決 ({n_pairs} 組配裝 × 換邊 = {n_pairs * 2} 場) ===")
    jobs = [(p, s) for p in range(n_pairs) for s in (0, 1)]
    with ProcessPoolExecutor(max_workers=4) as ex:
        results = list(ex.map(_worker_equal, jobs))

    wins = sum(1 for r in results if r["winner"] == "APEX")
    losses = sum(1 for r in results if r["winner"] == "CTL")
    draws = sum(1 for r in results if r["winner"] == "DRAW")
    by_lvl = {1: [0, 0, 0], 2: [0, 0, 0], 3: [0, 0, 0]}
    pair_both_win = 0
    pair_split = 0
    pair_both_loss = 0
    for p in range(n_pairs):
        pr = [r for r in results if r["pair"] == p]
        pw = sum(1 for r in pr if r["winner"] == "APEX")
        pl = sum(1 for r in pr if r["winner"] == "CTL")
        if pw == 2:
            pair_both_win += 1
        elif pl == 2:
            pair_both_loss += 1
        else:
            pair_split += 1
    for r in results:
        lv = r["loadout"]["level"]
        if r["winner"] == "APEX":
            by_lvl[lv][0] += 1
        elif r["winner"] == "CTL":
            by_lvl[lv][1] += 1
        else:
            by_lvl[lv][2] += 1

    print(f"總戰績: APEX {wins}W / {losses}L / {draws}D (勝率 {wins / max(1, wins + losses) * 100:.1f}%)")
    print(f"成對配裝統計: 雙殺 {pair_both_win} 組 | 1勝1敗 {pair_split} 組 | 被雙殺 {pair_both_loss} 組")
    for lv in (1, 2, 3):
        w, l, d = by_lvl[lv]
        print(f"  Lv.{lv}: {w}W / {l}L / {d}D")
    avg_t = sum(r["ticks"] for r in results) / max(1, len(results))
    print(f"平均交戰時長: {avg_t:.0f} ticks ({avg_t / 20.0:.1f}s)")

    print("\n=== Part 2: 錄製 2 場 Apex vs CTL 精彩實戰 Show ===")
    apex_wins = [r for r in results if r["winner"] == "APEX" and 80 <= r["ticks"] <= 1400]
    apex_wins.sort(key=lambda r: (r["dmg"]["APEX"] + r["dmg"]["CTL"], r["loadout"]["level"]), reverse=True)
    picked: list[dict[str, Any]] = []
    seen_pairs: set[int] = set()
    for r in apex_wins:
        if r["pair"] not in seen_pairs:
            picked.append(r)
            seen_pairs.add(r["pair"])
        if len(picked) >= 2:
            break
    for idx, r in enumerate(picked, 1):
        lo = r["loadout"]
        fname = f"apex_show_{idx:02d}_vs_ctl.replay.json"
        title = f"【Apex Show #{idx}】同裝對決 Lv.{lo['level']} {lo['power']} ({'+'.join(lo['armors'])} / {'+'.join(lo['finishers'])})"
        if r["swap"] == 0:
            rec = run_duel(APEX, "APEX", CTL, "CTL", lo, seed=r["seed"], record_replay=REPLAY_DIR / fname, replay_title=title)
        else:
            rec = run_duel(CTL, "CTL", APEX, "APEX", lo, seed=r["seed"], record_replay=REPLAY_DIR / fname, replay_title=title)
        print(f"  已存錄影: replays/{fname} | 勝者={rec['winner']} ticks={rec['ticks']} dmg={rec['dmg']}")

    print("\n=== Part 3: 錄製 4 場極端配裝 Apex vs Apex 自己打自己 ===")
    for fname, title, lo, seed in EXTREME_MIRRORS:
        rec = run_duel(
            APEX, "APEX-紅", APEX, "APEX-藍", lo, seed=seed, max_ticks=2400, dist=18.0,
            record_replay=REPLAY_DIR / fname, replay_title=title,
        )
        print(f"  已存錄影: replays/{fname} | 勝者={rec['winner']} ticks={rec['ticks']} dmg={rec['dmg']}")


if __name__ == "__main__":
    main()
