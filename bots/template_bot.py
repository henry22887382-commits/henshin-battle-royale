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

    def decide(self, obs: dict[str, Any]) -> BotAction:
        me = obs["self"]

        # 1. 肉身狀態：優先逃跑，回能達 60% 立刻變身（具無敵保護）
        if me["form"] == FormState.HUMAN.value:
            if me["energy"] >= 60.0:
                return BotAction(action=ActionType.TRANSFORM)
            if obs["visible_fighters"]:
                e = obs["visible_fighters"][0]
                dx, dy = me["x"] - e["x"], me["y"] - e["y"]
                return BotAction(move_x=dx, move_y=dy)
            return BotAction()

        # 2. 逃離 WARNING / DROPPED 宮格，往中心 SAFE 格移動
        cell = obs["cell_size"]
        r = max(0, min(4, int(me["y"] // cell)))
        c = max(0, min(4, int(me["x"] // cell)))
        if obs["grid_status"][r][c] != "SAFE":
            center = obs["map_size"] * 0.5
            return BotAction(move_x=center - me["x"], move_y=center - me["y"])

        # 3. 發現敵人：貼近並攻擊 / 施放必殺
        if obs["visible_fighters"]:
            t = obs["visible_fighters"][0]
            dx, dy = t["x"] - me["x"], t["y"] - me["y"]
            dist = math.hypot(dx, dy)
            if dist <= 4.8 and me["finisher_slots_energy"] >= 1.0 and me["cooldowns"]["finisher"] == 0:
                return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, action=ActionType.FINISHER)
            if dist <= 3.0 and me["cooldowns"]["attack"] == 0:
                return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy, action=ActionType.ATTACK)
            return BotAction(move_x=dx, move_y=dy, aim_x=dx, aim_y=dy)

        # 4. 預設往地圖中央推進
        half = obs["map_size"] * 0.5
        return BotAction(move_x=half - me["x"], move_y=half - me["y"])
