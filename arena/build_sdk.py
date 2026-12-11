"""從 engine/pools.py 自動產生零依賴的唯讀選手 SDK：workspace/arena_sdk.py。"""
from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.pools import ARMOR_POOL, FINISHER_POOL, POWER_POOL


def _clean(obj: object) -> dict:
    d = dataclasses.asdict(obj)
    for k, v in list(d.items()):
        if hasattr(v, "value"):
            d[k] = v.value
    return d


def build_arena_sdk(output_path: Path | None = None) -> Path:
    out = output_path or (ROOT / "workspace" / "arena_sdk.py")
    p_data = {k: _clean(v) for k, v in POWER_POOL.items()}
    a_data = {k: _clean(v) for k, v in ARMOR_POOL.items()}
    f_data = {k: _clean(v) for k, v in FINISHER_POOL.items()}

    content = f'''"""《變身大亂鬥》官方唯讀選手 SDK (arena_sdk.py)
嚴禁修改此檔案！正式評測時裁判端會強制使用官方原版覆蓋。
僅使用 Python 標準函式庫，與引擎完全解耦。
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from typing import Any


class ActionType:
    NONE = "NONE"
    ATTACK = "ATTACK"
    DODGE = "DODGE"
    DEFEND = "DEFEND"
    Z_MOBILITY = "Z_MOBILITY"
    POWER_ACTIVE = "POWER_ACTIVE"
    ARMOR_SPECIAL = "ARMOR_SPECIAL"
    FINISHER = "FINISHER"
    TRANSFORM = "TRANSFORM"
    DETRANSFORM = "DETRANSFORM"
    SPECIAL_FORM = "SPECIAL_FORM"
    SWAP_POWER = "SWAP_POWER"
    SWAP_ARMOR = "SWAP_ARMOR"
    SWAP_FINISHER = "SWAP_FINISHER"
    SWITCH_ATTACK_MODE = "SWITCH_ATTACK_MODE"
    INTERACT = "INTERACT"


class Element:
    NONE = "NONE"
    FIRE = "FIRE"
    WATER = "WATER"
    ELECTRIC = "ELECTRIC"
    WIND = "WIND"
    ICE = "ICE"


class StatusType:
    WET = "WET"
    BURN = "BURN"
    PARALYZE = "PARALYZE"
    POISON = "POISON"
    FREEZE = "FREEZE"
    SLEEP = "SLEEP"
    STUN = "STUN"


@dataclass
class BotAction:
    move_x: float = 0.0
    move_y: float = 0.0
    aim_x: float = 1.0
    aim_y: float = 0.0
    action: str = ActionType.NONE
    slot_index: int = 0
    item_id: str = ""
    interact_kind: str = ""
    target_x: float | None = None
    target_y: float | None = None
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {{
            "move_x": round(float(self.move_x), 4),
            "move_y": round(float(self.move_y), 4),
            "aim_x": round(float(self.aim_x), 4),
            "aim_y": round(float(self.aim_y), 4),
            "action": str(self.action),
            "slot_index": int(self.slot_index),
            "item_id": str(self.item_id),
            "interact_kind": str(self.interact_kind),
            "target_x": round(float(self.target_x), 3) if self.target_x is not None else None,
            "target_y": round(float(self.target_y), 3) if self.target_y is not None else None,
            "reason": str(self.reason)[:40],
        }}


POWER_DATA: dict[str, dict[str, Any]] = json.loads(r"""{json.dumps(p_data, ensure_ascii=False, indent=2)}""")

ARMOR_DATA: dict[str, dict[str, Any]] = json.loads(r"""{json.dumps(a_data, ensure_ascii=False, indent=2)}""")

FINISHER_DATA: dict[str, dict[str, Any]] = json.loads(r"""{json.dumps(f_data, ensure_ascii=False, indent=2)}""")

ELEMENTAL_LOOT_MAP: dict[str, list[tuple[str, str]]] = {{
    "FIRE": [("ARMOR", "fire_armor"), ("ARMOR", "flamethrower"), ("FINISHER", "blazing_strike")],
    "WATER": [("ARMOR", "water_armor"), ("FINISHER", "tidal_surf")],
    "ELECTRIC": [("ARMOR", "electric_armor"), ("ARMOR", "stun_baton"), ("FINISHER", "thunder_circle")],
    "WIND": [("ARMOR", "wind_armor"), ("FINISHER", "ki_fist")],
    "ICE": [("ARMOR", "ice_armor"), ("FINISHER", "permafrost_spin")],
}}


class BaseArenaBot:
    """選手只需繼承此類別並實作 decide(obs)，可選覆寫 on_init / draft_decide。"""

    name: str = "UnnamedBot"

    def on_init(self, fighter_id: str, static_map: dict[str, Any]) -> None:
        self.fighter_id = fighter_id
        self.static_map = static_map

    def draft_decide(self, draft_state: dict[str, Any]) -> dict[str, Any]:
        cards = draft_state.get("cards", [])
        if not cards:
            return {{"decision": "SELECT", "power_id": ""}}
        best = max(cards, key=lambda c: (c.get("tier", 1), c.get("atk_mult", 1.0) + c.get("speed_mult", 1.0)))
        return {{"decision": "SELECT", "power_id": best["id"]}}

    def decide(self, obs: dict[str, Any]) -> BotAction:
        return BotAction()


def run_bot(bot_cls: type[BaseArenaBot]) -> None:
    """標準 JSONL 子進程入口：讀取 stdin 訊息並於 stdout 回傳決策 JSON。"""
    bot = bot_cls()
    out = sys.stdout
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        mtype = msg.get("type", "")
        if mtype == "init":
            bot.on_init(str(msg.get("fighter_id", "")), msg.get("static_map") or {{}})
            out.write(json.dumps({{"type": "ready", "name": getattr(bot, "name", bot_cls.__name__)}}, ensure_ascii=False) + "\\n")
            out.flush()
        elif mtype == "draft":
            resp = bot.draft_decide(msg.get("state") or {{}})
            if not isinstance(resp, dict):
                resp = {{"decision": "SELECT", "power_id": ""}}
            out.write(json.dumps(resp, ensure_ascii=False) + "\\n")
            out.flush()
        elif mtype == "tick":
            act = bot.decide(msg.get("obs") or {{}})
            payload = act.to_dict() if isinstance(act, BotAction) else (act if isinstance(act, dict) else BotAction().to_dict())
            out.write(json.dumps(payload, ensure_ascii=False) + "\\n")
            out.flush()
        elif mtype == "shutdown":
            break
'''
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content, encoding="utf-8")
    return out


if __name__ == "__main__":
    p = build_arena_sdk()
    print(f"Built {p} ({p.stat().st_size} bytes)")
