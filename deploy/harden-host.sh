#!/usr/bin/env bash
# 《變身大亂鬥》Oracle ARM（Ubuntu 24.04）主機防護設定，可重複執行。
# 用法：sudo bash deploy/harden-host.sh
set -euo pipefail

CONN_LIMIT="${CONN_LIMIT:-100}"   # 單一 IP 同時連線上限

log() { printf '\n==> %s\n' "$*"; }
die() { printf '錯誤：%s\n' "$*" >&2; exit 1; }

[[ $EUID -eq 0 ]] || die "請用 sudo 執行"
[[ "$CONN_LIMIT" =~ ^[0-9]+$ ]] || die "CONN_LIMIT 必須是數字"
command -v docker >/dev/null || die "請先照上線指南安裝 Docker"

# --- 1. SSH 僅限金鑰 ---
log "SSH 改為僅限金鑰登入"
login_user="${SUDO_USER:-ubuntu}"
[[ "$login_user" != root ]] || die "請用一般帳號（例如 ubuntu）加 sudo 執行；本腳本會禁止 root 登入"
login_home="$(getent passwd "$login_user" | cut -d: -f6)"
if [[ -z "$login_home" || ! -s "$login_home/.ssh/authorized_keys" ]]; then
  die "$login_user 沒有 authorized_keys，停用密碼登入會把你鎖在外面，已中止"
fi
# sshd 以先讀到的設定為準，00- 開頭才會蓋過 cloud-init 的設定
cat >/etc/ssh/sshd_config.d/00-henshin.conf <<'EOF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
PubkeyAuthentication yes
EOF
if ! sshd -t; then
  rm -f /etc/ssh/sshd_config.d/00-henshin.conf
  die "sshd 設定檢查失敗，已還原"
fi
systemctl reload ssh 2>/dev/null || systemctl restart ssh

# --- 2. 核心網路參數 ---
log "套用 sysctl"
cat >/etc/sysctl.d/90-henshin.conf <<'EOF'
net.ipv4.tcp_syncookies = 1
net.ipv4.tcp_max_syn_backlog = 8192
net.core.somaxconn = 4096
net.ipv4.tcp_synack_retries = 3
net.ipv4.conf.all.accept_redirects = 0
net.ipv4.conf.all.send_redirects = 0
EOF
sysctl -q -p /etc/sysctl.d/90-henshin.conf

# --- 3. 單一 IP 同時連線數 ---
# Docker 發布的埠走 FORWARD，不經過 INPUT（UFW 也管不到），所以規則要掛在 DOCKER-USER。
# 封包到這裡已完成 DNAT，因此用 --ctorigdstport 比對原始目的埠。
log "安裝連線數限制（每 IP ${CONN_LIMIT} 條）"
cat >/usr/local/sbin/henshin-connlimit <<EOF
#!/usr/bin/env bash
set -euo pipefail
iptables -w -N DOCKER-USER 2>/dev/null || true
iptables -w -N HENSHIN-EDGE 2>/dev/null || iptables -w -F HENSHIN-EDGE
for port in 80 443; do
  iptables -w -A HENSHIN-EDGE -p tcp -m conntrack --ctstate NEW --ctdir ORIGINAL --ctorigdstport "\$port" \\
    -m connlimit --connlimit-above ${CONN_LIMIT} --connlimit-mask 32 -j REJECT --reject-with tcp-reset
done
iptables -w -C DOCKER-USER -j HENSHIN-EDGE 2>/dev/null || iptables -w -I DOCKER-USER 1 -j HENSHIN-EDGE
EOF
chmod 755 /usr/local/sbin/henshin-connlimit
cat >/etc/systemd/system/henshin-connlimit.service <<'EOF'
[Unit]
Description=Per-IP connection limit for Henshin arena
After=docker.service
Requires=docker.service
PartOf=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/sbin/henshin-connlimit

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable henshin-connlimit.service
systemctl restart henshin-connlimit.service

# --- 4. CrowdSec + Firewall Bouncer ---
log "安裝 CrowdSec"
install -d -m 755 /var/log/henshin-caddy
# CrowdSec 啟動時若檔案不存在就不會監看，所以先建好空檔，等 Caddy 啟動後寫入
[[ -e /var/log/henshin-caddy/access.log ]] || install -m 600 /dev/null /var/log/henshin-caddy/access.log
if ! command -v cscli >/dev/null; then
  repo_script="$(mktemp)"
  curl -fsSL https://install.crowdsec.net -o "$repo_script"
  bash "$repo_script"
  rm -f "$repo_script"
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y crowdsec
fi
DEBIAN_FRONTEND=noninteractive apt-get install -y crowdsec-firewall-bouncer-iptables
cscli hub update
cscli collections install crowdsecurity/linux crowdsecurity/sshd crowdsecurity/caddy

install -d /etc/crowdsec/acquis.d
cat >/etc/crowdsec/acquis.d/henshin-caddy.yaml <<'EOF'
filenames:
  - /var/log/henshin-caddy/access.log
labels:
  type: caddy
EOF

# bouncer 預設只封 INPUT，要加上 DOCKER-USER 才擋得到容器流量
bouncer_cfg=/etc/crowdsec/bouncers/crowdsec-firewall-bouncer.yaml
sed -i -E 's/^([[:space:]]*)#[[:space:]]*-[[:space:]]*DOCKER-USER[[:space:]]*$/  - DOCKER-USER/' "$bouncer_cfg"
grep -Eq '^[[:space:]]*-[[:space:]]*DOCKER-USER' "$bouncer_cfg" \
  || die "請手動在 $bouncer_cfg 的 iptables_chains 加入 DOCKER-USER，再重跑本腳本"
systemctl enable crowdsec crowdsec-firewall-bouncer
systemctl restart crowdsec
systemctl restart crowdsec-firewall-bouncer

# --- 5. 檢查 ---
log "檢查結果"
crowdsec_ok=0
for _ in {1..15}; do
  if iptables -w -S DOCKER-USER | grep -iq crowdsec; then crowdsec_ok=1; break; fi
  sleep 1
done
iptables -w -S DOCKER-USER
[[ $crowdsec_ok -eq 1 ]] || die "DOCKER-USER 裡沒有 CrowdSec 規則，容器流量沒有受到保護，請檢查 $bouncer_cfg 的 iptables_chains"
iptables -w -S HENSHIN-EDGE
cscli bouncers list
if ! iptables -w -S INPUT | grep -Eq -- '(-P INPUT DROP|-j (REJECT|DROP))'; then
  printf '\n警告：INPUT 鏈沒有預設拒絕規則。Oracle 映像原本應該有，請檢查 /etc/iptables/rules.v4。\n' >&2
fi
printf '\n完成。請先別關掉這個視窗，另開一個 SSH 連線確認金鑰登入正常。\n'
