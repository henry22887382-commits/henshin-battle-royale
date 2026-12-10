from __future__ import annotations

import math
from typing import Any

from bots.base_bot import BaseBot
from engine.models import ActionType, BotAction, FormState


class MyCustomBot(BaseBot):
    """外部 AI 參賽範本 Bot。

    使用方式：
    1. 閱讀 docs/ai-bot-guide.md 了解完整規則、觀測格式 (obs) 與指令集 (BotAction)。
    2. 複製本檔案並實作 decide(self, obs) -> BotAction。
    3. 透過 `python runner.py --matches 10 --telemetry` 驗證勝率與動作統計。
    """

    def __init__(self, name: str = "MyCustomBot") -> None:
        super().__init__(name)
        self.last_transform_tick = -100

    def _safe_target(self, obs: dict[str, Any]) -> tuple[float, float] | None:
        me = obs["self"]
        cell = obs["cell_size"]
        r = max(0, min(4, int(me["y"] // cell)))
        c = max(0, min(4, int(me["x"] // cell)))
        if obs["grid_status"][r][c] == "SAFE":
            return None
        best = None
        best_d = 1e9
        for rr in range(5):
            for cc in range(5):
                if obs["grid_status"][rr][cc] == "SAFE":
                    cx, cy = (cc + 0.5) * cell, (rr + 0.5) * cell
                    d = math.hypot(cx - me["x"], cy - me["y"])
                    if d < best_d:
                        best_d = d
                        best = (cx, cy)
        return best or (obs["map_size"] * 0.5, obs["map_size"] * 0.5)

    def decide(self, obs: dict[str, Any]) -> BotAction:
        me = obs["self"]
        escape = self._safe_target(obs)

        # 1. 肉身狀態：遠離所有敵人與怪物，同時避開崩落格；回能達 60% 立刻變身
        if me["form"] == FormState.HUMAN.value:
            mx, my = 0.0, 0.0
            if escape:
                mx, my = escape[0] - me["x"], escape[1] - me["y"]
            elif obs["visible_fighters"]:
                e = obs["visible_fighters"][0]
                mx, my = me["x"] - e["x"], me["y"] - e["y"]
            elif obs["visible_monsters"]:
                m = obs["visible_monsters"][0]
                mx, my = me["x"] - m["x"], me["y"] - m["y"]
            if me["energy"] >= 60.0 and (obs["tick"] - self.last_transform_tick) > 6:
                self.last_transform_tick = obs["tick"]
                return BotAction(move_x=mx, move_y=my, action=ActionType.TRANSFORM)
            return BotAction(move_x=mx, move_y=my)

        # 2. 逃離 WARNING / DROPPED 宮格
        if escape:
            return BotAction(move_x=escape[0] - me["x"], move_y=escape[1] - me["y"])

        # 3. 發現敵人：主動施放必殺、技能與普攻
        if obs["visible_fighters"]:
            t = obs["visible_fighters"][0]
            dx, dy = t["x"] - me["x"], t["y"] - me["y"]
            dist = math.hypot(dx, dy)
            if dist <= 5.0 and me["finisher_slots_energy"] >= 1.0 and me["cooldowns"]["finisher"] == 0:
                return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, action=ActionType.FINISHER)
            if dist <= 9.0 and me["cooldowns"]["power_active"] == 0:
                return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, action=ActionType.POWER_ACTIVE)
            if dist <= 3.0 and me["cooldowns"]["attack"] == 0:
                return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, action=ActionType.ATTACK)
            return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy)

        # 4. 能量充裕時打附近小怪賺金幣
        if obs["visible_monsters"] and me["energy"] > 35.0:
            m = min(obs["visible_monsters"], key=lambda x: math.hypot(x["x"] - me["x"], x["y"] - me["y"]))
            dx, dy = m["x"] - me["x"], m["y"] - me["y"]
            dist = math.hypot(dx, dy)
            if dist <= 2.8 and me["cooldowns"]["attack"] == 0:
                return BotAction(move_x=-dy, move_y=dx, aim_x=dx, aim_y=dy, action=ActionType.ATTACK)
            return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy)

        # 5. 預設往地圖中央推進
        half = obs["map_size"] * 0.5
        return BotAction(move_x=half - me["x"], move_y=half - me["y"])
