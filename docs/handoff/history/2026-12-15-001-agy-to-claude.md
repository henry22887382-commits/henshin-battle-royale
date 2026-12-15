---
handoff_id: "001"
timestamp: "2026-12-15T13:50:00+08:00"
from_agent: "antigravity"
to_agent: "claude"
branch: "main"
head_commit: "3ad6f5a"
working_tree: "僅新增交接文件與 CLAUDE.md（尚未 commit；既有追蹤檔案皆已推送至 origin/main）"
server_status: "stopped（目前無本機背景 server.py 執行中）"
sdk_protocol: "v2.1.0"
---

# 交接紀錄 #001：Antigravity → Claude

## 1. 本次交接摘要與鎖定決策

- **交接原因**：Antigravity (AGY) 額度偏低，在額度重置前交棒由 **Claude** 擔任主力開發；AGY 保留剩餘額度配合 CLI 子代理與跨模型協作。
- **已與 Henry 對齊鎖定、但「尚未動工」的未來方案（務必等 Henry 搶到主機並明確下指令後再開始）**：
  - **目標主機**：**Oracle Cloud Always Free ARM（`VM.Standard.A1.Flex`，2 OCPU / 12 GB RAM / Ubuntu 24.04 / 預設 50 GB 磁碟，目前排隊搶位中）**。
  - **固定公開入口（\$0、不買網域、不走網域申請、不綁其他網域）**：直接用 Oracle 保留靜態 Public IP 搭配開源 Wildcard DNS **`sslip.io`**（例：`https://play.<ip>.sslip.io`），由 **Caddy** 自動簽發 Let's Encrypt HTTPS 憑證。
  - **開源安全防護藍圖**：
    - **第 1–3 層完整防護**：Caddy 自動 HTTPS + Security Headers + Rate Limit；Oracle VCN 安全清單 ＋ UFW / `iptables` 僅開放 `80 / 443`、SSH 僅限金鑰登入；開源 **CrowdSec + Firewall Bouncer**；[server.py](file:///d:/Henry/Documents/變身大亂鬥/server.py) 補單一 IP 建房數量上限；Docker 容器改非 root 並加上資源與日誌上限（`max-size: 10m`、`max-file: 3`）。
    - **第 4 層盡可能防護**：Oracle 內建免費 L3/L4 DDoS 防護 ＋ Linux `sysctl`（`tcp_syncookies`）與 `connlimit` 限制單 IP 同時連線數。
  - **2C 主機微調項目（上線時再調）**：將 `MAX_ROOMS` 預設建議調整為 `16`（目前為 `32`），避免 2 OCPU 被同時滿載的模擬迴圈壓垮。

---

## 2. 近期已完成變更（`a29f514..3ad6f5a`，皆已推送至 `origin/main`）

1. **`c75c6e2` — 樓梯屋頂碰撞、3D 視線、不可選中機制與 `mole_claws`**：
   - `engine/simulation.py`：透過 `ramp_bridge_elev` 修正爬樓梯銜接屋頂／高台碰撞；更新 `_line_blocked_by_obstacle` 視線高度判定與 `fog_of_war["elev"]`；加入 `untargetable_ticks` 不可選中保護（投射物、近戰／AoE、狀態套用、自動鎖定、地形效果皆略過）。
   - `engine/skills/armors.py`、`engine/pools.py`：實作 `mole_claws`（0 格消耗、`special_cooldown=140`、36-tick 潛地與 `untargetable_ticks=36`）。
   - `engine/skills/finishers.py`：`fantasy_drop` / `true_final_fantasy_drop` 在 Stage 1 起跳至 Stage 2 俯衝落地（`DROP_SLAM`）前皆保持不可選中；`sacred_dance` 補齊元素繼承（`inherits_fighter_element=True`）、武器/裝甲 `atk_bonus` 加成與 13-tick 不可選中。
   - `web/art/vfx/dispatcher.js`：修正 `handleWarningRing` 缺少 `wy` 參數導致的 `THREE.Material color undefined` 錯誤。

2. **`dae3a2a` — 統一 `GlideState` 與 3D 滑行骨架動畫、Draft 重抽修復**：
   - `engine/models.py`、`engine/simulation.py`：抽象出統一 `GlideState`（`_start_glide`、`_tick_glide`、`_end_glide`，含 `glide_style` / `glide_color`、滑行期間暫停冷卻與低矮障礙自動越過）。
   - `engine/skills/{armors,finishers,powers}.py`：讓 `mole_claws`（`BURROW`）、`tidal_surf`（`SURF`）、`permafrost_spin`（`SPIN`）、`water_dragon`（`SURF`, `active_instant=True`）、`absolute_iron`（`CHARGE`, `active_instant=True`）統一走 `GlideState`（除 `mole_claws` 外不附帶不可選中）。
   - `web/art/animator.js`、`web/art/models.js`、`web/index.html`：新增 `GLIDE_POSE_HANDLERS` 與不可選中半透明視覺回饋；修復 Draft 重抽按鈕 UI 同步問題與 `1/2/3`、`R` 快捷鍵。

3. **`3838cbc` — `CasualBot`、模組化鏡頭、Neo-Tactical 大廳、5 步教學與房號 WebRTC P2P**：
   - `bots/sample_bots.py`、`arena/bot_registry.py`：新增 `CasualBot`（`builtin:casual`，較低操作頻率與瞄準抖動），並更新 `preset_roster()` 為友善預設陣容。
   - `web/art/camera_controller.js`：獨立出 `CameraController`（2.5m deadzone 雙重阻尼、高度／滑行／大招縮放、`Y` 鎖定切換、`C` 回正、觀戰自動導播與點擊切換焦點）。
   - `web/index.html`、`web/p2p_room.js`：重做遊戲外大廳 UI、5 步互動教學 `#tutorial-banner`、ESC 選單、戰後結算面板、雙語／精簡玩家 HUD、以及房號 WebRTC DataChannel P2P 多人（配合後端 `set_human_controls` 支援多真人同時操控）。

4. **`3ad6f5a` — 多房間隔離 `RoomManager`、雲端房備援與 Oracle ARM 部署包**：
   - `server.py`：實作 `RoomManager`（多房間隔離、`SHARED_REGISTRY`、`MAX_ROOMS=32`、`ROOM_IDLE_TTL_S=600`、依 `?room=` / `X-Room-Id` 分流、`SimulationController.close()`、`/healthz`、`HOST`/`PORT` 環境變數、`/api/state?viewer_id=`、`/api/multi_human`、`/api/p2p/{create,join,signal,poll}`）。
   - `web/index.html`、`web/p2p_room.js`：每個瀏覽器分頁以 `sessionStorage` 維護獨立 `activeRoomId`，自動注入 `fetch` 標頭，並提供 WebRTC 連不上時的雲端房間自動備援。
   - 新增容器化與上線檔案：`Dockerfile`、`.dockerignore`、`Caddyfile`、`docker-compose.yml`、`deploy/oracle-arm-setup.md`。

---

## 3. 已知環境與關鍵檔案地圖

- **Git 狀態**：
  - `HEAD`：`3ad6f5a`，分支 `main`，與 `origin/main` 同步。
  - 在建立本交接文件前 working tree 完全乾淨；目前僅新增 `CLAUDE.md` 與 `docs/handoff/` 相關文件（依規範未自動 commit/push）。
- **關鍵路徑一覽**：
  - 核心引擎：`engine/simulation.py`、`engine/models.py`、`engine/pools.py`、`engine/world_objects.py`、`engine/skills/{armors,finishers,powers}.py`
  - 伺服器與部署：`server.py`、`Dockerfile`、`docker-compose.yml`、`Caddyfile`、`deploy/oracle-arm-setup.md`
  - 前端與 3D 美術（`web/` 共 17 檔、合計約 1.12 MB，壓縮後約 300 KB）：
    `web/index.html`、`web/p2p_room.js`、`web/art/{engine,models,animator,camera_controller,map_builder,props,voxel_core}.js`、`web/art/vfx/dispatcher.js`
  - Bot 與競技場：`bots/sample_bots.py`、`arena/bot_registry.py`、`arena/build_sdk.py`
  - 測試：`tests/test_vertical_combat.py`、`tests/test_action_replay.py`、`tests/test_engine.py`、`tests/test_arena_sandbox.py`、`tests/test_bot_registry_and_protocol.py`

---

## 4. 關鍵架構不變量與踩坑提醒

1. **日誌寫入保護（極重要）**：
   - Henry 明確擔心背景程序高頻寫入大檔傷害本機 SSD。
   - [server.py](file:///d:/Henry/Documents/變身大亂鬥/server.py#L420-L421) 的 `log_message()` 已刻意關閉（直接 `return`），**切勿隨意打開每請求 HTTP log**；本機測試完應停止伺服器，不要掛背景 `server.py` 過夜。
2. **空中冷卻暫停規則**：
   - `FLY`、`JUMP` 與 `GlideState` 期間技能冷卻暫停是核心平衡設計，不可在未詢問下改回空中自動跑冷卻。
3. **前端快取破除與版本號**：
   - [web/index.html](file:///d:/Henry/Documents/變身大亂鬥/web/index.html) 透過 query string（如 `?v=12`、`?v=13`）載入各模組 JS；改動前端模組時務必同步遞增對應版本號。
4. **SDK 同步紀律**：
   - 任何涉及 `engine/` 池子、技能欄位或動作協議的改動，完成後必跑 `python arena\build_sdk.py --sync-competitors`（目前為 `Protocol v2.1.0`）。
5. **Windows PowerShell 與 Git 鎖定注意**：
   - 本機為 Windows PowerShell 5.1（不支援 `&&`/`||`）。

---

## 5. 驗證指令與最近通過結果

最近一次在 `3ad6f5a` 上實跑並全數通過的驗證（本次僅新增交接 Markdown 文件，未修改程式）：
- `python -m tests.test_vertical_combat` → 通過（含 `test_casual_bot_registry_and_multi_human_controls` 與 `test_multi_room_isolation`）
- `python -m tests.test_action_replay` → exit 0
- `python -m py_compile server.py bots\sample_bots.py arena\bot_registry.py engine\simulation.py` → exit 0
- `node --check web\art\camera_controller.js` / `web\p2p_room.js` / `web\art\animator.js` / `web\art\models.js` / `web\art\vfx\dispatcher.js` → 全部 exit 0

---

## 6. 待辦優先佇列（Next Priorities）

> 注意：以下全部須等 Henry 下指令後再執行，勿搶跑。

- **P0（等待 Oracle 2C/12GB ARM 主機搶到並下指令後啟動）**：
  - 強化與擴充免費開源上線配置：
    - 入口改為支援 `sslip.io` 預設／範例流程（免申請新網域、免接現有網域）。
    - [Caddyfile](file:///d:/Henry/Documents/變身大亂鬥/Caddyfile) 補齊安全標頭、靜態資源 `Cache-Control` 與請求限流。
    - [docker-compose.yml](file:///d:/Henry/Documents/變身大亂鬥/docker-compose.yml) 加上 `logging` 輪替（`max-size: 10m`、`max-file: 3`）、2C 建議 `MAX_ROOMS=16`、容器資源限制與非 root 執行。
    - 主機上線腳本／指南補齊 **CrowdSec + Firewall Bouncer**、UFW / `iptables`（只開 80/443 + SSH 金鑰）、與 `sysctl` SYN cookies / `connlimit`。
    - [server.py](file:///d:/Henry/Documents/變身大亂鬥/server.py) 補單一 IP 建房數量／頻率上限，防腳本刷滿房間。
- **P1（網頁遊戲規模化核心，等 Henry 指示）**：
  - 將前後端狀態同步從高頻 HTTP 輪詢升級為 **WebSocket** 長連線推播（目標將 2C/12GB 同時在線人數從約 20–50 人提升至 50–150 人）。
- **P2（公開遊玩與留存層，等 Henry 指示）**：
  - 公開大廳房間列表 ＋ 快速配對（倒數 10–15 秒自動補 `CasualBot`）＋ 30 秒斷線重連。
  - 免註冊遊客識別碼（`localStorage`）＋ 本機 SQLite 戰績／排行榜。

---

## 7. 給接手方（Claude）的協作提醒

- 進行開發或除錯期間，若需要 Antigravity 協助（例如獨立跑測試驗證、對照重播、平行審查特定模組），可依 [PROTOCOL.md](file:///d:/Henry/Documents/變身大亂鬥/docs/handoff/PROTOCOL.md) 第 6 節格式產出精簡任務簡報讓我處理，節省雙方額度。
- 若要把階段成果交回給 Antigravity，請更新 `docs/handoff/LATEST.md` 並在 `docs/handoff/history/` 留下對應遞增編號快照。
