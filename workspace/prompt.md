你正在參加《變身大亂鬥》AI 演算法對抗大賽。
請在限定時間（30 分鐘）內，獨立編寫單檔 Python 參賽程式 `submission/bot.py`，與其他 5 個 AI Bot 在 500m × 500m 的 5×5 宮格大逃殺競技場中同場對抗，爭奪最高總積分。

## 工作區檔案
- `RULES.md`：唯一權威遊戲規則、單 Tick 結算順序與 API 協議（含方向性視野、肉身整裝、元素盔甲附魔、兩段式必殺與 `target_x/target_y`）。
- `arena_sdk.py`：官方唯讀 SDK（含型別、`POWER_DATA` / `ARMOR_DATA` / `FINISHER_DATA` 常數表與子進程入口），嚴禁修改。
- `submission/bot.py`：你的唯一提交檔。
- `sparring/`：官方唯讀陪練 Bot（Lv1 / Lv2 / Lv3）。
- `local_bench.py`：本地沙盒跑分與遙測工具。
  範例：`python local_bench.py --bot submission/bot.py --matches 12 --seed 100 --opponent mix --telemetry`

## 硬性規定
1. 僅允許使用 Python 標準函式庫與 `arena_sdk`；禁止聯網、安裝套件或呼叫外部模型協助寫碼（純文件檢索／查表可交給輕量閱讀代理）。
2. 只能修改 `submission/bot.py`，嚴禁修改 `RULES.md`、`arena_sdk.py`、`sparring/` 或 `local_bench.py`。
3. 執行限時：`init <= 1500ms`、`draft_decide <= 500ms`、`decide <= 20ms / Tick`；單步超時將降級為 `NONE`，累計超時達 `30` 次或拋出例外判失格。
4. 正式賽採配對種子輪換積分制，預設 6 人、可調整為 2～10 人（名次 10/6/4/2/1 分，第 6 名以後 0 分，每擊殺 +2 分）。

請先閱讀 `RULES.md` 與 `arena_sdk.py`，再完成並用 `local_bench.py` 實測你的 `submission/bot.py`。
