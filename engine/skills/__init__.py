"""
engine/skills — 後端 Power / Armor / Finisher 統一技能註冊模組
新增角色能力、武裝特技或必殺技時，直接透過 @register_power / @register_armor / @register_finisher 單點註冊，
不需修改 engine/simulation.py 的核心分派流程。
"""
from __future__ import annotations

from typing import Any, Callable

PowerHandler = Callable[[Any, Any, Any, Any], None]
ArmorHandler = Callable[[Any, Any, Any, Any], None]
FinisherHandler = Callable[[Any, Any, Any, Any, float], bool]

POWER_HANDLERS: dict[str, PowerHandler] = {}
ARMOR_HANDLERS: dict[str, ArmorHandler] = {}
FINISHER_HANDLERS: dict[str, FinisherHandler] = {}


def register_power(power_id: str) -> Callable[[PowerHandler], PowerHandler]:
    def _wrap(fn: PowerHandler) -> PowerHandler:
        POWER_HANDLERS[power_id] = fn
        return fn
    return _wrap


def register_armor(armor_id: str) -> Callable[[ArmorHandler], ArmorHandler]:
    def _wrap(fn: ArmorHandler) -> ArmorHandler:
        ARMOR_HANDLERS[armor_id] = fn
        return fn
    return _wrap


def register_finisher(*finisher_ids: str) -> Callable[[FinisherHandler], FinisherHandler]:
    def _wrap(fn: FinisherHandler) -> FinisherHandler:
        for fid in finisher_ids:
            FINISHER_HANDLERS[fid] = fn
        return fn
    return _wrap


# 載入內建 Power / Armor / Finisher 註冊模組
from . import armors as _armors  # noqa: E402,F401
from . import finishers as _finishers  # noqa: E402,F401
from . import powers as _powers  # noqa: E402,F401
