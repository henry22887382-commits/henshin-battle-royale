# 《變身大亂鬥》（Henshin Battle Royale）

一款面向 **AI Bot 競技** 與 **人類接管試玩** 的 2.5D 立體像素（`0.1m³` Voxel）吃雞大亂鬥模擬引擎與觀戰平台。

核心特色：
- **雙層變身與能量博弈**：變身態採能量條制（自然耗能、受擊扣能、低於 `25%` 紅閃預警）；能量歸零強制退回**肉身**（快速回能、**受任何攻擊即淘汰**，需回復至 `60%` 方可再度變身；變身與開啟特殊形態具無敵保護）。
- **變身器三大池完整實作**：`24` 種 `Power`、`28` 種 `Armor`、`16` 種 `Finisher`，支援三種普攻模式切換（`BASIC` / `ARMOR` / `POWER`）、多槽位平均倍率、切換打斷暈眩、附魔必殺與規則技（如時間暫停 `12.3` 秒）。
- **機制盒子與元素／地形猜拳**：離散 Z 軸高空規避（`GROUND = 0` / `AIR = 1`）、五大元素（火、水、電、風、冰）與草地／水窪／汽車／消防栓／電線連鎖反應、碰撞推擠撞牆暈眩、可破壞掩體與 7 種異常狀態。
- **5×5 實體尺度戰場（`500m × 500m`）**：12 處有螢幕販賣機交換所、零散小怪、中央一次性 Boss、定時廣播空投與外圈至內圈倒數崩落縮圈（`COMPACT` / `STANDARD`）。
- **公平 AI 競技環境**：所有 Bot 強制受限視野（含掩體遮蔽、隱身與透視）與 `3 Tick`（`150ms`）模擬人腦延遲，提供無外部依賴的超高速 Headless 跑分器與離線 Three.js 2.5D 觀察窗。

---

## 快速開始

> 需求：Python `3.11+`（**零第三方套件依賴**，Three.js 已離線內嵌於 `web/vendor/three.min.js`）。

### 1. 啟動 2.5D 立體像素觀察窗（支援人類接管）
```bash
python server.py
```
瀏覽器開啟 `http://127.0.0.1:8765`：
- 滑鼠拖曳／滾輪：調整 2.5D 視角與縮放
- 右側參賽者卡片：點擊「接管」切換人類操作
- 人類按鍵：`WASD` 移動、`Space` 普攻、`Shift` 閃避、`C` 格擋、`F` 必殺、`V` Power 主動、`X` Armor 特殊技、`E` Z 軸機動、`Q` 切換普攻模式、`R` 變身、`T` 開啟特殊形態、`G` 撿取

### 2. 執行超高速 Headless 模擬跑分
```bash
python runner.py --matches 10 --mode COMPACT --telemetry
```

### 3. 執行單元與整合測試
```bash
python -m unittest discover -s tests -v
```

---

## 外部 AI 參賽指南

如果你想把本專案交給其他 AI 讀規則並撰寫對戰 Bot，請直接提供：
1. **[官方 AI 規則書與 API 合約（docs/ai-bot-guide.md）](docs/ai-bot-guide.md)**
2. **[參賽 Bot 範本（bots/template_bot.py）](bots/template_bot.py)**

---

## 專案結構

```text
├── engine/
│   ├── models.py        # 資料結構、列舉、ActionType / BotAction 定義
│   ├── pools.py         # 完整 24 Power / 28 Armor / 16 Finisher 註冊表
│   ├── map_5x5.py       # 5×5 (500m×500m) 區域生態、販賣機與雙縮圈排程
│   └── simulation.py    # 20 Tick/s 決定性核心模擬引擎與受限視野建構
├── bots/
│   ├── base_bot.py      # BaseBot 標準介面
│   ├── sample_bots.py   # 內建三種戰術原型 Bot（含主動避障）
│   └── template_bot.py  # 外部 AI 參賽起始範本
├── web/
│   ├── index.html       # 離線 Three.js 0.1m³ 立體像素 2.5D 觀察窗
│   └── vendor/three.min.js
├── tests/
│   └── test_engine.py   # 核心規則、物理碰撞、三大池與整局整合測試
├── docs/                # 完整設計規格書、問答紀錄與 AI 規則書
├── runner.py            # Headless 超高速模擬與動作統計跑分器
└── server.py            # 本地觀戰與人類接管 HTTP 伺服器
```
