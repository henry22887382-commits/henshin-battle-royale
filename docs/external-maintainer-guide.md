# 《變身大亂鬥》外部代理維護指南（External Maintainer Guide）

> 本文件供新接手的 AI 代理或外部協作者快速掌握專案架構、單一事實來源（SSOT）、自動化管線與驗證流程。

---

## 1. 核心架構與單一事實來源（SSOT）

| 模組 | 職責 | 注意事項 |
| :--- | :--- | :--- |
| `engine/models.py` | 核心列舉（`ActionType`、`Element`、`StatusType`、`AttackMode`、`FormState`、`ZLayer`）與資料結構 | 修改後需同步更新協議 |
| `engine/pools.py` | 24 Power / 28 Armor / 16 Finisher 數值與技能定義 | 修改技能機制前必先確認 `docs/pool-architecture.md` |
| `engine/map_5x5.py` | 5×5 都市縮圈地形、建築屋頂、裝置與生成點 | 與前端 `art_engine.js` 座標一致 |
| `engine/simulation.py` | 20 Tick/s 主模擬迴圈、3-Tick 觀測延遲、APM 節流、元素反應與 PvE | 保持決定性（seed 可重現） |
| `arena/build_sdk.py` | **協議與 SDK 自動產生器** | 依 `models.py` / `pools.py` 產生 `workspace/arena_sdk.py`、`workspace/PROTOCOL.json`、`docs/api-protocol.md` |
| `arena/bot_registry.py` | **背景 Bot 管線**：掃描、上傳、URL/路徑抓取、AST+冒煙測試、隨機抽籤 | 支援 `bots/incoming/` → `bots/uploaded/` / `bots/rejected/` |
| `arena/sandbox.py` | AST 安全稽核 + 子進程 JSONL 沙盒（`init`/`draft`/`tick` 超時控制） | — |
| `server.py` | HTTP + JSON 觀察窗伺服器（預設 `127.0.0.1:8765`） | 啟動時自動比對 `PROTOCOL_HASH` 並啟動 `BotRegistry` 背景執行緒 |
| `web/index.html` & `web/art_engine.js` | Three.js 2.5D Voxel 前端、HUD、海克斯抽選、賽前機器人設定（`#bot-modal`） | 修改後務必用 `node --check` 驗證語法 |

---

## 2. 兩大自動化管線（維護時切勿破壞）

### A. 協議自動同步管線
1. `server.py` 啟動時會呼叫 `_ensure_protocol_synced()`，比對 `workspace/PROTOCOL.json` 的 `protocol_hash`。
2. 只要 `engine/models.py` 或 `engine/pools.py` 有變動，也可手動執行：
   ```bash
   python arena/build_sdk.py --sync-competitors
   ```
   或透過 API `POST /api/protocol/regenerate` 即時重生並同步至 `competitors/*/`。

### B. 外部 AI 產 Bot 自動收錄管線（零污染隔離）
1. 外部 AI 僅需閱讀根目錄 `BOT_PROMPT.md`、`workspace/PROTOCOL.json`、`workspace/RULES.md` 與 `workspace/arena_sdk.py`。
2. 產出的單檔 Bot 放入 `bots/incoming/*.py`（或透過 `/api/bots/upload`、`/api/bots/fetch`）。
3. `BotRegistry` 背景執行緒（每 8 秒）會自動執行 **AST 安全稽核 + 子進程 1-Tick 冒煙測試**：
   - 通過 → 自動轉入 `bots/uploaded/` 並納入隨機抽籤池。
   - 失敗 → 移至 `bots/rejected/` 並附 `.error.txt` 診斷。
4. `bots/incoming/*.py`、`bots/uploaded/*.py`、`bots/rejected/` 均在 `.gitignore` 內，**切勿取消忽略或提交玩家測試 Bot**。

---

## 3. 維護驗證清單（每次修改後必跑）

```bash
# 1. 引擎與戰場核心測試
python -m unittest tests/test_engine.py tests/test_arena_sandbox.py tests/test_bot_registry_and_protocol.py -v

# 2. 若改動 engine/pools.py 或 engine/models.py，重新產生 SDK 與協議
python arena/build_sdk.py --sync-competitors

# 3. 若改動 web/art_engine.js 或 web/index.html，檢查 JS 語法
node --check web/art_engine.js

# 4. 啟動伺服器並確認 /api/state、/api/protocol、/api/bots 回傳 200 OK
python -u server.py
```

---

## 4. 常見環境注意事項（Windows PowerShell）
- Windows PowerShell 5.1 不支援 `&&` / `||`，請使用 `;` 分隔指令。
- 寫入或重構時保持單檔測試可獨立通過，並維持現有 `server.py` 與前端 `#bot-modal` / `#draft-modal` API 契約相容。
