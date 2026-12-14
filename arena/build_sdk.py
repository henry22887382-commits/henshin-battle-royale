"""從引擎定義自動產生零依賴選手 SDK（workspace/arena_sdk.py）與新版 API 協議文件。

自動同步來源：
- engine.models: ActionType, Element, StatusType, AttackMode, FormState, ZLayer, BotAction
- engine.pools: POWER_POOL, ARMOR_POOL, FINISHER_POOL
- engine.simulation: obs 觀測欄位與經濟成本規則
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.models import ActionType, AttackMode, BotAction, Element, FormState, StatusType, ZLayer
from engine.pools import ARMOR_POOL, FINISHER_POOL, POWER_POOL, get_elemental_loot_map
from engine.world_objects import export_world_schema

PROTOCOL_VERSION = "2.1.0"

_BOT_ACTION_HINTS: dict[str, str] = {
    "move_x": "float (-1.0..1.0)",
    "move_y": "float (-1.0..1.0)",
    "interact_kind": "PICKUP | DRAW_ITEM | SELL_EXTRA | UPGRADE_POWER | UPGRADE_DRIVER",
    "target_x": "float | None (兩段式必殺/投擲指定座標)",
    "reason": "str (<=40 chars, Replay 顯示)",
}


def get_elemental_loot_json_map() -> dict[str, list[tuple[str, str]]]:
    """從 engine.pools.get_elemental_loot_map() 動態取得元素掉落表。"""
    return {elem.value: items for elem, items in get_elemental_loot_map().items()}


def build_obs_schema() -> dict[str, Any]:
    """從 GameSimulation.build_observation 與 engine.models.BotAction 動態反射觀測與動作結構。"""
    from engine.simulation import GameSimulation

    sim = GameSimulation(seed=0)
    sample_obs = sim.build_observation(sim.fighters[0])
    sample_self = sample_obs.get("self", {})
    sample_cd = sample_self.get("cooldowns", {})

    bot_action_fields: dict[str, str] = {}
    for f in dataclasses.fields(BotAction):
        hint = _BOT_ACTION_HINTS.get(f.name)
        bot_action_fields[f.name] = hint if hint else str(f.type)

    return {
        "top_level": list(sample_obs.keys()),
        "self_fields": list(sample_self.keys()),
        "cooldown_fields": list(sample_cd.keys()),
        "bot_action_fields": bot_action_fields,
        "constraints": {
            "tick_rate": 20,
            "obs_delay_ticks": 3,
            "apm_limit_per_20_ticks": 6,
            "init_timeout_ms": 1500,
            "draft_timeout_ms": 500,
            "tick_timeout_ms": 20,
            "max_timeouts_before_dq": 30,
        },
    }


def _bot_action_class_code() -> str:
    """從 engine.models.BotAction 動態產生零依賴 SDK 的 BotAction dataclass。"""
    lines = ["@dataclass", "class BotAction:"]
    dict_lines = ["    def to_dict(self) -> dict[str, Any]:", "        return {"]
    for f in dataclasses.fields(BotAction):
        if f.name == "action":
            lines.append("    action: str = ActionType.NONE")
            dict_lines.append('            "action": str(self.action),')
        elif f.name in ("move_x", "move_y", "aim_x", "aim_y"):
            lines.append(f"    {f.name}: float = {f.default!r}")
            dict_lines.append(f'            "{f.name}": round(float(self.{f.name}), 4),')
        elif f.name in ("target_x", "target_y"):
            lines.append(f"    {f.name}: float | None = None")
            dict_lines.append(
                f'            "{f.name}": round(float(self.{f.name}), 3) if self.{f.name} is not None else None,'
            )
        elif f.name == "reason":
            lines.append('    reason: str = ""')
            dict_lines.append('            "reason": str(self.reason)[:40],')
        elif isinstance(f.default, int):
            lines.append(f"    {f.name}: int = {f.default!r}")
            dict_lines.append(f'            "{f.name}": int(self.{f.name}),')
        elif isinstance(f.default, float):
            lines.append(f"    {f.name}: float = {f.default!r}")
            dict_lines.append(f'            "{f.name}": float(self.{f.name}),')
        else:
            lines.append(f"    {f.name}: str = {f.default!r}")
            dict_lines.append(f'            "{f.name}": str(self.{f.name}),')
    dict_lines.append("        }")
    return "\n".join(lines + [""] + dict_lines)


def _clean(obj: object) -> dict[str, Any]:
    d = dataclasses.asdict(obj)
    for k, v in list(d.items()):
        if hasattr(v, "value"):
            d[k] = v.value
    return d


def _enum_class_code(cls_name: str, enum_cls: type[Any], aliases: dict[str, str] | None = None) -> str:
    lines = [f"class {cls_name}:"]
    for m in enum_cls:
        val = m.value
        if isinstance(val, str):
            lines.append(f'    {m.name} = "{val}"')
        else:
            lines.append(f"    {m.name} = {val!r}")
    if aliases:
        for alias_name, target_name in aliases.items():
            lines.append(f"    {alias_name} = {target_name}")
    return "\n".join(lines)


def build_protocol_spec() -> dict[str, Any]:
    """產生結構化、可機器讀取的完整 API 協議字典。"""
    p_data = {k: _clean(v) for k, v in POWER_POOL.items()}
    a_data = {k: _clean(v) for k, v in ARMOR_POOL.items()}
    f_data = {k: _clean(v) for k, v in FINISHER_POOL.items()}
    obs_schema = build_obs_schema()
    elem_loot = get_elemental_loot_json_map()
    world_objects = export_world_schema()
    enums = {
        "ActionType": {m.name: m.value for m in ActionType},
        "Element": {m.name: m.value for m in Element},
        "StatusType": {m.name: m.value for m in StatusType},
        "AttackMode": {m.name: m.value for m in AttackMode},
        "FormState": {m.name: m.value for m in FormState},
        "ZLayer": {m.name: m.value for m in ZLayer},
    }
    digest_src = json.dumps(
        {
            "version": PROTOCOL_VERSION,
            "enums": enums,
            "obs_schema": obs_schema,
            "powers": p_data,
            "armors": a_data,
            "finishers": f_data,
            "loot": elem_loot,
            "world_objects": world_objects,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    protocol_hash = hashlib.sha256(digest_src.encode("utf-8")).hexdigest()[:12]
    return {
        "protocol_version": PROTOCOL_VERSION,
        "protocol_hash": protocol_hash,
        "enums": enums,
        "obs_schema": obs_schema,
        "elemental_loot_map": elem_loot,
        "world_objects": world_objects,
        "counts": {
            "powers": len(p_data),
            "armors": len(a_data),
            "finishers": len(f_data),
        },
        "pools": {
            "powers": p_data,
            "armors": a_data,
            "finishers": f_data,
        },
        "jsonl_messages": {
            "init": {"in": {"type": "init", "fighter_id": "str", "static_map": "dict"}, "out": {"type": "ready", "name": "str"}},
            "draft": {"in": {"type": "draft", "state": "dict"}, "out": {"decision": "SELECT | REROLL", "power_id": "str"}},
            "tick": {"in": {"type": "tick", "obs": "dict"}, "out": "BotAction.to_dict()"},
            "shutdown": {"in": {"type": "shutdown"}, "out": "exit(0)"},
        },
        "server_endpoints": {
            "GET /api/protocol": "取得最新自動產生的 API 協議規格",
            "POST /api/protocol/regenerate": "重新掃描引擎定義並產生新版 SDK 與協議檔",
            "GET /api/bots": "取得可用機器人清單、背景掃描狀態與開局抽籤設定",
            "POST /api/bots/config": "設定開局前機器人抽取模式（RANDOM/PRESET/CUSTOM）與席位",
            "POST /api/bots/reroll": "立即隨機重抽一組機器人對戰陣容",
            "POST /api/bots/upload": "上傳自訂 Bot (.py)，自動進行 AST 安全稽核並收錄",
            "POST /api/bots/fetch": "從 URL 或本機路徑抓取 Bot (.py)，支援背景自動同步",
            "POST /api/bots/rescan": "手動觸發背景機器人掃描與遠端同步",
            "POST /api/bots/delete": "刪除已上傳的 Bot",
        },
    }


def _render_protocol_markdown(spec: dict[str, Any]) -> str:
    actions = ", ".join(f"`{k}`" for k in spec["enums"]["ActionType"].keys())
    elements = ", ".join(f"`{k}`" for k in spec["enums"]["Element"].keys())
    statuses = ", ".join(f"`{k}`" for k in spec["enums"]["StatusType"].keys())
    c = spec["obs_schema"]["constraints"]
    counts = spec["counts"]
    lines = [
        f"# 《變身大亂鬥》自動產生 API 協議（v{spec['protocol_version']} / `{spec['protocol_hash']}`）",
        "",
        "> 本文件由 `python arena/build_sdk.py` 依 `engine/models.py` 與 `engine/pools.py` 自動產生，切勿手動編輯。",
        "",
        "## 1. 協議版本與資源池統計",
        f"- **Protocol Version**: `{spec['protocol_version']}` (`hash: {spec['protocol_hash']}`)",
        f"- **Pools**: `{counts['powers']}` Powers / `{counts['armors']}` Armors / `{counts['finishers']}` Finishers",
        f"- **模擬規格**: `{c['tick_rate']} Tick/s`、觀測延遲 `{c['obs_delay_ticks']} Tick`、APM 上限 `{c['apm_limit_per_20_ticks']} / 20 Tick`",
        f"- **沙盒超時**: `init <= {c['init_timeout_ms']}ms`、`draft <= {c['draft_timeout_ms']}ms`、`tick <= {c['tick_timeout_ms']}ms`（累計 `{c['max_timeouts_before_dq']}` 次失格）",
        "",
        "## 2. 列舉型別（與 `engine/models.py` 同步）",
        f"- **ActionType**: {actions}",
        f"- **Element**: {elements}",
        f"- **StatusType**: {statuses}",
        "",
        "## 3. JSONL 子進程通訊協議",
        "1. `init`: `{\"type\": \"init\", \"fighter_id\": str, \"static_map\": dict}` → 回傳 `{\"type\": \"ready\", \"name\": str}`",
        "2. `draft`: `{\"type\": \"draft\", \"state\": dict}` → 回傳 `{\"decision\": \"SELECT\" | \"REROLL\", \"power_id\": str}`",
        "3. `tick`: `{\"type\": \"tick\", \"obs\": dict}` → 回傳 `BotAction.to_dict()`",
        "4. `shutdown`: `{\"type\": \"shutdown\"}` → 安全結束行程",
        "",
        "## 4. `obs` 觀測結構",
        f"- **Top-level**: {', '.join(f'`{k}`' for k in spec['obs_schema']['top_level'])}",
        f"- **obs[\"self\"]**: {', '.join(f'`{k}`' for k in spec['obs_schema']['self_fields'])}",
        f"- **cooldowns**: {', '.join(f'`{k}`' for k in spec['obs_schema']['cooldown_fields'])}",
        "",
        "## 5. `BotAction` 欄位",
    ]
    for k, desc in spec["obs_schema"]["bot_action_fields"].items():
        lines.append(f"- `{k}`: `{desc}`")
    lines.extend([
        "",
        "## 6. 伺服器背景與開局前 API 端點",
    ])
    for ep, desc in spec["server_endpoints"].items():
        lines.append(f"- `{ep}`: {desc}")
    lines.append("")
    return "\n".join(lines)


def build_arena_sdk(output_path: Path | None = None, sync_competitors: bool = False) -> Path:
    out = output_path or (ROOT / "workspace" / "arena_sdk.py")
    spec = build_protocol_spec()
    p_data = spec["pools"]["powers"]
    a_data = spec["pools"]["armors"]
    f_data = spec["pools"]["finishers"]

    action_cls = _enum_class_code("ActionType", ActionType, aliases={"SPECIAL_FORM": "ACTIVATE_SPECIAL_FORM"})
    element_cls = _enum_class_code("Element", Element)
    status_cls = _enum_class_code("StatusType", StatusType)
    attack_mode_cls = _enum_class_code("AttackMode", AttackMode)
    form_state_cls = _enum_class_code("FormState", FormState)
    z_layer_cls = _enum_class_code("ZLayer", ZLayer)
    bot_action_cls = _bot_action_class_code()
    obs_schema = spec["obs_schema"]
    elem_loot = spec["elemental_loot_map"]

    content = f'''"""《變身大亂鬥》官方唯讀選手 SDK (arena_sdk.py)
嚴禁修改此檔案！正式評測時裁判端會強制使用官方原版覆蓋。
僅使用 Python 標準函式庫，與引擎完全解耦。
Auto-generated by arena/build_sdk.py | Protocol v{spec["protocol_version"]} ({spec["protocol_hash"]})
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from typing import Any

PROTOCOL_VERSION = "{spec["protocol_version"]}"
PROTOCOL_HASH = "{spec["protocol_hash"]}"


{action_cls}


{element_cls}


{status_cls}


{attack_mode_cls}


{form_state_cls}


{z_layer_cls}


{bot_action_cls}


OBS_SCHEMA: dict[str, Any] = json.loads(r"""{json.dumps(obs_schema, ensure_ascii=False, indent=2)}""")

POWER_DATA: dict[str, dict[str, Any]] = json.loads(r"""{json.dumps(p_data, ensure_ascii=False, indent=2)}""")

ARMOR_DATA: dict[str, dict[str, Any]] = json.loads(r"""{json.dumps(a_data, ensure_ascii=False, indent=2)}""")

FINISHER_DATA: dict[str, dict[str, Any]] = json.loads(r"""{json.dumps(f_data, ensure_ascii=False, indent=2)}""")

ELEMENTAL_LOOT_MAP: dict[str, list[tuple[str, str]]] = json.loads(r"""{json.dumps(elem_loot, ensure_ascii=False, indent=2)}""")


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
            out.write(json.dumps({{"type": "ready", "name": getattr(bot, "name", bot_cls.__name__), "protocol_version": PROTOCOL_VERSION}}, ensure_ascii=False) + "\\n")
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

    # 同步產生 PROTOCOL.json 與 docs/api-protocol.md
    if output_path is None:
        proto_json_path = ROOT / "workspace" / "PROTOCOL.json"
        proto_json_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
        docs_proto_path = ROOT / "docs" / "api-protocol.md"
        docs_proto_path.parent.mkdir(parents=True, exist_ok=True)
        docs_proto_path.write_text(_render_protocol_markdown(spec), encoding="utf-8")

        if sync_competitors:
            comp_root = ROOT / "competitors"
            if comp_root.is_dir():
                for comp_dir in comp_root.iterdir():
                    if comp_dir.is_dir() and (comp_dir / "submission").is_dir():
                        shutil.copy2(out, comp_dir / "arena_sdk.py")
                        shutil.copy2(proto_json_path, comp_dir / "PROTOCOL.json")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="產生《變身大亂鬥》arena_sdk.py 與新版 API 協議")
    parser.add_argument("--sync-competitors", action="store_true", help="同步複製 SDK 與 PROTOCOL.json 至 competitors/*/")
    args = parser.parse_args()
    p = build_arena_sdk(sync_competitors=args.sync_competitors)
    print(f"Built {p} ({p.stat().st_size} bytes) | Protocol v{PROTOCOL_VERSION}")
