# 《變身大亂鬥》開發與驗證狀態快照（Dev Snapshot）

> 本文件供壓縮對話或新開工作階段快速接續專案使用。

## 1. 專案文件清單
- 專案首頁：[README.md](file:///d:/Henry/Documents/%E8%AE%8A%E8%BA%AB%E5%A4%A7%E4%BA%82%E9%AC%A5/README.md)
- 官方 AI Bot 規則書：[ai-bot-guide.md](file:///d:/Henry/Documents/%E8%AE%8A%E8%BA%AB%E5%A4%A7%E4%BA%82%E9%AC%A5/docs/ai-bot-guide.md)
- 設計問答全紀錄：[qa-log.md](file:///d:/Henry/Documents/%E8%AE%8A%E8%BA%AB%E5%A4%A7%E4%BA%82%E9%AC%A5/docs/qa-log.md)
- 方案總綱：[game-skeleton.md](file:///d:/Henry/Documents/%E8%AE%8A%E8%BA%AB%E5%A4%A7%E4%BA%82%E9%AC%A5/docs/game-skeleton.md)
- 系統規格草案：[system-spec.md](file:///d:/Henry/Documents/%E8%AE%8A%E8%BA%AB%E5%A4%A7%E4%BA%82%E9%AC%A5/docs/system-spec.md)
- 5×5 地圖設計：[map-5x5-design.md](file:///d:/Henry/Documents/%E8%AE%8A%E8%BA%AB%E5%A4%A7%E4%BA%82%E9%AC%A5/docs/map-5x5-design.md)
- 美術與視覺規範：[art-style-spec.md](file:///d:/Henry/Documents/%E8%AE%8A%E8%BA%AB%E5%A4%A7%E4%BA%82%E9%AC%A5/docs/art-style-spec.md)
- 三大池規格：[pool-power.md](file:///d:/Henry/Documents/%E8%AE%8A%E8%BA%AB%E5%A4%A7%E4%BA%82%E9%AC%A5/docs/pool-power.md)、[pool-armor.md](file:///d:/Henry/Documents/%E8%AE%8A%E8%BA%AB%E5%A4%A7%E4%BA%82%E9%AC%A5/docs/pool-armor.md)、[pool-finisher.md](file:///d:/Henry/Documents/%E8%AE%8A%E8%BA%AB%E5%A4%A7%E4%BA%82%E9%AC%A5/docs/pool-finisher.md)

## 2. 程式模組與最新優化
- **完整三大池**：`engine/pools.py` 已完整實作 **24 Power / 28 Armor / 16 Finisher**。
- **核心物理與規則強化**：`engine/simulation.py` 新增分段安全位移（杜絕突進／閃避／擊退穿牆）、撞牆暈眩、可破壞掩體、`DEFEND` 格擋、碎冰加傷、聖潔盔甲淨化、重新變身回滿必殺槽、屋頂 Z 軸站立高度（`standing_elev`）、怪物 AI 狀態機（`PATROL → CHASE → ATTACK → RETURN`＋菁英／BOSS 預警 AoE）、10–15 分鐘標準經濟（開局無免費武裝／必殺、動態 `shop_costs`）。
- **Bot 與跑分**：`bots/sample_bots.py` 加入主動避障、全技能呼叫與動態 `shop_costs` 讀取；新增外部參賽範本 `bots/template_bot.py`。
- **0.05m 微體素美術引擎（`web/art_engine.js`）**：
  - 採用 0.05m 微體素＋Face Culling＋0fps.net Vertex AO＋Inverted-Hull 外框＋8 層零 GC 實心體素粒子池。
  - 對齊 `docs/art-style-spec.md`：全 24 種 Power 剪影與全 28 種 Armor 武器造型、三段式前後搖動作（Windup → Active → Recovery）、低血量「紅色一閃一閃」隨能量加速閃爍。
  - **6 種動態元素地形**（`GRASS`、`WATER`、`FIRE`、`ICE`、`STEAM`、`POISON_CLOUD`）：底層等比平鋪像素紋理＋1:1 真實比例立體體素元素叢（火海滿佈 1.7–2.6m 躍動三層發光火焰柱，絕不隨半徑拉成扁餅），地形轉化（`GRASS→FIRE`、`WATER→ICE`）與風助火勢擴張即時重建。
  - **9 種元素反應與五大元素必殺積木**：補齊 `ELEM_REACTION`（蒸發、水窪導電、潮濕感電、風助火勢、水面凍結、碎冰暴擊、驚醒暴擊、草地著火、消防栓爆裂）與 `RING` 五元素標準粒子積木爆發。
  - **全 7 種異常狀態 3D 表現**：凍結多層冰晶牢籠、暈眩頭頂旋轉三星環、睡眠浮動 `Z`＋紫泡、潮濕水漬環＋滴水、灼燒跳動火團＋餘燼、麻痺抽搐＋共享幾何零 GC 電弧、中毒暗紫毒環＋雙色毒泡。

## 3. 關鍵除錯與根因紀錄（2026-12-11）
- **「一堆火仍是地上橘色圈」根因**：
  1. `server.py` 先前對 `/art_engine.js` 回傳 `Cache-Control: public, max-age=3600`，且 `web/index.html` 的 `?v=5` 未遞增，導致瀏覽器持續執行舊版圓盤渲染腳本。已修正為僅 `/vendor/` 快取，其餘檔案一律 `no-store`，並升版至 `?v=6`。
  2. `map_5x5.py` 草地／水窪半徑達 `15–22m`，舊版直接水平 `scale(t.r, 1, t.r)` 將體素拉成扁大餅；已改為等比地紋＋依面積撒佈 1:1 真實比例立體體素火焰柱／草叢／冰晶／白雲／毒泡。
  3. `engine/simulation.py` 區域必殺技原先只發無元素的 `"kind": "RING"`；已補齊 `element` 與五元素標準積木爆發。
- **「玩一下就卡住」根因**：
  1. 接管角色被淘汰（`ELIMINATED`）後仍鎖定屍體鏡頭＋保留戰爭迷霧黑幕且無提示，體感如當機；已改為淘汰後自動關閉迷霧、解除跟隨並顯示自由觀戰提示。
  2. `spawnLightning3D` 原每次新建 14 個 `BoxGeometry` 導致 GC 抖動；已改為共享 `lightningUnitGeo`＋共享材質零 GC。
  3. 時間暫停（神之御數）提示過小易誤判卡死；已升級為醒目頂部紫金膠囊橫幅提示。
  4. `mode-select` 下拉選單未同步後端預設 `STANDARD`；已修正並與 `state.schedule_mode` 自動同步。
- **「重開卡住 / UI 衝突 / 飛行跳躍無動畫」根因**：
  1. `web/index.html` 的 `btn-reset.onclick` 殘留已刪除的舊 3D 變數（`staticBuilt`、`disposeObj3D`、`staticGroup`、`fighterMeshes` 等），點擊直接拋出 `ReferenceError` 中斷並鎖死 `pollEpoch`；已改由 `art.resetMatch()` 統一安全清理並自動退出 `replayMode`。
  2. `#shop-panel`、`#skill-bar`、`#hud-help` 三者皆擠在 `bottom: 14px` 互相覆蓋；已重排為 `#shop-panel` 在小地圖正上方（`left: 14px; bottom: 192px`）、`#hud-help` 移至右上角（`right: 14px; top: 14px`）、`#smart-prompt` 上移至 `bottom: 94px`，並於按鈕點擊後自動 `blur()` 杜絕按 `Space` 誤觸頂部按鈕。
  3. 角色 `sig` 原包含 `f.z_layer` 導致起跳／落地瞬間整隻 Rig 被銷毀重建，且 `shadowDisc` 跟著飛到半空、雙翼合併於單一樞紐無法振翅；已將 `z_layer` 移出 `sig`，拆分 `bodyRoot`（上浮）與地面 `shadowDisc`/`footRing`（依高度縮小），拆分左右獨立 `leftWingPivot`/`rightWingPivot` 實現高頻振翅，並補上平滑升降插值、起跳拉伸、滯空懸浮＋氣流／火焰尾跡、落地壓縮與揚塵。
- **全棧 QA 巡檢追加修復（8 項隱藏實戰 Bug）**：
  1. `engine/simulation.py`：時間暫停（`time_freeze_ticks > 0`）期間凍結非施放者的敵方飛行道具。
  2. `web/index.html`：`onResize()` 補齊呼叫 `art.resize(w, h)` 更新相機長寬比，並將 2D HUD 套用 `devicePixelRatio`（最高 2x）消除縮放變形與高 DPI 模糊。
  3. `web/index.html`：滑鼠瞄準平面（`groundPlane.constant`）動態對齊玩家當前高度 `cf.elev`，修復屋頂與空中瞄準偏移；血條高度同步使用 `f.elev` 避免屋頂血條插身。
  4. `web/index.html`：重播模式進出遞增 `pollEpoch++`，杜絕即時輪詢覆寫重播畫面。
  5. `web/index.html`：多槽位滿載時，背包武裝／必殺提供「換槽1 / 換槽2 / 換槽3」按鈕（不再寫死只換槽 1）。
  6. `web/index.html`：無 Z 軸機動角色長按 `Space` 可持續維持 `DEFEND` 格擋，與技能欄一致。
  7. `web/index.html`：`#smart-prompt` 優先顯示凍結／暈眩／麻痺／睡眠／販賣機讀條／切換裝備等受控提示。
  8. `web/index.html`：2D HUD 新增 N 宮格 `WARNING` 倒數崩落秒數標籤（對齊 `art-style-spec.md` 第 3 節）。
- **核心遊玩體感全面升級（4 大硬傷一次修復）**：
  1. **全 24 種 Power 主動技（`Q`）與 7 種武裝必殺（`X`）專屬 VFX＋招式浮動名**：`engine/simulation.py` 全面補齊每一招的專屬 3D 體素特效與 `label`，`web/art_engine.js` 自動於頭頂飄出招式名。
  2. **地形邊緣自然化與 500m 地圖細節豐富化**：`getTerrainGroundTex` 改為有機不規則鋸齒像素輪廓＋清澈透亮水波（移除硬切正圓與雜亂花格）；各分區新增街角長椅、森林灌木與野花、濕地蘆葦與荷葉、廢墟三角錐等微體素近景裝飾。
  3. **手操即時響應與準星回饋**：輸入輪詢提速至 25ms（40Hz），左鍵普攻／右鍵閃避零延遲立即觸發；新增 2D HUD 動態瞄準準星（開火擴張發亮）。
  4. **小地圖地標與畫面邊緣方向導引**：小地圖標示販賣機（黃點）、空投（橘框）、菁英怪（橘點）、BOSS（紫點）；畫面邊緣顯示最近販賣機／空投／BOSS 方向距離膠囊。
- **AI 競賽 API、沙盒與選手包建設完成（對標 `chen-006/meow-ai-arena`）**：
  1. **P0 觀測 API 補齊（`engine/simulation.py`）**：`self` 補齊 `vx/vy/facing_x/facing_y/apm_remaining/casting_ticks/switching_ticks/invuln_ticks/vision_radius/xray_radius/elev`；新增 `visible_projectiles`、`visible_warnings`、`known_vending_machines`、`visible_fighters[].facing_x/facing_y/vx/vy` 與 `get_static_map_info()`；販賣機抽獎 T3 調降至 `3%`（`62% T1 / 35% T2 / 3% T3`）；`server.py` 改用 `secrets.randbits(31)` 真隨機。
  2. **零依賴選手包（`workspace/`）**：新增唯讀 `workspace/arena_sdk.py`（自動從 `engine/pools.py` 生成，含 24 Power / 28 Armor / 16 Finisher 數值表與 JSONL Runner）、權威規則書 `workspace/RULES.md`（含 10 步單 Tick 結算順序）、開賽與中場提示詞 `workspace/prompt.md` / `workspace/prompt_halftime.md`、3 階官方陪練 `workspace/sparring/lv1_basic.py` / `lv2_eco.py` / `lv3_tactical.py`、單檔提交範本 `workspace/submission/bot.py`、以及一鍵跑分器 `workspace/local_bench.py`。
  3. **獨立子進程沙盒與配對種子積分賽（`arena/`）**：`arena/sandbox.py` 實作 AST 靜態安全稽核、獨立子進程 JSONL 管線、`init(1500ms) / draft(500ms) / tick(20ms)` 超時降級與累計 30 次失格保護；`arena/tournament.py` 實作 6 人配對種子輪換制積分賽（10/6/4/2/1/0 + 每殺 +2 分）。
  4. **驗證**：22/22 單元測試全數通過（含 6 進程獨立沙盒對戰測試），`workspace/local_bench.py` 實測通過。
- **AI 對戰賽事工具、必殺技表現重製、手操與戰鬥平衡升級**：
  1. **賽制與評測工具（`arena/`）**：修復 `tournament.py` 以參賽者資料夾命名；新增 `mix_series.py`（600 場 Sonnet × Opus 混編車輪戰）、`quad_series.py`（180 場 4 強車輪賽）、`gear_audit.py`、`item_meta_stats.py`（36 場實戰裝備勝率統計）與 `export_highlights.py`；升級 `competitors/strong_bot/submission/bot.py`。
  2. **精選存檔與強 AI 預設陣容（`server.py`、`web/index.html`）**：新增 `/api/replays` 與 `/api/load_replay` 支援載入本地 `.replay.json` 精選存檔；預設對戰陣容改為 5 種流派強 Bot（`Sonnet`、`6.2sol GPT`、`StrongBot`、`Opus`、`TacticalZ`）。
  3. **必殺技分段動作與 3D 特效對齊（`engine/simulation.py`、`web/art_engine.js`、`web/showcase.html`）**：重製 `iaido_finisher`（突進殘影＋居合大斬弧）、`fantasy_drop / true_final_fantasy_drop`（Z 軸躍起＋9 Tick 墜地 `SLAM`）、`strangle_slam`（破防重摔＋短暫暈眩）、`ki_fist`（1.2m 超大體積 `KI_BLAST` 氣彈）、`venom_throw`（拋物線毒彈 `LOB_BOMB`）、`requiem_lullaby`（三層紫藍催眠音波）、`final_impact`（純武器附魔蓄力＋近戰突進增距）、`god_time_count`（時停波紋）。
  4. **手操「切槍式」極簡操作與視野／近戰／被動平衡（`web/index.html`、`engine/simulation.py`、`engine/pools.py`、`workspace/arena_sdk.py`）**：`W` 改為朝滑鼠游標前進（修正鏡頭跟隨期間 `mouseWorldPos` 座標鎖死問題）、WASD + 右鍵任意方向閃避、`Q` 切武器/能力、`滾輪 / 1–4` 切技能槽＋`E / 中鍵` 釋放；基礎視野縮至 `26m`（空中 `38m`）且背後視野降至 `55%`；玩家模式隱藏戰報與他人資訊並拉近鏡頭；近戰依 `SLASH / THRUST / STAB / SLAM / WHIP` 給予專屬加成，調高 Power／Armor 倍率被動並為 20 件輸出／強化裝甲補上 `atk_bonus`。
  5. **驗證**：22/22 單元測試、JS 語法檢查與即時伺服器 HTTP 端對端測試全數通過。
- **引擎 Bug 修復：`strangle_slam` 抓取命中導致整場中止（2026-12-12）**：
  1. **症狀**：`strangle_slam`（破防重摔）第 2 段抓到目標時拋出 `TypeError: _apply_damage() got an unexpected keyword argument 'ignore_defense'`，整場對局中止（約每 24 場出現 1 次）。
  2. **原因與修正**：`engine/simulation.py` 抓取分支誤寫為 `ignore_defense=True`，函式參數實為 `ignores_defense`；已更正為 `ignores_defense=True`（破防傷害正常生效）。
  3. **發現來源**：「不同次要獎勵目標」Bot 實驗中，`bot/goal-control` 分支的 Sonnet 在 bench 時發現並以「永不裝備 strangle_slam」繞過；修正後各 bot 可恢復使用此必殺。
  4. **驗證**：新增回歸測試 `tests/test_engine.py::test_strangle_slam_grab_does_not_crash`（修正前重現 TypeError、修正後通過），全套 29/29 單元測試通過。
- **對戰人數可調整（2～10 人，預設 6 人）（2026-12-12）**：
  1. **機器人池（`arena/bot_registry.py`）**：`MatchBotConfig` 新增 `num_fighters`（夾在 2～10），`PRESET / RANDOM / CUSTOM` 三種抽籤皆依人數產生陣容；預設陣容 7～10 席依序補上 Neon、Hydrogen、Sonnet、SimpleTactical。
  2. **伺服器（`server.py`）**：`/api/reset` 可帶 `num_fighters`，陣容人數與設定不符時自動重抽；引擎原本即依人數於外圈平均配置出生點。
  3. **網頁（`web/index.html`、`web/art_engine.js`）**：機器人設定新增「人數」欄位，即時增減席位卡片（保留已選擇的席位），按「套用設定」後生效；角色與小地圖配色由 6 色擴充為 10 色。
  4. **賽制與文件**：`workspace/local_bench.py` 新增 `--players`；名次分維持 10/6/4/2/1，第 6 名以後 0 分；`workspace/RULES.md`、`workspace/prompt.md` 同步說明人數可調、Bot 勿假設固定 5 名對手。
  5. **驗證**：新增人數夾限與 10 人模擬測試，全套單元測試通過；實跑 10 人沙盒對局（COMPACT／STANDARD 各 1 場）無超時與失格；以獨立測試伺服器驗證網頁可開出 10 人局。
