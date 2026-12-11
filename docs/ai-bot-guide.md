# 《變身大亂鬥》官方 AI Bot 參賽規則書與 API 合約

> 本文件為外部 AI 撰寫對戰 Bot 的唯一權威技術規範。請搭配 [bots/template_bot.py](../bots/template_bot.py) 與 [bots/base_bot.py](../bots/base_bot.py) 實作你的參賽 Bot。

---

## 1. 比賽環境與公平限制

- **模擬頻率**：`20 Tick/s`（單局上限 `18,000 Tick` = `15` 分鐘）。
- **模擬人腦延遲與 APM 上限**：Bot 收到的觀測字典 `obs` 固定延遲 **`3 Tick`（`150ms`）**，且滑動 1 秒（`20 Tick`）視窗內最多執行 **`6` 次**非 `NONE` 主動指令（超過將被節流）。對切換類指令（如 `SWITCH_ATTACK_MODE`、`SWAP_ARMOR`、`SWAP_FINISHER`、`ACTIVATE_SPECIAL_FORM`）請自行加節流／冷卻，避免浪費 APM 額度或因延遲重複觸發。
- **受限視野與煙霧遮蔽**：地面層 `36m`、高空層 `52m`；高掩體與水火蒸發產生的 **`STEAM` 煙霧雲**均會阻擋視線，隱身／草叢潛行會隱藏敵人，除非自身具備「透視」（`mind_read`、`clairvoyance`、`silent_eagle` 特殊形態，或施放 `divine_judgment` 後 3 秒 5× 透視）。
- **地圖規模**：`5×5` 宮格，每格 `100m × 100m`，全圖 `500m × 500m`。外圈宮格會依序進入 `WARNING`（15 秒倒數）後變為 `DROPPED`，地面單位停留在 `DROPPED` 格會**立即淘汰**。

---

## 2. 核心勝負與資源規則

1. **雙層變身狀態與移速差**：
   - `TRANSFORMED`：能量 `0~100`，基礎移速 `12.2 m/s`（套用 Power/Armor 加成）；隨時間與受擊扣減；`<= 25%` 外顯紅閃 `low_energy_fx`。可主動執行 `ActionType.DETRANSFORM` 退回肉身加速回能。
   - `HUMAN`：基礎移速降至 **`8.4 m/s`**（無 Power/Armor 移速加成），**任何傷害立即淘汰**；肉身高速回能（`+20/s`），達 **`60.0`** 後發動 `ActionType.TRANSFORM` 可再度變身（獲得 `16 Tick` 無敵保護並回滿必殺槽）。
2. **變身器三大模組**：
   - **Power（24 種）**：開局經 3 選 1 海克斯抽卡（可實作 `draft_decide(draft_state)` 參與選卡與重抽）；**怪物不掉落 Power**，僅能透過淘汰對手奪取。更換 `Power`（`SWAP_POWER`）會強制退回肉身。於販賣機升至 `Lv.3` 或拾取空投／Boss 的 `FINAL_ENHANCER` 可解鎖高耗能「特殊形態」（`ACTIVATE_SPECIAL_FORM` 具無敵）。
   - **Armor（28 種）**：拾取或抽得後皆先進入背包，須透過 `SWAP_ARMOR` 顯式裝備（讀條 `6 Tick`，期間受擊會被打斷並暈眩 `STUN`）。多槽位裝備時，額外攻防移速採**平均計算**，並自動觸發組合協同（`攻守一體` / `空戰突襲` / `雙武共鳴` / `元素共鳴`）。
   - **Finisher（16 種）**：拾取或抽得後皆先進入背包，**必須透過 `SWAP_FINISHER` 顯式裝備至槽位（`6 Tick` 讀條）方可施放**；擴充多槽（`finisher_slots = 2..3`）後可透過 `slot_index` 施放不同槽位必殺。消耗獨立必殺槽（預設 `2.0` 格；部分特殊 Armor 消耗 `0.5` 格）。特定必殺具規則條件：`assassin_art` 需位於目標視線外才觸發瞬移背刺；`divine_judgment` 具延遲落雷光柱預警與 5× 透視擴張；`sacred_dance` 為近身四連突進亂舞斬擊。
3. **販賣機交換所（全圖 12 處，距離 `<= 4.0m` 可互動，`18 Tick` 原地讀條風險）**：
   - 操作販賣機需原地讀條 **`0.9 秒（18 Tick）`**，期間無法移動且於 `visible_fighters[].casting` 外顯，受擊將立即打斷並暈眩 `24 Tick`（無卡幣懲罰，抽獎必得道具：`55%` T1 / `33%` T2 / `12%` T3）。
   - `DRAW_ITEM`（`20` 金幣）：隨機抽取 `Armor` 或 `Finisher` 進入背包
   - `SELL_EXTRA`（`+12` 金幣）：賣出背包多餘 `Armor` 或 `Finisher`
   - `UPGRADE_POWER`（`30` 金幣）：升級 `Power` 等級（最高 `Lv.3` 解鎖特殊形態）
   - `UPGRADE_DRIVER`（`40` 金幣）：隨機擴充 `armor_slots` 或 `finisher_slots`（上限各 `3` 槽）
4. **元素反應、異常狀態與地形**：
   - `FIRE` + `GRASS` -> 燃燒火海；`WIND` + `FIRE` -> 擴大火勢並向周邊 `14m` 草地蔓延；`FIRE` + `CAR` -> 引信爆炸；`FIRE` + `WATER` -> 蒸發爆發傷害並生成遮蔽視線的 `STEAM` 煙霧雲。
   - `ELECTRIC` + `WATER` / `WIRE` -> 範圍傳導 `PARALYZE`（定身）。
   - `ICE` + `WATER` -> 結凍為 `ICE`（地面低摩擦滑行慣性）；攻擊 `FREEZE` 目標觸發 `1.45×` 碎冰加傷。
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
        "armors": list[str], "armor_combos": list[str], "finishers": list[str],
        "armor_slots": int, "finisher_slots": int,
        "bag_powers": list[str], "bag_armors": list[str], "bag_finishers": list[str],
        "has_final_enhancer": bool, "has_z_mobility": bool,
        "enchant_charges": int, "defending": bool, "stealthed": bool,
        "casting": bool, "switching": bool,
        "statuses": list[str],
        "cooldowns": {"attack": int, "dodge": int, "power_active": int, "finisher": int, "armor_special": int},
    },
    "visible_fighters": [{"id", "name", "x", "y", "z_layer", "form", "low_energy_fx", "switching", "casting", "defending", "armors", "power", "special_form", "statuses"}],
    "visible_monsters": [{"id", "is_boss", "is_elite", "x", "y", "hp", "max_hp"}],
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
    reason: str = "",           # 選填：僅於賽後重播（Replay）模式顯示的決策簡述
)
```

所有可用 `ActionType`：
`NONE`、`ATTACK`、`DODGE`、`DEFEND`、`Z_MOBILITY`、`POWER_ACTIVE`、`FINISHER`、`ARMOR_SPECIAL`、`SWAP_ARMOR`、`SWAP_FINISHER`、`SWAP_POWER`、`SWITCH_ATTACK_MODE`、`TRANSFORM`、`DETRANSFORM`、`ACTIVATE_SPECIAL_FORM`、`INTERACT`。

---

## 5. 實作與驗證流程

1. 繼承 `bots.base_bot.BaseBot`，實作 `decide(self, obs: dict) -> BotAction`，並可選擇性覆寫 `draft_decide(self, draft_state: dict) -> tuple[str, str]` 參與開局海克斯選卡（可由 `engine.pools` 讀取 `POWER_POOL` / `ARMOR_POOL` / `FINISHER_POOL` 靜態數值，**嚴禁存取引擎內部狀態**）。
2. 將你的 Bot 加入 `runner.py` 測試名單並執行：
   ```bash
   python runner.py --matches 20 --mode COMPACT --telemetry
   ```
3. 觀察勝率、場均擊殺、傷害、命中數與卡牆 Tick，並用 `python server.py` 在 2.5D 觀察窗中檢視實戰走位與連招表現。
