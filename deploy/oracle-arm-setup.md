# 《變身大亂鬥》Oracle Cloud Always Free ARM 零成本上線指南

這份指南協助你用 **Oracle Cloud Always Free ARM（4C / 24GB RAM，\$0/月永久免費）** 搭配你現有的網域，5 分鐘把遊戲公開上線（自動申請免費 HTTPS 憑證、多人多房間隔離、支援 WebRTC P2P + 雲端房號自動備援）。

---

## 1. 建立免費 Oracle ARM 主機
1. 登入 Oracle Cloud → **Compute → Instances → Create Instance**
2. **Image**：選 **Ubuntu 22.04 Minimal aarch64（ARM）**（或 24.04 ARM）
3. **Shape**：`VM.Standard.A1.Flex`（Always Free Eligible，選 2–4 OCPU、12–24 GB RAM）
4. 下載 SSH 私鑰（`.key`），建立後記下主機 **Public IP**。

---

## 2. 開放防火牆 80 / 443 埠
> **注意**：Oracle Cloud 有兩層防火牆，兩個都要開！

1. **雲端 VCN 安全清單**：
   - 在 Instance 頁面點進 **Subnet → Default Security List → Add Ingress Rules**
   - 新增兩條規則（Source CIDR 皆填 `0.0.0.0/0`、Protocol 選 TCP）：
     - Destination Port Range: `80`
     - Destination Port Range: `443`
2. **Ubuntu 本機防火牆**（SSH 連線進主機後執行）：
   ```bash
   sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
   sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
   sudo netfilter-persistent save
   ```

---

## 3. 設定網域 DNS
到你的網域商（如 Cloudflare、Namecheap、GoDaddy）新增一筆 **A 紀錄**：
- **Name**：`play`（或其他子網域，如 `arena`）
- **Content / IPv4**：填剛記下的 Oracle 主機 Public IP
- *(若使用 Cloudflare，建議一開始 Proxy 選灰色 DNS only，讓 Caddy 自動拿 Let's Encrypt 憑證；若開橙雲 Proxied，Cloudflare SSL 模式請設 **Full (Strict)**)*

---

## 4. 安裝 Docker 並一鍵啟動
SSH 進入 Oracle ARM 主機後執行：

```bash
# 安裝 Docker 與 Docker Compose
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER
newgrp docker

# 下載專案
git clone https://github.com/henry22887382-commits/henshin-battle-royale.git
cd henshin-battle-royale

# 指定你的網域並背景啟動（將 play.你的網域.com 換成實際網址）
GAME_DOMAIN=play.你的網域.com docker compose up -d --build
```

---

## 5. 檢查是否上線
- 開啟瀏覽器訪問 `https://play.你的網域.com`
- 健康檢查：`curl https://play.你的網域.com/healthz` 會回傳 `{"ok":true,"rooms":1,"max_rooms":32}`
- 之後每次更新程式碼，在主機裡執行以下兩行即可零停機更新：
  ```bash
  git pull && GAME_DOMAIN=play.你的網域.com docker compose up -d --build
  ```
