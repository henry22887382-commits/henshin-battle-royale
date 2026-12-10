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
