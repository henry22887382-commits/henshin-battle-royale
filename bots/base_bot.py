from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from engine.models import BotAction


class BaseBot(ABC):
    """所有參賽 AI Bot 必須繼承的標準介面。"""

    def __init__(self, name: str) -> None:
        self.name = name

    @abstractmethod
    def decide(self, obs: dict[str, Any]) -> BotAction:
        """依據受限視野觀測字典回傳當 Tick 的標準操作指令。"""
        raise NotImplementedError

    def draft_decide(self, draft_state: dict[str, Any]) -> tuple[str, str]:
        """開局海克斯 Power 抽卡決策（可選覆寫）。

        回傳 ("REROLL", "") 以花費 10 金幣重抽，或回傳 ("SELECT", power_id) 選定能力。
        """
        cards = draft_state.get("cards", [])
        if cards:
            return ("SELECT", cards[0]["id"])
        return ("SELECT", draft_state.get("equipped_power", ""))
