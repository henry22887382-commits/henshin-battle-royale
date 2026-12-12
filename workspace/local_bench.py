"""《變身大亂鬥》選手包一鍵本地跑分與遙測工具 (workspace/local_bench.py)

用法範例：
  python local_bench.py --bot submission/bot.py --matches 6 --opponent mix --telemetry
  python local_bench.py --bot submission/bot.py --matches 1 --opponent lv3 --save-replay debug.replay.json
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

WS_DIR = Path(__file__).resolve().parent
ROOT_DIR = WS_DIR
for _cand in (WS_DIR, *WS_DIR.parents):
    if (_cand / "arena").is_dir() and (_cand / "engine").is_dir():
        ROOT_DIR = _cand
        break
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from arena.sandbox import audit_bot_source
from arena.tournament import ContestantSpec, run_sandboxed_match


def _resolve_opponents(kind: str, count: int = 5) -> list[ContestantSpec]:
    sp = WS_DIR / "sparring"
    lv1 = sp / "lv1_basic.py"
    lv2 = sp / "lv2_eco.py"
    lv3 = sp / "lv3_tactical.py"
    if kind == "lv1":
        return [ContestantSpec(f"Lv1_{i}", lv1) for i in range(1, count + 1)]
    if kind == "lv2":
        return [ContestantSpec(f"Lv2_{i}", lv2) for i in range(1, count + 1)]
    if kind == "lv3":
        return [ContestantSpec(f"Lv3_{i}", lv3) for i in range(1, count + 1)]
    # 預設混合梯隊（5 人時為 1×Lv1 + 2×Lv2 + 2×Lv3，人數更多時依此比例循環補齊）
    cycle = [("Lv1", lv1), ("Lv2", lv2), ("Lv2", lv2), ("Lv3", lv3), ("Lv3", lv3)]
    return [ContestantSpec(f"{cycle[i % 5][0]}_{chr(65 + i)}", cycle[i % 5][1]) for i in range(count)]


def main() -> None:
    parser = argparse.ArgumentParser(description="《變身大亂鬥》本地沙盒跑分與遙測器")
    parser.add_argument("--bot", type=str, default="submission/bot.py", help="要測試的選手 Bot 檔案")
    parser.add_argument("--matches", type=int, default=6, help="對戰場數")
    parser.add_argument("--seed", type=int, default=100, help="起始隨機種子")
    parser.add_argument("--opponent", choices=["lv1", "lv2", "lv3", "mix"], default="mix", help="陪練梯隊")
    parser.add_argument("--mode", choices=["COMPACT", "STANDARD"], default="COMPACT", help="節奏模式")
    parser.add_argument("--players", type=int, default=6, help="每場總人數（含你自己，2~10，預設 6）")
    parser.add_argument("--telemetry", action="store_true", help="顯示詳細延遲、超時與卡牆遙測")
    parser.add_argument("--save-replay", type=str, default="", help="將最後一場輸出為回放檔")
    args = parser.parse_args()

    bot_path = Path(args.bot)
    if not bot_path.is_absolute():
        bot_path = (WS_DIR / bot_path).resolve()
    if not bot_path.exists():
        print(f"[ERROR] 找不到 Bot 檔案: {bot_path}")
        sys.exit(1)

    audit = audit_bot_source(bot_path)
    if not audit.ok:
        print("[AUDIT FAILED] 靜態安全稽核未通過：")
        for v in audit.violations:
            print("  -", v)
        sys.exit(2)

    players = max(2, min(10, args.players))
    opps = _resolve_opponents(args.opponent, players - 1)
    wins = 0
    total_pts = 0
    total_place = 0
    total_kills = 0
    total_dmg = 0.0
    total_timeouts = 0
    total_invalid = 0
    total_stuck = 0
    total_apm_throt = 0
    avg_ms_list: list[float] = []
    max_p99 = 0.0
    crashes = 0

    for i in range(args.matches):
        seed = args.seed + i
        # 輪換選手出生座位（0..5）
        seat = i % players
        lineup = opps[:seat] + [ContestantSpec("YOU", bot_path)] + opps[seat:]
        replay_out = Path(args.save_replay) if (args.save_replay and i == args.matches - 1) else None
        res = run_sandboxed_match(
            lineup,
            seed=seed,
            schedule_mode=args.mode,
            save_replay_path=replay_out,
        )
        mine = next(r for r in res["results"] if r["name"] == "YOU")
        if mine["placement"] == 1:
            wins += 1
        total_pts += mine["points"]
        total_place += mine["placement"]
        total_kills += mine["kills"]
        total_dmg += mine["damage_dealt"]
        total_stuck += mine["stuck_ticks"]
        total_apm_throt += mine["apm_throttled"]
        tel = mine["telemetry"]
        total_timeouts += tel["timeouts"]
        total_invalid += tel["invalid_outputs"]
        if tel["crashed"] or tel["disqualified"]:
            crashes += 1
        avg_ms_list.append(tel["avg_ms"])
        max_p99 = max(max_p99, tel["p99_ms"])
        print(
            f"  Match {i + 1:02d}/{args.matches} (seed={seed}, seat={seat + 1}): "
            f"名次 #{mine['placement']} | 積分 {mine['points']:2d} | 擊殺 {mine['kills']} | "
            f"傷害 {mine['damage_dealt']:5.1f} | Power={mine['power']} Lv.{mine['power_level']} | "
            f"耗時 avg={tel['avg_ms']:.2f}ms p99={tel['p99_ms']:.2f}ms"
            + (f" [DQ: {tel['dq_reason']}]" if tel["disqualified"] else "")
        )

    m = max(1, args.matches)
    print("\n================ 本地跑分總結 ================")
    print(f"選手檔案 : {bot_path.name} (AST 稽核通過)")
    print(f"對戰設定 : {args.matches} 場 | {players} 人局 | 陪練={args.opponent} | 模式={args.mode}")
    print(f"吃雞勝率 : {wins}/{args.matches} ({wins / m * 100:.1f}%)")
    print(f"平均名次 : #{total_place / m:.2f} | 平均積分 : {total_pts / m:.2f}")
    print(f"場均擊殺 : {total_kills / m:.2f} | 場均傷害 : {total_dmg / m:.1f}")
    if args.telemetry:
        avg_ms = sum(avg_ms_list) / len(avg_ms_list)
        print("---------------- 遙測診斷 ----------------")
        print(f"推論耗時 : avg={avg_ms:.3f}ms | worst_p99={max_p99:.3f}ms (預算 20ms)")
        print(f"異常統計 : timeouts={total_timeouts} | invalid={total_invalid} | crashes_or_dq={crashes}")
        print(f"行為診斷 : 場均卡牆={total_stuck / m:.1f} ticks | 場均APM節流={total_apm_throt / m:.1f} 次")
    if args.save_replay:
        print(f"回放已存 : {args.save_replay}")


if __name__ == "__main__":
    main()
