// ============================================================================
// web/p2p_room.js — 零伺服器房間號 WebRTC P2P 多人連線模組 (Host / Guest DataChannel)
// ============================================================================
(function (global) {
  "use strict";

  const RTC_CFG = {
    iceServers: [
      { urls: "stun:stun.l.google.com:19302" },
      { urls: "stun:stun1.l.google.com:19302" },
    ],
  };

  class P2PRoomController {
    constructor(opts = {}) {
      this.signalingBase = opts.signalingBase || "";
      this.onStatus = typeof opts.onStatus === "function" ? opts.onStatus : () => {};
      this.onPeers = typeof opts.onPeers === "function" ? opts.onPeers : () => {};
      this.onGuestState = typeof opts.onGuestState === "function" ? opts.onGuestState : () => {};

      this.role = ""; // "" | "host" | "guest"
      this.code = "";
      this.peerId = "";
      this.fighterId = "";
      this.peers = [];
      this.connections = new Map(); // remotePeerId -> { pc, dc, fighterId, pendingIce }
      this.guestDc = null;
      this.guestPc = null;
      this.guestPendingIce = [];
      this._pollTimer = null;
      this._broadcastTimer = null;
      this._broadcastBusy = false;
    }

    isHostActive() {
      return this.role === "host" && Boolean(this.code);
    }

    isGuestConnected() {
      return this.role === "guest" && Boolean(this.guestDc && this.guestDc.readyState === "open");
    }

    getHumanFighterIds() {
      const ids = new Set(["f_1"]);
      for (const p of this.peers) {
        if (p && p.fighter_id) ids.add(p.fighter_id);
      }
      for (const [, conn] of this.connections) {
        if (conn.dc && conn.dc.readyState === "open" && conn.fighterId) {
          ids.add(conn.fighterId);
        }
      }
      return Array.from(ids).sort();
    }

    async _post(path, body) {
      const res = await fetch(`${this.signalingBase}${path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      });
      const data = await res.json();
      if (!res.ok || data.ok === false) {
        throw new Error(data.error || `HTTP ${res.status}`);
      }
      return data;
    }

    async _sendSignal(to, payload) {
      if (!this.code || !this.peerId) return;
      try {
        await this._post("/api/p2p/signal", {
          code: this.code,
          from: this.peerId,
          to,
          payload,
        });
      } catch (e) {
        console.warn("[P2P signal]", e);
      }
    }

    async createRoom(name = "") {
      this.leaveRoom();
      const data = await this._post("/api/p2p/create", { name });
      this.role = "host";
      this.code = data.code;
      this.peerId = data.host_id || "host";
      this.fighterId = data.fighter_id || "f_1";
      this.peers = [{ peer_id: this.peerId, fighter_id: this.fighterId, name: name || "房主 (1號席)", is_host: true }];
      this.onPeers(this.peers);
      this.onStatus(`已建立房間 ${this.code}，等待好友加入...`);
      this._startPolling();
      this._startHostBroadcast();
      return data;
    }

    async joinRoom(rawCode, name = "") {
      const cleanCode = String(rawCode || "").trim().toUpperCase();
      if (!cleanCode) throw new Error("請輸入房間號");
      this.leaveRoom();
      const data = await this._post("/api/p2p/join", { code: cleanCode, name });
      this.role = "guest";
      this.code = data.code;
      this.peerId = data.peer_id;
      this.fighterId = data.fighter_id;
      this.peers = data.peers || [];
      this.onPeers(this.peers);
      this.onStatus(`已加入房間 ${this.code}（分配 ${this.fighterId}），正在建立 WebRTC P2P 直連...`);
      this._startPolling();
      return data;
    }

    leaveRoom() {
      if (this._pollTimer) { clearInterval(this._pollTimer); this._pollTimer = null; }
      if (this._broadcastTimer) { clearInterval(this._broadcastTimer); this._broadcastTimer = null; }
      for (const [, conn] of this.connections) {
        try { if (conn.dc) conn.dc.close(); } catch (_) {}
        try { if (conn.pc) conn.pc.close(); } catch (_) {}
      }
      this.connections.clear();
      if (this.guestDc) { try { this.guestDc.close(); } catch (_) {} this.guestDc = null; }
      if (this.guestPc) { try { this.guestPc.close(); } catch (_) {} this.guestPc = null; }
      this.guestPendingIce = [];
      this.role = "";
      this.code = "";
      this.peerId = "";
      this.fighterId = "";
      this.peers = [];
      this.onPeers([]);
      this.onStatus("尚未連線");
    }

    _startPolling() {
      if (this._pollTimer) clearInterval(this._pollTimer);
      this._pollTimer = setInterval(() => this._pollOnce(), 600);
      this._pollOnce();
    }

    async _pollOnce() {
      if (!this.code || !this.peerId) return;
      try {
        const res = await fetch(
          `${this.signalingBase}/api/p2p/poll?code=${encodeURIComponent(this.code)}&peer=${encodeURIComponent(this.peerId)}`
        );
        if (!res.ok) return;
        const data = await res.json();
        if (!data.ok) return;
        if (Array.isArray(data.peers)) {
          this.peers = data.peers;
          this.onPeers(this.peers);
          if (this.role === "host") {
            for (const p of this.peers) {
              if (!p.is_host && p.peer_id && !this.connections.has(p.peer_id)) {
                this._hostConnectPeer(p);
              }
            }
          }
        }
        for (const msg of (data.messages || [])) {
          await this._handleSignal(msg.from, msg.payload);
        }
      } catch (e) {
        console.warn("[P2P poll]", e);
      }
    }

    async _hostConnectPeer(peerInfo) {
      const remoteId = peerInfo.peer_id;
      const pc = new RTCPeerConnection(RTC_CFG);
      const dc = pc.createDataChannel("game", { ordered: false, maxRetransmits: 0 });
      const conn = { pc, dc, fighterId: peerInfo.fighter_id, pendingIce: [] };
      this.connections.set(remoteId, conn);

      dc.onopen = async () => {
        this.onStatus(`房間 ${this.code}：${peerInfo.name} (${peerInfo.fighter_id}) P2P 已直連！`);
        await this.syncMultiHumanSeats();
      };
      dc.onclose = () => {
        this.onStatus(`房間 ${this.code}：${peerInfo.name} 已離線`);
      };
      dc.onmessage = (ev) => this._hostOnMessage(conn, ev.data);

      pc.onicecandidate = (ev) => {
        if (ev.candidate) this._sendSignal(remoteId, { type: "ice", candidate: ev.candidate });
      };
      const offer = await pc.createOffer();
      await pc.setLocalDescription(offer);
      await this._sendSignal(remoteId, { type: "offer", sdp: pc.localDescription });
    }

    async syncMultiHumanSeats() {
      if (this.role !== "host") return;
      try {
        await fetch("/api/multi_human", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ fighter_ids: this.getHumanFighterIds() }),
        });
      } catch (e) {
        console.warn("[P2P multi_human]", e);
      }
    }

    _hostOnMessage(conn, raw) {
      let msg = null;
      try { msg = JSON.parse(raw); } catch (_) { return; }
      if (!msg || !msg.type) return;
      if (msg.type === "action" && msg.payload) {
        const payload = Object.assign({}, msg.payload, { fighter_id: conn.fighterId });
        fetch("/api/action", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        }).catch(() => {});
      } else if (msg.type === "draft_select" && msg.power_id) {
        fetch("/api/draft/select", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ fighter_id: conn.fighterId, power_id: msg.power_id, take_over: true }),
        }).catch(() => {});
      } else if (msg.type === "draft_reroll") {
        fetch("/api/draft/reroll", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ fighter_id: conn.fighterId }),
        }).catch(() => {});
      }
    }

    async _handleSignal(from, payload) {
      if (!payload || !payload.type) return;
      if (this.role === "host") {
        const conn = this.connections.get(from);
        if (!conn) return;
        if (payload.type === "answer" && payload.sdp) {
          await conn.pc.setRemoteDescription(new RTCSessionDescription(payload.sdp));
          for (const c of conn.pendingIce) await conn.pc.addIceCandidate(new RTCIceCandidate(c));
          conn.pendingIce.length = 0;
        } else if (payload.type === "ice" && payload.candidate) {
          if (conn.pc.remoteDescription) {
            await conn.pc.addIceCandidate(new RTCIceCandidate(payload.candidate));
          } else {
            conn.pendingIce.push(payload.candidate);
          }
        }
        return;
      }

      if (this.role === "guest") {
        if (payload.type === "offer" && payload.sdp) {
          if (this.guestPc) { try { this.guestPc.close(); } catch (_) {} }
          const pc = new RTCPeerConnection(RTC_CFG);
          this.guestPc = pc;
          this.guestPendingIce = [];
          pc.onicecandidate = (ev) => {
            if (ev.candidate) this._sendSignal(from, { type: "ice", candidate: ev.candidate });
          };
          pc.ondatachannel = (ev) => {
            const dc = ev.channel;
            this.guestDc = dc;
            dc.onopen = () => {
              this.onStatus(`已直連房間 ${this.code}（操控 ${this.fighterId}）`);
            };
            dc.onclose = () => {
              this.onStatus(`與房主 ${this.code} 的 P2P 連線已斷開`);
            };
            dc.onmessage = (mev) => {
              try {
                const pkt = JSON.parse(mev.data);
                if (pkt && pkt.type === "state" && pkt.state) {
                  this.onGuestState(pkt.state, this.fighterId);
                }
              } catch (_) {}
            };
          };
          await pc.setRemoteDescription(new RTCSessionDescription(payload.sdp));
          for (const c of this.guestPendingIce) await pc.addIceCandidate(new RTCIceCandidate(c));
          this.guestPendingIce.length = 0;
          const answer = await pc.createAnswer();
          await pc.setLocalDescription(answer);
          await this._sendSignal(from, { type: "answer", sdp: pc.localDescription });
        } else if (payload.type === "ice" && payload.candidate && this.guestPc) {
          if (this.guestPc.remoteDescription) {
            await this.guestPc.addIceCandidate(new RTCIceCandidate(payload.candidate));
          } else {
            this.guestPendingIce.push(payload.candidate);
          }
        }
      }
    }

    _startHostBroadcast() {
      if (this._broadcastTimer) clearInterval(this._broadcastTimer);
      this._broadcastTimer = setInterval(async () => {
        if (this.role !== "host" || this._broadcastBusy) return;
        const openConns = [];
        for (const [, conn] of this.connections) {
          if (conn.dc && conn.dc.readyState === "open" && conn.dc.bufferedAmount <= 262144) {
            openConns.push(conn);
          }
        }
        if (openConns.length === 0) return;
        this._broadcastBusy = true;
        try {
          await Promise.all(openConns.map(async (conn) => {
            const res = await fetch(`/api/state?viewer_id=${encodeURIComponent(conn.fighterId)}`);
            if (!res.ok) return;
            const st = await res.json();
            if (conn.dc && conn.dc.readyState === "open" && conn.dc.bufferedAmount <= 262144) {
              conn.dc.send(JSON.stringify({ type: "state", state: st }));
            }
          }));
        } catch (_) {
        } finally {
          this._broadcastBusy = false;
        }
      }, 55);
    }

    sendGuestAction(payload) {
      if (!this.isGuestConnected()) return false;
      try {
        this.guestDc.send(JSON.stringify({ type: "action", payload }));
        return true;
      } catch (_) {
        return false;
      }
    }

    sendGuestDraftSelect(powerId) {
      if (!this.isGuestConnected()) return false;
      try {
        this.guestDc.send(JSON.stringify({ type: "draft_select", power_id: powerId }));
        return true;
      } catch (_) {
        return false;
      }
    }

    sendGuestDraftReroll() {
      if (!this.isGuestConnected()) return false;
      try {
        this.guestDc.send(JSON.stringify({ type: "draft_reroll" }));
        return true;
      } catch (_) {
        return false;
      }
    }
  }

  global.__P2PRoom = P2PRoomController;
})(window);
