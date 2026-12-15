// ============================================================================
// web/state_client.js — 取得對戰狀態：優先 WebSocket 推送，連不上時由呼叫端改用輪詢
// 障礙物沒變動時伺服器會省略，兩種方式都由這裡補回
// ============================================================================
(function (global) {
  "use strict";

  let newest = { srv: "", rev: -1 }; // 目前見過的最新版本；輪詢與推送共用

  // 記錄版本；同一房間實例中比已知版本舊時回傳 false
  function noteVersion(state) {
    if (state.srv === newest.srv && state.rev < newest.rev) return false;
    newest = { srv: state.srv, rev: state.rev };
    return true;
  }

  let held = null; // { key, obstacles }：最近一次收到的完整障礙物資料

  // 回傳 { res, state }；HTTP 失敗時 state 為 null，由呼叫端自行讀取 res 的錯誤內容
  global.__fetchArenaState = async function (viewerId = "") {
    const sent = held; // 記住送出當下的版本，避免同時多個請求時補到別份資料
    const qs = new URLSearchParams();
    if (viewerId) qs.set("viewer_id", viewerId);
    if (sent) qs.set("obs_key", sent.key);
    const query = qs.toString();
    const res = await fetch(query ? `/api/state?${query}` : "/api/state");
    if (!res.ok) return { res, state: null };
    const state = await res.json();
    if (state.obstacles) {
      if (state.obs_key) held = { key: state.obs_key, obstacles: state.obstacles };
    } else if (sent && sent.key === state.obs_key) {
      state.obstacles = sent.obstacles;
    }
    // 等待期間推送可能已送來更新的一份，取較新者
    const pushed = current && current.latest;
    if (pushed && pushed.srv === state.srv && pushed.rev > state.rev && current.viewerId === viewerId) {
      return { res, state: pushed };
    }
    noteVersion(state);
    return { res, state };
  };

  const SILENT_LIMIT_MS = 12000; // 伺服器每 5 秒有心跳，超過這麼久沒訊息視為斷線
  const CONNECT_LIMIT_MS = 6000;
  let current = null; // { key, viewerId, ws, ready, lastMsg, latest, obstacles }
  let retryAt = 0;
  let retryDelay = 1000;

  function drop(conn) {
    if (current !== conn) return;
    current = null;
    try { conn.ws.close(); } catch (_) {}
  }

  function open(key, room, viewerId, onState) {
    const qs = new URLSearchParams({ room });
    if (viewerId) qs.set("viewer_id", viewerId);
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${scheme}://${location.host}/api/ws?${qs}`);
    const conn = { key, viewerId, ws, ready: false, lastMsg: performance.now(), latest: null, obstacles: null };
    current = conn;
    ws.onmessage = (ev) => {
      if (current !== conn) return;
      conn.lastMsg = performance.now();
      const state = JSON.parse(ev.data);
      if (state.tick === undefined) { ws.send("{}"); return; } // 心跳
      ws.send("ack");
      if (state.obstacles) {
        conn.obstacles = state.obstacles;
        held = { key: state.obs_key, obstacles: state.obstacles };
      } else {
        state.obstacles = conn.obstacles;
      }
      conn.ready = true;
      retryDelay = 1000;
      conn.latest = state;
      // 剛重開一局時，舊局的畫面可能還在路上，晚到就丟掉
      if (noteVersion(state)) onState(state);
    };
    ws.onclose = () => {
      if (current !== conn) return;
      current = null;
      retryAt = performance.now() + retryDelay;
      retryDelay = Math.min(30000, retryDelay * 2);
    };
  }

  global.__ArenaSocket = {
    // 由主迴圈反覆呼叫：維持連到指定房間與視角的連線；回傳 true 代表推送正常、不需要輪詢
    sync(wanted, room, viewerId, onState) {
      const now = performance.now();
      const key = `${room}|${viewerId}`;
      if (current) {
        const limit = current.ready ? SILENT_LIMIT_MS : CONNECT_LIMIT_MS;
        if (!wanted || current.key !== key) {
          drop(current);
          retryAt = 0;
        } else if (now - current.lastMsg > limit) {
          drop(current);
          retryAt = now + retryDelay;
          retryDelay = Math.min(30000, retryDelay * 2);
        }
      }
      if (wanted && !current && now >= retryAt) {
        try {
          open(key, room, viewerId, onState);
        } catch (_) { // 瀏覽器或外掛禁用 WebSocket：維持輪詢，隔久一點再試
          retryAt = now + 30000;
        }
      }
      return this.isLive();
    },
    isLive() {
      return Boolean(current && current.ready && current.ws.readyState === WebSocket.OPEN);
    },
    sendAction(payload) {
      if (!this.isLive()) return false;
      current.ws.send(JSON.stringify(payload));
      return true;
    },
  };
})(window);
