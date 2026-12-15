---
handoff_id: "002"
timestamp: "2026-12-15T16:10:00+08:00"
from_agent: "claude"
to_agent: "antigravity"
branch: "main"
head_commit: "本檔所在的 commit（見 git log）"
working_tree: "clean：P0、P1a、P1b 與多人直連修正已一起 commit 並 push"
server_status: "stopped"
sdk_protocol: "v2.1.0"
---

# 交接紀錄 #002：P0 上線防護、WebSocket 推送與多人直連（只部署在測試機）

## 1. 本次交接摘要與鎖定決策

- Henry 同意先寫好 P0 設定檔，再做 P1。目前只部署在限制來源 IP 的 GCP 測試機，**尚未公開上線**；Oracle 主機到位後再換過去。
- Henry 已試玩單人與多人，訪客卡頓修正後確認順暢。
- Apex bot 暫停。強度分級已足夠：弱 `builtin:casual`、中為內建標準 Bot、強為 `competitors/general_apex/submission/bot.py`。不做中弱版 Apex。
- 單一 IP 房間上限預設 3，環境變數 `MAX_ROOMS_PER_IP`。
- 主機防火牆用 iptables，不用 UFW：Docker 發布的埠不經過 UFW，且 UFW 可能與 Oracle 映像自帶規則衝突。

## 2. 近期已完成變更

- `f6ad091`：`CLAUDE.md` 與 `docs/handoff/`。
- 本次 commit：
  - `server.py`：單一 IP 房間上限（超過回 429）、`TRUST_PROXY_HEADERS`、`PUBLIC_MODE`。
  - `PUBLIC_MODE=1` 時封鎖 `/api/bots/upload`、`fetch`、`rescan`、`delete` 與 `/api/protocol/regenerate`，因為上傳與抓取會執行外來 Python。本機預設關閉，行為不變。
  - `web/index.html`：狀態請求失敗時顯示原因，並改為 2.5 秒後重試。
  - `Caddyfile`、`deploy/caddy.Dockerfile`：安全標頭、限流、請求大小上限、存取日誌。
  - `Dockerfile`、`docker-compose.yml`、`.dockerignore`、`.env.example`：非 root、唯讀檔案系統、資源與日誌上限、`MAX_ROOMS=16`。
  - `deploy/harden-host.sh`：SSH 僅限金鑰、sysctl、每 IP 連線數、CrowdSec 與 bouncer。
  - `deploy/oracle-arm-setup.md`：改為 sslip.io 流程。
  - `.gitattributes`、`.gitignore`、`tests/test_public_deploy.py`。
  - **P1a**：`/api/state` 的 `obstacles` 只在變動時傳。客戶端帶 `?obs_key=`，與伺服器相同就省略，由新檔 `web/state_client.js` 補回；不帶鍵仍回完整狀態。測試在 `tests/test_state_delta.py`。

  - **P1b**：新增 `/api/ws`（`arena/websocket.py`，純標準函式庫），推送狀態並接收操作；前端優先用推送，失敗或分頁在背景時用 HTTP 輪詢。其餘操作（選秀、重開、暫停等）仍走 HTTP。測試在 `tests/test_websocket.py`。
  - **移除 WebRTC 轉送**：Henry 試玩回報訪客嚴重卡頓。原因是訪客畫面由房主轉送（每份約 60–80 KB 未壓縮、不補傳），最佳情況也只有每秒 8.8 次。現在 `web/p2p_room.js` 只管房號與席位，訪客帶 `viewer_id` 直接連 `/api/ws`，實測每秒 20 次。`/api/p2p/signal` 已無前端使用，尚未移除。
  - 房主重開一局會重新登記好友席位；好友暱稱改以純文字顯示（原本可注入 HTML）。

## 3. 已知環境與關鍵檔案地圖

- 部署入口是 `deploy/oracle-arm-setup.md`，主機設定值放 `.env`（不進 git）。
- 本機沒有 Caddy。**不要使用 WSL `Ubuntu-24.04` 的 Docker**：那是 Henry 另一個專案的環境，啟動 Docker 會自動帶起它的 5 個容器。

## 4. 關鍵架構不變量與踩坑提醒

- `TRUST_PROXY_HEADERS` 只能在 8765 不對外時開啟，否則 IP 可以偽造。
- 加入既有房間不受 IP 上限影響；`default` 房與本機 127.0.0.1 不計數。
- 靜態檔的 `Cache-Control` 由 `server.py` 決定，不在 Caddyfile。
- 任何會影響 `/api/state` 內容的改動，都要在持有 `ctrl.lock` 時呼叫 `invalidate_state_cache()`；它同時清快取並喚醒推送，漏掉的話畫面不會更新。
- 狀態帶有 `srv`（房間實例）與 `rev`（版本），前端靠它們判斷輪詢與推送誰比較新，不要移除。
- 每人的操作佇列只有 4 格（`simulation.py`），所以前端走 WebSocket 時持續動作約每秒 20 次，單次按鍵仍立即送。
- 改 `web/*.js` 後即使只是測試機也要升 `?v=N`：`PUBLIC_MODE` 下瀏覽器會快取 1 天。
- 前端讀狀態一律用 `window.__fetchArenaState()`，不要直接 `fetch("/api/state?obs_key=…")`，否則會缺 `obstacles`。
- 改動障礙物（增刪、血量）時必須遞增 `sim._obs_version`，否則客戶端會一直用舊地圖。
- 新增會執行程式或寫檔的端點時，要同步加入 `PUBLIC_BLOCKED_ROUTES` 與 Caddyfile 的 `@admin`。

## 5. 驗證指令與最近通過結果

- 通過：`python -m tests.test_public_deploy`、`test_vertical_combat`、`test_action_replay`、`test_bot_registry_and_protocol`、`test_arena_sandbox`、`test_state_delta`、`test_websocket`。
- **未通過**：`test_engine` 23 項中 4 項失敗（`power_armor_finisher_wiring`、`starter_gear_rooftop_landing_and_monster_ai`、`two_stage_finishers_and_recalibrated_ranges`、`z_layer_evasion_and_element_reactions`）。`engine/`、`bots/` 與該測試都和 `f6ad091` 相同，並非 P0／P1a 造成；原因未查。
- 通過：`bash -n deploy/harden-host.sh`、`docker compose config`、`index.html` 行內 JS 的 `node --check`。
- GPT（CGU）審查過一輪，5 點中採納 4 點。
- **GCP 測試機實測（2026-12-15，`t2a-standard-2` ARM 2 vCPU / 8 GB，新加坡，Ubuntu 24.04）**：兩個映像建置成功、Caddyfile 驗證通過、容器 healthy、唯讀檔案系統與非 root 生效、管理端點皆 403、第 4 間房回 429、瀏覽器單人局可玩且無 CSP 錯誤。
- 實測修正：`harden-host.sh` 原本先啟動 CrowdSec，此時 `access.log` 還不存在，CrowdSec 就不會監看。已改為先建空檔，重跑後 5 筆全部解析。
- 容量（每房 1 人，經 Caddy）：8 房 CPU 76%、19.8 tick/s；12 房 98%、約 19.2 tick/s；16 房 99%、約 17 tick/s。遊戲伺服器是單一 Python 行程，只用得到約 1 核，所以 `MAX_ROOMS=16` 偏高；P1a 後建議 12（**尚未改，待 Henry 決定**）。
- **P1a 後重測**：8 房 59%、19.9 tick/s；12 房 88%、約 19.5 tick/s、p95 約 50 ms；15 房 97%、約 19.1 tick/s、p95 約 100 ms。瀏覽器實測單份 gzip 由 6.8 KB 降到 3.1 KB，換局後補回的障礙物與伺服器一致。
- **P1b 實測**：台灣瀏覽器每秒更新由約 6 次提高到 18–20 次，按下移動鍵到畫面移動約 125–190 ms（延遲本身約 77 ms）。負載測試每位玩家約 27 KB/s（約 0.1 GB/小時）。1／8／12／15 房 CPU 為 7%／56%／76%／96%，皆維持 19.6 tick/s 以上。一間房 6 個真人約 18% CPU，4 間滿房 73%、仍有約 20 tick/s。已測暫停、重播、選秀重抽、換房、禁用 WebSocket、伺服器重啟。
- 兩階段都經 GPT（CGU）審查；P1b 的版本排序、逾時與 ping 限流是依審查修正。未採納：換局瞬間舊操作可能進入新局（HTTP 原本就如此，最多一個操作）、不支援分段訊息。
- **沒有驗證**：Let's Encrypt 正式憑證（測試機的 80/443 只開放 Henry 的網段）、CrowdSec 實際封鎖、不同網路的多人同玩（只用同一台電腦兩個分頁測過）、Oracle 主機本身。

## 6. 待辦優先佇列

1. Oracle 主機到位後照指南部署，並驗證正式憑證；映像與設定已在 GCP ARM 測試機上驗證過。
2. 查 `test_engine` 的 4 項失敗：`5e077fb`（1 項）、`5e11677`（1 項）、`a29f514`（2 項）之後才開始失敗，可能是測試過時，尚未查證。
3. Oracle 主機到位後，等 Henry 指示再部署。

## 7. 給接手方的特別提醒

- 沒有 Henry 指示，不要 commit、push 或部署。
