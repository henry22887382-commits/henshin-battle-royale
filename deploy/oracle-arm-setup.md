# 《變身大亂鬥》Oracle Cloud Always Free ARM 零成本上線指南

使用 **Oracle Cloud Always Free ARM（2 OCPU / 12 GB RAM）**，搭配免申請的 `sslip.io` 網址與 Caddy 自動 HTTPS。不需要買網域。

流量路徑：玩家 → Oracle 安全清單 → 主機 iptables（CrowdSec 黑名單、每 IP 連線數）→ Caddy（HTTPS、限流、安全標頭）→ 遊戲容器（非 root、唯讀檔案系統）

---

## 1. 建立主機

1. Oracle Cloud → **Compute → Instances → Create Instance**
2. **Image**：Ubuntu 24.04（aarch64）
3. **Shape**：`VM.Standard.A1.Flex`，2 OCPU、12 GB RAM，磁碟維持預設 50 GB
4. 下載 SSH 私鑰並妥善保存。這是唯一的登入方式。

## 2. 把 Public IP 換成保留 IP

預設的臨時 IP 會在主機終止時釋放，網址也會跟著失效。

在主機的 VNIC → IPv4 Addresses 編輯 Public IP，改用 **Reserved Public IP**，並記下這個 IP。

## 3. 設定 Oracle 安全清單

在 **Subnet → Default Security List → Ingress Rules** 設定：

| 協定 | 埠 | 來源 | 用途 |
|---|---|---|---|
| TCP | 80 | `0.0.0.0/0` | 申請憑證、轉址到 HTTPS |
| TCP | 443 | `0.0.0.0/0` | 遊戲 |
| TCP | 22 | 你的固定 IP，沒有的話才用 `0.0.0.0/0` | SSH |

其他 TCP/UDP 埠不要開。

> 主機內不要安裝或啟用 UFW。Oracle 映像自帶的 iptables 規則含有開機磁碟所需的項目，UFW 可能與它衝突；而且 Docker 發布的埠本來就不經過 UFW。80/443 由 Docker 自動開通，不必另外加 INPUT 規則。

## 4. 安裝 Docker 並下載專案

```bash
curl -fsSL https://get.docker.com | sudo sh
git clone https://github.com/henry22887382-commits/henshin-battle-royale.git
cd henshin-battle-royale
cp .env.example .env
nano .env
```

把 `.env` 裡的 `203.0.113.10` 換成你的保留 IP，例如 `GAME_DOMAIN=play.1.2.3.4.sslip.io`。

## 5. 套用主機防護

```bash
sudo bash deploy/harden-host.sh
```

腳本會設定 SSH 僅限金鑰、SYN cookies、每 IP 連線上限（預設 100），以及 CrowdSec 與 Firewall Bouncer。可以重複執行。

**跑完先不要關視窗**，另開一個 SSH 連線確認還能登入。

## 6. 啟動

```bash
sudo docker compose up -d --build
```

第一次會編譯含限流外掛的 Caddy，需要等幾分鐘。

## 7. 檢查

```bash
# 應回傳 {"ok":true,"rooms":1,"max_rooms":16}
curl https://play.1.2.3.4.sslip.io/healthz

# 應為 403：公開模式關閉了上傳 Bot
curl -s -o /dev/null -w '%{http_code}\n' -X POST -d '{}' https://play.1.2.3.4.sslip.io/api/bots/upload

# 應看到安全標頭
curl -sI https://play.1.2.3.4.sslip.io/

# 應顯示 firewall bouncer，以及 access.log 有被讀取
sudo cscli bouncers list
sudo cscli metrics
```

再用瀏覽器實際開一局，並開啟開發者工具的 Console，確認沒有 Content-Security-Policy 錯誤。

## 8. 更新版本

```bash
git pull
sudo docker compose up -d --build
```

更新時遊戲容器會重啟，**進行中的對局會消失**，請挑沒人玩的時候更新。

---

## 調整與排錯

| 狀況 | 處理 |
|---|---|
| 玩家看到「同一個網路最多同時開 3 間房」 | 在 `.env` 調高 `MAX_ROOMS_PER_IP`，再執行 `sudo docker compose up -d`。房間閒置 10 分鐘會自動釋放 |
| 憑證申請失敗 | 看 `sudo docker compose logs caddy`。先確認 80 埠可連、`GAME_DOMAIN` 的 IP 正確；`sslip.io` 是共用網域，也可能碰到憑證簽發的頻率限制，等 Caddy 自動重試 |
| 玩家被 CrowdSec 誤封 | `sudo cscli decisions list` 查詢，`sudo cscli decisions delete --ip <IP>` 解除 |
| 多人共用 IP 時連線被拒 | `sudo CONN_LIMIT=200 bash deploy/harden-host.sh` |
| 需要新增 Bot | 公開伺服器不能上傳。把 Bot 放進 repo 的 `competitors/<名稱>/submission/bot.py`，再更新版本 |

Always Free 主機長期閒置時，Oracle 可能會回收，請留意帳號信箱的通知。
