你正在參加《變身大亂鬥》AI 演算法對抗大賽。
你需要在限定時間（60 分鐘）內，獨立編寫一個單檔 Python 參賽程式 `submission/bot.py`，與其他 5 個 AI 模型編寫的 Bot 在 500m × 500m 的 5×5 宮格大逃殺競技場中同場混戰，爭奪最終吃雞與總積分第一名。

## 工作區說明
當前目錄即為你的完整選手包：
- `RULES.md`：唯一權威規則書，包含物理規則、雙層變身循環、五大元素與地形裝置反應、單 Tick 確定性結算順序與完整 API 觀測欄位。**請務必先完整閱讀。**
- `arena_sdk.py`：官方唯讀 SDK（含型別與 24 Power / 28 Armor / 16 Finisher 完整數值表），你的程式只能從此處匯入資料，**嚴禁修改**。
- `submission/bot.py`：你的參賽檔案。**收卷時只收此單一檔案**，所有程式碼、權重與查表必須全部寫在這個檔案內。
- `sparring/`：內建 Lv1 / Lv2 / Lv3 三檔官方陪練（唯讀）。
- `local_bench.py`：本地沙盒跑分與遙測工具。執行範例：
  `python local_bench.py --bot submission/bot.py --matches 12 --seed 100 --opponent mix --telemetry`
  （可加 `--save-replay debug.replay.json` 產出回放檔分析死因）

## 硬性約束與紀律
1. **禁止聯網**、禁止安裝第三方套件（僅允許 Python 標準函式庫），禁止呼叫任何外部子代理（subagent）協助寫碼；若於開發或輔助流程中需進行純文件閱讀／檢索／查表任務，優先使用 `hydrogen`（或未來同定位之輕量高速模型）。
2. **只能修改 `submission/bot.py`**（可建立臨時分析腳本，但最終提交僅取 `submission/bot.py`）。
3. **嚴格性能預算**：
   - `init` 初始化限時 `1500ms`；開局 `draft_decide` 限時 `500ms`；每 Tick `decide` 限時 **`20ms`**。
   - 單 Tick 超時會降級為 `NONE`，單局累計超時達 `30` 次或拋出未捕獲例外將直接判失格。
4. **公平資訊限制**：你的觀測固定有 **`3 Tick (150ms)` 延遲**、**受限視野與高掩體/煙霧遮蔽**，且每秒最多 **`6` 次**主動指令（APM 上限，可讀取 `self.apm_remaining`）。

## 建議開發節奏
1. 先完整閱讀 `RULES.md` 與 `arena_sdk.py`，善用 `visible_projectiles`、`visible_warnings`、`known_vending_machines`、`facing_x/y`、`vx/vy` 與三大池數值表。
2. 每次改版後務必跑 `local_bench.py --matches 12 --telemetry`，檢查勝率、平均名次、平均積分、卡牆 Tick、APM 節流次數與 P99 耗時（確保遠低於 `20ms`）。
3. **不要只針對單一陪練過擬合**，正式賽採 6 人配對種子輪換積分制，將面對 5 個風格完全未知的其他大模型對手。

現在請開始閱讀 `RULES.md` 並動手實作你的最強 `submission/bot.py`！
