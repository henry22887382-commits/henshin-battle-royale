# 《變身大亂鬥》自動產生 API 協議（v2.1.0 / `7e8594fda3e9`）

> 本文件由 `python arena/build_sdk.py` 依 `engine/models.py` 與 `engine/pools.py` 自動產生，切勿手動編輯。

## 1. 協議版本與資源池統計
- **Protocol Version**: `2.1.0` (`hash: 7e8594fda3e9`)
- **Pools**: `24` Powers / `28` Armors / `16` Finishers
- **模擬規格**: `20 Tick/s`、觀測延遲 `3 Tick`、APM 上限 `6 / 20 Tick`
- **沙盒超時**: `init <= 1500ms`、`draft <= 500ms`、`tick <= 20ms`（累計 `30` 次失格）

## 2. 列舉型別（與 `engine/models.py` 同步）
- **ActionType**: `NONE`, `ATTACK`, `DODGE`, `DEFEND`, `Z_MOBILITY`, `POWER_ACTIVE`, `FINISHER`, `ARMOR_SPECIAL`, `SWAP_ARMOR`, `SWAP_FINISHER`, `SWAP_POWER`, `SWITCH_ATTACK_MODE`, `TRANSFORM`, `DETRANSFORM`, `ACTIVATE_SPECIAL_FORM`, `INTERACT`
- **Element**: `NONE`, `FIRE`, `WATER`, `ELECTRIC`, `WIND`, `ICE`
- **StatusType**: `WET`, `BURN`, `PARALYZE`, `POISON`, `FREEZE`, `SLEEP`, `STUN`

## 3. JSONL 子進程通訊協議
1. `init`: `{"type": "init", "fighter_id": str, "static_map": dict}` → 回傳 `{"type": "ready", "name": str}`
2. `draft`: `{"type": "draft", "state": dict}` → 回傳 `{"decision": "SELECT" | "REROLL", "power_id": str}`
3. `tick`: `{"type": "tick", "obs": dict}` → 回傳 `BotAction.to_dict()`
4. `shutdown`: `{"type": "shutdown"}` → 安全結束行程

## 4. `obs` 觀測結構
- **Top-level**: `tick`, `map_size`, `cell_size`, `self`, `visible_fighters`, `visible_projectiles`, `visible_warnings`, `visible_monsters`, `visible_drops`, `visible_devices`, `visible_vending_machines`, `known_vending_machines`, `visible_obstacles`, `visible_terrains`, `airdrops`, `grid_status`, `grid_countdown`
- **obs["self"]**: `id`, `x`, `y`, `vx`, `vy`, `facing_x`, `facing_y`, `z_layer`, `standing_elev`, `elev`, `form`, `energy`, `max_energy`, `finisher_slots_energy`, `max_finisher_slots_energy`, `coins`, `shop_costs`, `attack_mode`, `power`, `power_level`, `special_form_unlocked`, `special_form_active`, `armors`, `armor_combos`, `finishers`, `armor_slots`, `finisher_slots`, `bag_powers`, `bag_armors`, `bag_finishers`, `has_final_enhancer`, `has_z_mobility`, `enchant_charges`, `enchant_element`, `enchant_source`, `defending`, `stealthed`, `stealth_ticks`, `casting`, `casting_ticks`, `switching`, `switching_ticks`, `invuln_ticks`, `untargetable_ticks`, `untargetable`, `pending_finisher_id`, `pending_finisher_pose`, `pending_aoe_radius`, `pending_self_centered`, `pending_finisher_ticks`, `apm_remaining`, `vision_radius`, `xray_radius`, `statuses`, `cooldowns`
- **cooldowns**: `attack`, `dodge`, `power_active`, `finisher`, `armor_special`, `detransform`, `z_mobility`

## 5. `BotAction` 欄位
- `move_x`: `float (-1.0..1.0)`
- `move_y`: `float (-1.0..1.0)`
- `aim_x`: `float`
- `aim_y`: `float`
- `action`: `ActionType`
- `slot_index`: `int`
- `item_id`: `str`
- `interact_kind`: `PICKUP | DRAW_ITEM | SELL_EXTRA | UPGRADE_POWER | UPGRADE_DRIVER`
- `target_x`: `float | None (兩段式必殺/投擲指定座標)`
- `target_y`: `float | None`
- `reason`: `str (<=40 chars, Replay 顯示)`

## 6. 伺服器背景與開局前 API 端點
- `GET /api/protocol`: 取得最新自動產生的 API 協議規格
- `POST /api/protocol/regenerate`: 重新掃描引擎定義並產生新版 SDK 與協議檔
- `GET /api/bots`: 取得可用機器人清單、背景掃描狀態與開局抽籤設定
- `POST /api/bots/config`: 設定開局前機器人抽取模式（RANDOM/PRESET/CUSTOM）與席位
- `POST /api/bots/reroll`: 立即隨機重抽一組機器人對戰陣容
- `POST /api/bots/upload`: 上傳自訂 Bot (.py)，自動進行 AST 安全稽核並收錄
- `POST /api/bots/fetch`: 從 URL 或本機路徑抓取 Bot (.py)，支援背景自動同步
- `POST /api/bots/rescan`: 手動觸發背景機器人掃描與遠端同步
- `POST /api/bots/delete`: 刪除已上傳的 Bot
