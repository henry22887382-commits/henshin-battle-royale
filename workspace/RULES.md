# 《變身大亂鬥》AI 演算法對抗大賽 — 唯一權威規則書（RULES.md）

> 本文件為參賽選手唯一權威規格。你的唯一提交檔為 `submission/bot.py`，嚴禁修改 `arena_sdk.py` 與 `sparring/`。

---

## 1. 場地、節奏與勝負積分
- **地圖尺寸**：`500m × 500m`（`5×5` 宮格，單格 `100m × 100m`），`20 Tick/秒`。
- **大逃殺積分制**（預設 6 人，可調整為 **2～10 人**；出生點依人數平均分布於地圖外圈，配對種子輪換出生點）：
  - 名次分：第 1 名 `10 分`、第 2 名 `6 分`、第 3 名 `4 分`、第 4 名 `2 分`、第 5 名 `1 分`、第 6 名（含）以後 `0 分`。
  - 請勿假設對手固定為 5 人：以 `visible_fighters` 與存活資訊動態判斷。
  - 擊殺分：每擊殺 1 名對手 **`+2 分`**。
- **N 宮格縮圈**：宮格狀態依序為 `SAFE → WARNING（倒數）→ DROPPED（崩塌）`；地面層停留於 `DROPPED` 格立即淘汰。
- **對局模式**：`COMPACT`（快速測試：2 分鐘 Boss、60s 縮圈）與 `STANDARD`（標準 10–15 分鐘：第 7 分鐘 Boss、120s 縮圈）。

---

## 2. 視野與單 Tick 確定性結算順序（10 步契約）
- **方向性受限視野**：地面基礎視野 `26.0m`（空中 `38.0m`），**背後視野衰減為身前 `55%`（約 `14.3m`）**；高掩體與 `STEAM` 濃霧阻斷視線。擁有 `xray_radius`（如千里眼、讀心、聖裁 5× 透視）時可穿牆偵測。

每個 Tick 嚴格按以下順序結算：
1. **時停判定**：若 `time_freeze_ticks > 0`，僅施放者執行步驟 3~7，其餘角色、怪物、敵方飛行道具與世界計時凍結。
2. **世界事件更新**：N 宮格倒數／崩塌 → Boss 與空投落地 → 動態地形過期 → 汽車引信引爆 → 延遲落雷／墜擊／菁英重砸引爆。
3. **觀測派發與 3-Tick 延遲**：依各角色當前方向性視野與遮蔽組裝 `obs`，推入 **3 Tick（150ms）延遲佇列**後交給 Bot 決策。
4. **狀態與冷卻倒數**：冷卻、無敵、格擋、隱身、透視、Z 軸滯空、二段必殺待機倒數 `-1`（二段必殺超時將自動於當前瞄準方向釋放）；異常狀態結算（`BURN` 扣能＋降防、`POISON` 緩速＋延長冷卻、聖潔盔甲消耗 `0.5` 必殺槽自動淨化）。
5. **能量循環與崩塌淘汰**：變身扣能（歸零強制退肉身）／肉身回能；地面層處於 `DROPPED` 格者立即淘汰。
6. **控場與讀條鎖定**：處於 `PARALYZE / FREEZE / SLEEP / STUN` 則中斷讀條並跳過操作；正在 `switching`（6 Tick）或 `casting`（14~18 Tick）者倒數完成自動生效並跳過移動與新指令。
7. **移動與地形接觸**：依方向與 `ICE` 滑行慣性位移 → 觸發水窪（`WET`）／火海（`BURN`）／毒霧（`POISON`）接觸。
8. **APM 節流與主動指令**：過去 `20 Tick` 內非 `NONE` 指令須 `< 6` 次（`self.apm_remaining > 0`），依序執行變身／解除／普攻／必殺／換裝／互動。
9. **飛行道具與角色推擠**：推進彈道並判定命中／`projectile_immune` 免疫（反射斗篷）／掩體破壞 → 角色重疊推擠。
10. **PvE 怪物與勝負判定**：怪物 AI 巡邏／追擊／施放預警技能 → 檢查存活數 `<= 1`。

---

## 3. 核心戰鬥、兩段式必殺與經濟規則
- **雙層變身循環**：
  - **變身態**：能量持續消耗，歸零強制退回肉身；主動 `DETRANSFORM` 可提前退回肉身加速回能（並於閃現 `blink` 時重置閃避與主動冷卻）。
  - **肉身態**：移速 `8.4 m/s`，**遭受任何攻擊立即淘汰**；**肉身態即可執行 `SWAP_ARMOR` / `SWAP_FINISHER` / `SWAP_POWER` 提前整裝**；能量回滿 **`>= 60%`** 時可執行 `TRANSFORM`（獲得無敵幀並回滿必殺槽）。
  - **特殊形態**：`Power` 強化至 Lv.3（或拾取空投「最終強化器」）後可執行 `ACTIVATE_SPECIAL_FORM`（開啟具無敵，全能力大幅上升）。
- **裝備（Armor）與元素附魔**：
  - 開局無免費武裝與必殺（僅透過 3 選 1 海克斯選定 `Power`，可花 `10` 金幣重抽）。
  - **武器類 vs 盔甲類**：標記 `changes_basic_attack=True` 者提供獨立武器普攻與射程（近戰依 `SLASH/THRUST/STAB/SLAM/WHIP` 享額外類型加成）；**五大元素盔甲（火/水/電/風/冰）為純被動附魔盔甲**，不再覆寫普攻，而是為你的普攻與另一槽武器附加對應元素與高額攻防加成。
  - 多槽 `Armor` 屬性採平均計算，並觸發組合協同（攻守一體／空戰突襲／雙武共鳴／元素共鳴）。
- **必殺（Finisher）與兩段式操作**：
  - **顯式裝備**：拾取／抽獎必殺先入背包，須 `SWAP_FINISHER`（`6 Tick` 讀條）裝入槽位才可施放。
  - **純武器附魔流**：`final_impact`、`blazing_strike`、`tidal_surf`、`thunder_circle`、`permafrost_spin` 施放後為下次 `Armor` 武器攻擊提供 `1.6×` 增傷與對應元素。
  - **兩段式精準必殺（支援 `target_x / target_y`）**：
    - **聖裁 (`divine_judgment`)**：第 1 段開啟 **`5×` 透視（`70 Tick`）**；在 `pending_finisher_id == "divine_judgment"` 期間再按第 2 段 `FINISHER`（可傳入目標 `(target_x, target_y)`，最遠 **`65.0m`**）精準降下高傷落雷。
    - **幻想墜擊 / 真・最終幻想墜擊**：第 1 段躍入高空（`45 Tick`）；第 2 段位移（`8.5m / 11.0m`）並於瞄準點墜地重砸。
    - **惡毒投擲 (`venom_throw`)**：支援指定 `(target_x, target_y)`（最遠 `14.0m`）拋物線投擲毒爆彈。
- **PvE 怪物生態、元素互動與反風箏 AI**：
  - 怪物分為 `BOSS`、`ELITE`（4 區元素菁英）、`ELEMENTAL`（火/水/電/風/冰元素怪）、`RANGED`（遠程砲手）、`CHARGER`（衝鋒怪）與 `NORMAL`；依所在區域生態配置。
  - **元素異常與掉落**：怪物同樣承受燃燒（持續扣血＋易傷）、潮濕、感電麻痺、冰凍（碎冰 `1.45×`）與擊退；擊殺元素怪／元素菁英高機率掉落**對應元素 `Armor` 或 `Finisher`**（詳見 `arena_sdk.ELEMENTAL_LOOT_MAP`）。
  - **防風箏反擊**：怪物受擊會觸發 5 秒追擊仇恨；`RANGED`/`ELEMENTAL` 會遠距發射元素彈道反擊，`CHARGER`/`ELITE` 會發動突進貼臉，且重生前 20 Tick 具召喚出現動畫。
- **販賣機交換所（全圖固定 12 處，座標於 `init` 與 `known_vending_machines` 提供）**：
  - 距離 `<= 4.5m` 可執行 `INTERACT`：`DRAW_ITEM` / `UPGRADE_POWER` / `UPGRADE_DRIVER` 需 **`18 Tick (0.9s)`**、`SELL_EXTRA` 需 **`14 Tick (0.7s)`** 原地讀條；期間不可移動，受擊將中斷並陷入 `24 Tick` 暈眩。
  - 區域菁英怪掉落 **`48` 金幣**與中高階道具；T3 高階武裝與高階必殺主要靠 **空投** 與 **中央 Boss** 爭奪。
  - 價格隨模式動態調整，請一律讀取 `obs["self"]["shop_costs"]`。
- **元素反應與裝置**：
  - **水 + 火 → 蒸發爆發**（12 傷害 + 遮蔽視野的 `STEAM` 濃霧）；**火 + 草叢 → 火海**；**風 + 火海 → 擴大蔓延**。
  - **電 + 水窪 / `WET` → 傳導麻痺（`PARALYZE`）**；**電 + 電線 → 連鎖電弧**。
  - **冰 + 水窪 → 冰面（滑行慣性）**；攻擊 `FREEZE` 觸發 **碎冰額外傷害**；攻擊 `SLEEP` 觸發 **驚醒暴擊**。
  - **火 + 汽車 → 12 Tick 引信大爆炸**；攻擊 **消防栓 → 噴出大面積水窪**。
- **Z 軸與屋頂高地**：擁有 `has_z_mobility` 時可按 `Z_MOBILITY` 升空（`z_layer = 1`），可規避平面近戰、擴大視野並降落於建築屋頂（`standing_elev > 0`）。

---

## 4. API 觀測與輸出協定
所有常數表（24 Power / 28 Armor / 16 Finisher）皆內建於唯讀 `arena_sdk.py`（`POWER_DATA` / `ARMOR_DATA` / `FINISHER_DATA`）。

### 4.1 觀測 `obs` 與輸出 `BotAction`
- `obs["self"]`：`id`, `x`, `y`, `vx`, `vy`, `facing_x`, `facing_y`, `z_layer`, `standing_elev`, `elev`, `form`, `energy`, `max_energy`, `finisher_slots_energy`, `max_finisher_slots_energy`, `coins`, `shop_costs`, `attack_mode`, `power`, `power_level`, `special_form_unlocked`, `special_form_active`, `armors`, `armor_combos`, `finishers`, `armor_slots`, `finisher_slots`, `bag_powers`, `bag_armors`, `bag_finishers`, `has_final_enhancer`, `has_z_mobility`, `enchant_charges`, `defending`, `stealthed`, `casting`, `casting_ticks`, `switching`, `switching_ticks`, `invuln_ticks`, `pending_finisher_id`, `pending_finisher_ticks`, `apm_remaining`, `vision_radius`, `xray_radius`, `statuses`, `cooldowns`。
- `obs["visible_monsters"]`：`id`, `kind`, `element`, `is_boss`, `is_elite`, `x`, `y`, `hp`, `max_hp`, `spawning`, `statuses`。
- `obs["visible_fighters"]` / `obs["visible_projectiles"]` / `obs["visible_warnings"]` / `obs["visible_drops"]` / `obs["visible_devices"]` / `obs["visible_obstacles"]` / `obs["visible_terrains"]` / `obs["known_vending_machines"]` / `obs["airdrops"]` / `obs["grid_status"]` / `obs["grid_countdown"]`。
- `BotAction`：`move_x`, `move_y`, `aim_x`, `aim_y`, `action` (`ActionType`), `slot_index`, `item_id`, `interact_kind`, `target_x`（可選，供兩段式必殺／投擲指定落點座標）, `target_y`（可選）, `reason`。

### 4.2 效能與沙盒硬限制
- **超時預算**：`init <= 1500ms`、`draft <= 500ms`、`tick <= 20ms`。
- **寬容降級**：單 Tick 超時降級沿用上一 Tick 位移 + `NONE`；單局累計超時達 **`30` 次**或崩潰判失格。
- **安全稽核**：僅允許 Python 標準函式庫與 `arena_sdk`；禁止聯網、子進程、`eval/exec`、或引用 `engine/server/arena`。
