# Apex bot 工作歷史與交接（2026-12-13）

給接手者（agy）：這份檔案說明目前狀態、Henry 的要求、已驗證的引擎事實、做過什麼、結果如何，以及下一步。**全部未提交 git，不要 commit、不要複製到 `bots/incoming`，除非 Henry 說。**

## 1. 目標與 Henry 的規矩

- 目標：寫出很強的 bot「Apex」（`competitors/apex/submission/bot.py`），之後再從它衍生中、弱兩個版本。
- 測試對手：`bots/uploaded/Goal_control.py`（簡稱 control / CTL）。**不能做針對 control 的 bot，不能讀對手原始碼來預測行為**；只能用遊戲資料、引擎公式、觀測。
- 方法：**能直接算的用算的（引擎公式、怪物 AI、距離、移速、DPS、能量），只有不確定的地方才估計**。不要憑感覺定門檻。
- 數據欄位推招式，不要用名字猜。
- 預設以人形跑圖（回能、轉圈掃視野）；打架、買東西、趕路才變身。
- 設計意圖：大家都能輕鬆刷怪，真正的較量在單挑。「同條件單挑贏、全場輸」代表問題不在單挑操作。
- CPU：最多 4 個 worker，測試程序設 BelowNormal（`tools/lowprio.ps1`，它只認得檔名清單裡的腳本，新腳本要自己加或手動降優先權）。長時間背景跑要先說明在跑什麼。
- 不要動 Henry 的 server（server.py，127.0.0.1:8765）。
- 回覆一律中文。

## 2. 檔案

| 路徑 | 內容 |
|---|---|
| `submission/bot.py` | 現行版本 = v22wip（下面第 6 節的半成品，**未測試**） |
| `history/bot_v20.py` | v20：48 場 28 勝 20 敗 |
| `history/bot_v21.py` | v21：換血模擬 + 對手能量預測 + 金幣收益商店；16 場 8 勝 8 敗 |
| `history/bot_v22wip.py` | 同現行 bot.py |
| `DESIGN_V2.md` | 設計文件（架構、引擎事實、實作順序）。第 5 步就是現在做的換血/追擊/避戰 |
| `tools/human.py` | `python human.py BOT.py N [MAXT]`：1v1 對 control，seed 5000+i，奇數局換座位；輸出每局勝負、死因、最後兩次變身轉換、統計。環境變數 `IDS=3,6,...` 只跑指定局 |
| `tools/econ.py` | `python econ.py BOT.py N`：經濟曲線（各時間點金幣、等級、有武器比例、商店動作次數） |
| `tools/fightlog.py` | `python fightlog.py BOT.py i`：重跑第 i 局，印出最後 500 tick 雙方動作、能量、距離、必殺槽、等級，以及每一下傷害（誰打的、多少） |
| `tools/bigdmg.py` | `python bigdmg.py BOT.py i`：列出 HERO 受到 >12 的單次傷害 |
| `tools/mobarena.py` | 單隻怪物競技場（`MOBS`、`WSET`、`TRACE=i` 環境變數） |
| `tools/htrace.py` | 逐 tick 追蹤最後 N tick |

工具裡的路徑寫死 `D:/Henry/Documents/變身大亂鬥`。執行時把 `snap/xxx.py` 換成實際 bot 路徑。

## 3. 已在原始碼驗證的引擎事實（重點）

- 計分：名次 10/6/4/2/1/0，每殺 +2。20 tick/s；觀測延遲 3 tick；APM 每 20 tick 最多 6 個非 NONE 動作；每 tick 20ms，逾時 30 次失格。
- 人形：速度 0.42/tick，回能 1/tick；不能攻擊和 DODGE；**受到任何傷害即淘汰**。
- 變身：需能量 ≥60；同 tick 生效，16 tick 無敵，**必殺槽回滿（上限 2.0）**；消耗 0.075/tick × drain_mult（特殊形態再 × special_form_drain_mult）。槽每 tick 回 0.0008（circuit/engine_core 為 0.0025），擊殺 +0.5。
- 傷害（`simulation.py` `_effective_power_mult`、`_cooldown_scale`、`_apply_damage`）：
  - 倍率 = 1 + (lvl−1)×0.14，特殊形態再 × special_form_power_mult（一般 1.45，time_power/chaos_qilin 1.65，perfect_lion/absolute_iron 1.7）。
  - 冷卻 × max(0.75, 1−(lvl−1)×0.08)。
  - 受傷 ÷ max(0.4, def_mult + 武裝 def_bonus)；DEFEND ×1.8；BURN 防禦 ×0.85；metal_lion 特殊形態無視防禦。
  - 3 級 + 特殊形態的普攻 DPS 約為 1 級的 2.2 倍。
- 商店（STANDARD）：抽卡 25；升等 1→2 為 50、2→3 為 100（到 3 級解鎖特殊形態）；擴槽 55 / 90；變賣 +12。抽卡：62% T1、35% T2、3% T3；T1/T2 中 60% 武裝、40% 必殺。讀條 18 tick 不能動，被打斷會暈。
- 對手觀測欄位：位置、速度、面向、形態、low_energy_fx（能量 ≤25%）、armors、power、special_form、statuses、casting/switching/defending。**看不到**：能量、等級、必殺、無敵、架勢。
- visible_warnings：pending_strikes（divine_judgment、fantasy_drop 系列落點、sacred_dance、venom_throw）有位置、半徑、eta。
- 時停（god_time_count）：凍住所有其他人 246 tick；被凍住的人整個 update 被跳過，**無敵 tick 不會倒數**（凍結時若在無敵中，整段免疫）；施放者傷害 ×2。

## 4. 必殺表（`FINISHER_DATA` + `_execute_finisher_stage2`，`simulation.py:2319`）

所有必殺都分兩段：按 FINISHER 進入架勢（一段，扣槽，最長 60 tick，fantasy_drop 系列 45 tick 在空中，divine 70 tick），之後 ATTACK / POWER_ACTIVE / ARMOR_SPECIAL 帶 target 釋放（二段）。時間到會自動釋放。**對手的架勢在觀測中看不到。**

| 必殺 | 傷害 | 槽 | 實際效果 |
|---|---|---|---|
| iaido_finisher | 42 | 1 | 突進 ≤9m，斬擊圈中心在前方 0.45r，半徑 7；無視防禦；**命中的變身者（非無敵）被強制打回人形** |
| true_final_fantasy_drop | 46 | 1.5 | 一段空中 45 tick；二段突進 ≤13m，6 tick 後落點半徑 8.8 爆炸；無視防禦；火 |
| fantasy_drop | 31 | 1 | 同上，突進 ≤9.5，半徑 6.8 |
| god_time_count | 0 | 1.5 | 時停 246 tick，施放者傷害 ×2 |
| divine_judgment | 48 | 1.5 | 指定點 10 tick 後落雷，半徑 8.5；一段有透視 |
| assassin_art | 36 | 1 | 22m 內最近瞄準點的目標；若目標面向背對（dot<0.2）、我隱身或被高障礙擋 → 瞬移背後 ×1.35；否則正面突刺 4.5m、0.75 倍 |
| strangle_slam | 38 | 1 | 抓 5.7m 內目標，無視防禦，暈 14 |
| sacred_dance | 32 | 1 | 18m 內指定點半徑 6.8：麻痺 40 + 4 段 0.28 倍 |
| ki_fist | 28 | 1 | 3D 子彈：半徑 1.5、速度 2.2、射程 28 |
| requiem_lullaby | 0 | 1 | 睡眠 70；睡眠中下一擊 ×1.6（deadly_snake 1.9） |
| final_impact / blazing_strike / thunder_circle / permafrost_spin | 30/30/24/26 | 1 | **有武器時只附魔**：下一次武器攻擊 ×1.6、範圍 +1.6，帶元素（突進 3/0/0/4.5）。沒武器才是範圍傷害（blazing 燃燒、thunder 麻痺 38、permafrost 凍結：碎冰下一擊 ×1.45） |
| tidal_surf | 26 | 1 | 突進 5.5 + 範圍 + 水地形（濕身 → 電擊連段）；有武器時也附魔 |
| venom_throw | 18 | 1 | 16m 投擲，10 tick 後半徑 6.5，中毒 110 |

## 5. 版本歷程與結果

| 版本 | 內容 | 結果 |
|---|---|---|
| v16 | 舊骨架 | 48 場 26 勝 |
| v18 | 預設人形、t_threat、掃視野轉圈、人形逃跑方向 | 人形死亡偏多（逃跑耗光、買東西讀條） |
| v19 | 指令歷史預測自身位置、怪物追擊模型、逐種怪物安全距離帶（`mob_band`）、刷怪收益排序 | 單怪競技場幾乎零傷；48 場 27 勝；c2000 金幣 91 |
| v20 | 商店先抽武器再升等 | 48 場 28 勝 20 敗；經濟：賺得比 control 多（t4000 232 vs 199），但等級落後（1.88 vs 2.71）；20 敗中 19 場是變身後能量耗光、人形被殺 |
| v21 | `duel_eval` 換血模擬（引擎倍率、命中率、能量消耗、爆發）、`ebel_update` 對手能量區間、逃不掉就趁能量高開打、對手逃跑且算得贏就全力追、人形時打不贏不變身並遠離、商店改成每枚金幣收益（升等用引擎倍率，武器用實測循環賽分數 ARMOR_SCORE） | 16 場 8 勝 8 敗（雜訊內）。死法改成「判斷能贏開打然後輸」 |

### v21 輸局逐 tick 分析（`tools/fightlog.py`，第 12、0、7、15 局）

- 第 7 局：對手 metal_lion lvl3，雙方 20m 同時開特殊形態；我立刻在 19.5m 放必殺（對手正在 18 tick 無敵中）→ 落空；對手 6.6m 放 iaido，一發 56.5 並把我打回人形 → 淘汰。
- 第 15 局：對手 metal_lion lvl3 + true_final_fantasy_drop，貼身一發 85.4，我 91 能量歸零。
- 第 12 局：對手長槍普攻兩下各約 18 + ki_fist 31.9；我只打中一下 20；我的 armor_special 吃掉必殺槽，必殺二段也落空。
- 第 0 局：我 lvl3 加農砲、能量 61，對手 lvl2、能量 47 且在往外跑，我沒追（對手出視野後去刷怪、商店），之後我一直維持變身把能量耗到 3，被打回人形後被殺。
- **結論：輸在必殺**。v21 把對手爆發當成 28×0.5，實際是每次變身 2 槽、lvl3 特殊形態一發 50–85，iaido 還會直接打回人形。我的必殺在 4 場最後交手中 0 命中。

## 6. 現行 bot.py（v22wip）已改但未測試的部分

1. `ebel_update`：對手 `inv_until`（看到變身 +16、開特殊形態 +18、偵測到 dash +7/9）、`fin` 必殺槽估計（變身設 2、每 tick +0.0008、我單 tick 受傷 ≥20 時最近的對手 −1）。
2. `e_inv(e, lead)`、`e_fin(e)` 輔助函式。
3. `duel_eval` 爆發：雙方依槽數 × 傷害 × 倍率 × 0.6 命中；對手用 `FIN_AVG = 34`（尚未按招式區分）。
4. 不在對手無敵時起手必殺、不在無敵時放二段、不在無敵時普攻（按飛行時間）。
5. armor_special 只在沒有一般必殺或槽 ≥2 時用。
6. `chase_memory`：正在追的逃跑對手記憶可追 150 tick（原 50）。

需要先跑 16 場確認沒壞掉（語法已通過）。

## 7. 下一步（Henry 已同意的方向：按招式寫條件規則，省算力）

1. **我方每招的使用條件**：
   - iaido：對手變身中、非無敵、d ≤ 約 15。
   - 時停：對手非無敵、距離近，時停中走過去 ×2 打；對手若在無敵中就不要放。
   - 附魔四招（有武器時）：只在普攻冷卻快好且在範圍內時用，下一擊就打出 ×1.6。
   - requiem / permafrost / sacred_dance / thunder（無武器）：控場後接重擊或第二發必殺。
   - assassin_art：對手面向背對我（用觀測中的 facing）或有高障礙擋時才放。
   - strangle：d ≤ 5.5。ki_fist：算提前量，中距離。
   - fantasy_drop 系列：落點預測。
2. **辨認對手的必殺**（看過一次就記住）：KI_BLAST 樣式子彈 → ki_fist；沒有飛行能力卻在空中 >14 tick → fantasy_drop 系列；觀測 tick 一次跳 >100 → 時停（施放者為最近的變身對手）；能量未歸零就被打回人形 → iaido；visible_warnings 的半徑與 eta 可對應 divine（8.5、10）、fantasy（6.8/8.8、6）、sacred_dance、venom。
3. **對應閃避**：
   - 對手持 iaido 且有槽 → 我不在無敵時不進 17m。
   - 對手持時停且槽 ≥1.5 → 避免在它附近變身開打。
   - 對手剛用掉必殺 → 壓上去。
   - 預警圈：注意觀測延遲 3 tick，eta 要扣 3。
4. 改完跑 16 場，再看 fightlog 驗證必殺命中與被命中，最後跑 48 場。
5. 之後：充電怪（CHARGER）刷怪仍慢（之前把 hi 設 4.6 沒生效）；最後衍生中、弱版本。
