// ============================================================================
// web/p2p_room.js — 好友房間：以 4 碼房號建立／加入，並把好友的席位交給真人操控
// 對戰在伺服器上計算，每個人都各自連伺服器收畫面、送操作，不經過房主轉送
// ============================================================================
(function (global) {
  "use strict";

  class P2PRoomController {
    constructor(opts = {}) {
      this.signalingBase = opts.signalingBase || "";
      this.onStatus = typeof opts.onStatus === "function" ? opts.onStatus : () => {};
      this.onPeers = typeof opts.onPeers === "function" ? opts.onPeers : () => {};
      this.role = ""; // "" | "host" | "guest"
      this.code = "";
      this.peerId = "";
      this.fighterId = "";
      this.peers = [];
      this._pollTimer = null;
    }

    isHostActive() {
      return this.role === "host" && Boolean(this.code);
    }

    getHumanFighterIds() {
      const ids = new Set(["f_1"]);
      for (const p of this.peers) {
        if (p && p.fighter_id) ids.add(p.fighter_id);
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
      this.onStatus(`已加入房間 ${this.code}（分配 ${this.fighterId}），等待房主開始對戰`);
      this._startPolling();
      return data;
    }

    leaveRoom() {
      if (this._pollTimer) { clearInterval(this._pollTimer); this._pollTimer = null; }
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
          const joined = data.peers.length !== this.peers.length;
          this.peers = data.peers;
          this.onPeers(this.peers);
          if (joined && this.role === "host") {
            this.onStatus(`房間 ${this.code}：目前 ${this.peers.length} 人`);
            await this.syncMultiHumanSeats();
          }
        }
      } catch (e) {
        console.warn("[P2P poll]", e);
      }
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
  }

  global.__P2PRoom = P2PRoomController;
})(window);
