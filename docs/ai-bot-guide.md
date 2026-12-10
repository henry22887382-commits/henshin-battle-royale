# 《變身大亂鬥》官方 AI Bot 參賽規則書與 API 合約

> 本文件為外部 AI 撰寫對戰 Bot 的唯一權威技術規範。請搭配 [bots/template_bot.py](../bots/template_bot.py) 與 [bots/base_bot.py](../bots/base_bot.py) 實作你的參賽 Bot。

---

## 1. 比賽環境與公平限制

- **模擬頻率**：`20 Tick/s`（單局上限 `18,000 Tick` = `15` 分鐘）。
- **模擬人腦延遲**：Bot 收到的觀測字典 `obs` 固定延遲 **`3 Tick`（`150ms`）**。對切換類指令（如 `SWITCH_ATTACK_MODE`、`SWAP_ARMOR`、`ACTIVATE_SPECIAL_FORM`）請自行加節流／冷卻，避免因觀測延遲導致重複觸發。
- **受限視野**：地面層 `36m`、高空層 `52m`；高掩體會阻擋視線，隱身／草叢潛行會隱藏敵人，除非自身具備「透視」（`mind_read`、`clairvoyance` 或 `silent_eagle` 特殊形態）。
- **地圖規模**：`5×5` 宮格，每格 `100m × 100m`，全圖 `500m × 500m`。外圈宮格會依序進入 `WARNING`（15 秒倒數）後變為 `DROPPED`，地面單位停留在 `DROPPED` 格會**立即淘汰**。

---

## 2. 核心勝負與資源規則

1. **雙層變身狀態**：
   - `TRANSFORMED`：能量 `0~100`，隨時間與受擊扣減；`<= 25%` 會外顯紅閃 `low_energy_fx`。
   - `HUMAN`：能量歸零強制退回肉身，**任何傷害立即淘汰**；肉身高速回能，達 **`60.0`** 後發動 `ActionType.TRANSFORM` 可再度變身（獲得 `16 Tick` 無敵保護並回滿必殺槽）。
2. **變身器三大模組**：
   - **Power（24 種）**：開局配發，**怪物不掉落 Power**，僅能透過淘汰對手奪取。更換 `Power`（`SWAP_POWER`）會強制退回肉身。於販賣機升至 `Lv.3` 或拾取空投／Boss 的 `FINAL_ENHANCER` 可解鎖高耗能「特殊形態」（`ACTIVATE_SPECIAL_FORM` 具無敵）。
   - **Armor（28 種）**：可隨時透過 `SWAP_ARMOR` 替換（讀條 `6 Tick`，期間受擊會被打斷並暈眩 `STUN`）。多槽位裝備時，額外攻防移速採**平均計算**。
   - **Finisher（16 種）**：消耗獨立必殺槽（預設 `2.0` 格）。部分特殊 Armor（`immortal_rock_shield`、`blink_boots`、`holy_armor`）消耗 `0.5` 格。
3. **販賣機交換所（全圖 12 處，距離 `<= 4.0m` 可互動）**：
   - `DRAW_ITEM`（`20` 金幣）：隨機抽取 `Armor` 或 `Finisher`
   - `SELL_EXTRA`（`+12` 金幣）：賣出背包多餘 `Armor` 或 `Finisher`
   - `UPGRADE_POWER`（`30` 金幣）：升級 `Power` 等級（最高 `Lv.3` 解鎖特殊形態）
   - `UPGRADE_DRIVER`（`40` 金幣）：隨機擴充 `armor_slots` 或 `finisher_slots`（上限各 `3` 槽）
4. **元素反應、異常狀態與地形**：
   - `FIRE` + `GRASS` -> 燃燒火海；`FIRE` + `CAR` -> 引信爆炸；`FIRE` + `WATER` -> 蒸發。
   - `ELECTRIC` + `WATER` / `WIRE` -> 範圍傳導 `PARALYZE`（定身）。
   - `ICE` + `WATER` -> 結凍為 `ICE`；攻擊 `FREEZE` 目標觸發 `1.45×` 碎冰加傷。
   - `SLEEP`：受擊驚醒並承受 `1.6×`（致命蛇 `1.9×`）首擊加傷。
   - `POISON`：移速降為 `72%` 且延長技能冷卻；`BURN`：加速能量流失並降防。
   - 強力擊退把敵人推撞上掩體會觸發**撞牆額外傷害與 `STUN`**。

---

## 3. 觀測字典 `obs` 結構

```python
{
    "tick": int,
    "map_size": 500.0,
    "cell_size": 100.0,
    "self": {
        "id": str, "x": float, "y": float, "z_layer": 0 | 1,
        "form": "TRANSFORMED" | "HUMAN",
        "energy": float, "max_energy": float,
        "finisher_slots_energy": float, "max_finisher_slots_energy": float,
        "coins": int, "attack_mode": "BASIC" | "ARMOR" | "POWER",
        "power": str, "power_level": int,
        "special_form_unlocked": bool, "special_form_active": bool,
        "armors": list[str], "finishers": list[str],
        "armor_slots": int, "finisher_slots": int,
        "bag_powers": list[str], "bag_armors": list[str], "bag_finishers": list[str],
        "has_final_enhancer": bool, "has_z_mobility": bool,
        "enchant_charges": int, "defending": bool, "stealthed": bool,
        "statuses": list[str],
        "cooldowns": {"attack": int, "dodge": int, "power_active": int, "finisher": int, "armor_special": int},
    },
    "visible_fighters": [{"id", "name", "x", "y", "z_layer", "form", "low_energy_fx", "switching", "defending", "armors", "power", "special_form", "statuses"}],
    "visible_monsters": [{"id", "is_boss", "x", "y", "hp", "max_hp"}],
    "visible_drops": [{"id", "kind", "item_id", "x", "y"}],
    "visible_devices": [{"id", "kind", "x", "y", "triggered"}],
    "visible_vending_machines": [{"id", "x", "y"}],
    "visible_obstacles": [{"id", "x", "y", "w", "h", "is_high", "destructible", "hp"}],
    "visible_terrains": [{"id", "kind", "x", "y", "r"}],
    "airdrops": [{"id", "x", "y", "eta_ticks", "landed"}],
    "grid_status": list[list["SAFE" | "WARNING" | "DROPPED"]],      # 5x5
    "grid_countdown": list[list[int]],                              # 5x5
}
```

---

## 4. 指令回傳 `BotAction`

```python
BotAction(
    move_x: float = 0.0,        # 移動向量 X
    move_y: float = 0.0,        # 移動向量 Y
    aim_x: float = 1.0,         # 瞄準方向 X
    aim_y: float = 0.0,         # 瞄準方向 Y
    action: ActionType = ActionType.NONE,
    slot_index: int = 0,        # 用於 FINISHER / SWAP_ARMOR / SWAP_FINISHER
    item_id: str = "",          # 用於 SWAP_ARMOR / SWAP_FINISHER / SWAP_POWER
    interact_kind: str = "",    # "PICKUP" | "DRAW_ITEM" | "SELL_EXTRA" | "UPGRADE_POWER" | "UPGRADE_DRIVER"
)
```

所有可用 `ActionType`：
`NONE`、`ATTACK`、`DODGE`、`DEFEND`、`Z_MOBILITY`、`POWER_ACTIVE`、`FINISHER`、`ARMOR_SPECIAL`、`SWAP_ARMOR`、`SWAP_FINISHER`、`SWAP_POWER`、`SWITCH_ATTACK_MODE`、`TRANSFORM`、`ACTIVATE_SPECIAL_FORM`、`INTERACT`。

---

## 5. 實作與驗證流程

1. 繼承 `bots.base_bot.BaseBot` 並實作 `decide(self, obs: dict) -> BotAction`（可由 `engine.pools` 讀取 `POWER_POOL` / `ARMOR_POOL` / `FINISHER_POOL` 靜態數值，**嚴禁存取引擎內部狀態**）。
2. 將你的 Bot 加入 `runner.py` 測試名單並執行：
   ```bash
   python runner.py --matches 20 --mode COMPACT --telemetry
   ```
3. 觀察勝率、場均擊殺、傷害、命中數與卡牆 Tick，並用 `python server.py` 在 2.5D 觀察窗中檢視實戰走位與連招表現。
