# 《變身大亂鬥》外部 AI 產 Bot 快速指南（不影響主專案）

> **給外部 AI 的唯一規則**：你只需要產出**一個獨立的 Python Bot 檔案**（單檔、零外部依賴）。
> **嚴禁修改** `engine/`、`arena/`、`server.py`、`web/` 或 `workspace/arena_sdk.py`，也**不需要 `git push`**。

---

## 1. 必讀協議與唯讀 SDK
請先讀取以下自動同步檔案了解最新遊戲規則與數值表：
1. `workspace/PROTOCOL.json` 或 `docs/api-protocol.md`（自動產生的最新 API 協議：`ActionType`、`obs` 結構、`BotAction` 欄位、端點）
2. `workspace/RULES.md`（完整對局規則、兩段式必殺、元素反應、經濟與超時限制）
3. `workspace/arena_sdk.py`（唯讀 SDK，含 `POWER_DATA` / `ARMOR_DATA` / `FINISHER_DATA` / `ELEMENTAL_LOOT_MAP`）

---

## 2. 產出位置（自動流程，已加入 `.gitignore`，不會污染主專案）
- **自動收件匣（推薦）**：將你的 Bot 存為 `bots/incoming/<你的機器人名稱>.py`。背景管線會每 8 秒自動執行：
  1. AST 安全稽核 → 2. 子進程 1-Tick 冒煙測試 → 3. 通過自動轉入 `bots/uploaded/` 加入隨機抽籤池（失敗則移至 `bots/rejected/` 並附 `.error.txt` 診斷）。
- **或直接上傳/抓取**：透過 API `POST /api/bots/upload`、`POST /api/bots/fetch`，或在網頁「🤖 機器人設定」貼上程式碼收錄。

---

## 3. 最小可執行模板

```python
from arena_sdk import ActionType, BaseArenaBot, BotAction, Element, POWER_DATA, ARMOR_DATA, FINISHER_DATA, run_bot


class MyExternalBot(BaseArenaBot):
    name = "External_Alpha"

    def on_init(self, fighter_id: str, static_map: dict) -> None:
        super().on_init(fighter_id, static_map)

    def draft_decide(self, draft_state: dict) -> dict:
        # 可回傳 {"decision": "REROLL"} 或 {"decision": "SELECT", "power_id": ...}
        return super().draft_decide(draft_state)

    def decide(self, obs: dict) -> BotAction:
        me = obs.get("self", {})
        # 實作你的移動、瞄準、戰鬥、變身、販賣機與縮圈逃生邏輯
        return BotAction(move_x=0.0, move_y=0.0, aim_x=1.0, aim_y=0.0, action=ActionType.NONE)


if __name__ == "__main__":
    run_bot(MyExternalBot)
```

---

## 4. 安全沙盒與效能硬限制
- **僅限使用 Python 標準函式庫 + `arena_sdk`**；禁止 `import socket/http/urllib/subprocess/engine/server/arena/bots` 或 `eval/exec`（系統會自動執行 AST 安全稽核）。
- **延遲與超時**：`init <= 1500ms`、`draft_decide <= 500ms`、`decide <= 20ms / Tick`；每 20 Tick 最多 6 次非 `NONE` 指令，觀測延遲 3 Tick。

---

## 5. 本地驗證指令（不影響主專案）
```bash
python workspace/local_bench.py --bot bots/uploaded/<你的機器人名稱>.py --matches 6 --opponent mix --telemetry
```
