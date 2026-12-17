from __future__ import annotations

import gzip
import ipaddress
import json
import math
import os
import re
import secrets
import socket
import threading
import time
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from arena.bot_registry import BotEntry, BotRegistry, MatchBotConfig
from arena.build_sdk import build_arena_sdk, build_protocol_spec
from arena.sandbox import SubprocessBotAdapter
from arena.websocket import WebSocketClosed, WebSocketConnection, handshake_headers
from bots.sample_bots import CasualBot, SimpleTacticalBot, TacticalZBot
from engine.models import ActionType, BotAction
from engine.replay import ActionReplayPlayer, ActionReplayRecorder, REPLAY_FORMAT
from engine.simulation import GameSimulation, TICK_RATE

ROOT = Path(__file__).resolve().parent
WEB_DIR = ROOT / "web"
MAX_POST_BYTES = 524288
# WebSocket：推送間隔下限、未確認上限（慢速連線不堆積舊畫面）、心跳與濫用防護
WS_MIN_INTERVAL_S = 0.045
WS_MAX_IN_FLIGHT = 10
WS_HEARTBEAT_S = 5.0
WS_TIMEOUT_S = 30.0
WS_MAX_TOTAL = 256
WS_MAX_PER_IP = 16
WS_MAX_FRAMES_PER_5S = 600


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


# 公開上線模式：關閉會執行或改動伺服器檔案的管理端點，並讓帶 ?v=N 的 JS 可被瀏覽器快取。
PUBLIC_MODE = _env_flag("PUBLIC_MODE")
# 只有伺服器確定躲在自家反向代理後面時才開啟，否則 X-Forwarded-For 可以被偽造。
TRUST_PROXY_HEADERS = _env_flag("TRUST_PROXY_HEADERS")
PUBLIC_BLOCKED_ROUTES = frozenset({
    "/api/bots/upload",
    "/api/bots/fetch",
    "/api/bots/rescan",
    "/api/bots/delete",
    "/api/protocol/regenerate",
})


def normalize_client_ip(raw: str) -> str:
    """把 IP 轉成計數用的鍵；IPv6 以 /64 計，因為單一用戶通常擁有整個 /64。"""
    try:
        ip = ipaddress.ip_address(raw.strip())
    except ValueError:
        return raw.strip()
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return str(ip.ipv4_mapped)
        if not ip.is_loopback:
            return str(ipaddress.ip_network((ip, 64), strict=False))
    return str(ip)


def resolve_client_ip(peer_ip: str, forwarded_for: str | None, trust_proxy: bool) -> str:
    """取得真實客戶端 IP；信任代理時只採 X-Forwarded-For 最後一段（由最近的代理寫入）。"""
    if trust_proxy and forwarded_for:
        last = forwarded_for.split(",")[-1].strip()
        if last:
            return normalize_client_ip(last)
    return normalize_client_ip(peer_ip)


def _finite_float(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


REPLAY_DIR = ROOT / "replays"
_REPLAY_META_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def _list_saved_replays() -> list[dict[str, Any]]:
    if not REPLAY_DIR.exists():
        return []
    items: list[dict[str, Any]] = []
    for p in sorted(REPLAY_DIR.glob("*.replay.json")):
        try:
            mt = p.stat().st_mtime
            cached = _REPLAY_META_CACHE.get(p.name)
            if cached and cached[0] == mt:
                items.append(cached[1])
                continue
            raw = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or raw.get("format") != REPLAY_FORMAT:
                continue
            meta = raw.get("meta")
            if not isinstance(meta, dict):
                meta = {}
            actions = raw.get("actions", [])
            action_len = len(actions) if isinstance(actions, list) else 0
            entry = {
                "file": p.name,
                "title": str(meta.get("title") or p.stem),
                "winner": str(meta.get("winner") or ""),
                "total_kills": int(meta.get("total_kills") or 0),
                "total_damage": float(meta.get("total_damage") or 0.0),
                "ticks": int(meta.get("ticks") or action_len),
                "frame_count": action_len + 1,
            }
            _REPLAY_META_CACHE[p.name] = (mt, entry)
            items.append(entry)
        except Exception:
            continue
    return items


class SimulationController:
    is_preview = False  # True 代表「房間尚未建立」時給大廳看的唯讀樣板，沒有時鐘

    def __init__(self, registry: BotRegistry | None = None) -> None:
        self.lock = threading.Lock()
        self.last_access = time.time()
        self._stop_event = threading.Event()
        self.phase = "DRAFT"  # "DRAFT" | "RUNNING"
        self.paused = True
        self.speed_mult = 1.0
        self.schedule_mode = "STANDARD"
        self.seed = secrets.randbits(31)
        self.match_id = 1
        self.draft_fighter_id = "f_1"
        self.human_ids: set[str] = set()
        self.replay_lock = threading.Lock()
        self.recorder: ActionReplayRecorder | None = None
        self.external_replay: ActionReplayPlayer | None = None
        self._live_replay_player: ActionReplayPlayer | None = None
        self._live_replay_match_id: int = -1
        self._live_replay_draft_len: int = -1
        self.adapters: list[SubprocessBotAdapter] = []
        self._ensure_protocol_synced()
        if registry is None:
            self.registry = BotRegistry(ROOT)
            self.registry.start_background_sync(interval_s=8.0)
        else:
            self.registry = registry
        self.bot_config = MatchBotConfig()
        self.selected_roster: list[BotEntry] = self.registry.draw_roster(self.bot_config, seed=self.seed)
        # (指定視角, 是否省略 obstacles) -> [原始 JSON, gzip 或 None]；狀態一變就整個清空
        self._state_cache: dict[tuple[str, bool], list[Any]] = {}
        self._state_rev = 0
        self._token = secrets.token_hex(4)
        self._changed = threading.Condition()
        self.sim = self._new_sim(enter_draft=True)

    def close(self) -> None:
        self._stop_event.set()
        with self._changed:
            self._changed.notify_all()
        with self.lock:
            self._close_adapters()

    def get_replay_count(self) -> int:
        if self.external_replay is not None:
            return self.external_replay.frame_count
        if self.recorder is not None:
            return self.recorder.frame_count
        return 0

    def _clear_replay_players(self) -> None:
        self.external_replay = None
        self._live_replay_player = None
        self._live_replay_match_id = -1
        self._live_replay_draft_len = -1

    def _ensure_protocol_synced(self) -> None:
        try:
            proto_path = ROOT / "workspace" / "PROTOCOL.json"
            latest = build_protocol_spec()
            current_hash = ""
            if proto_path.is_file():
                current_hash = str(json.loads(proto_path.read_text(encoding="utf-8")).get("protocol_hash", ""))
            if current_hash != latest.get("protocol_hash", "") or not (ROOT / "workspace" / "arena_sdk.py").is_file():
                build_arena_sdk(sync_competitors=True)
        except Exception as exc:
            print(f"[protocol] 自動同步失敗: {exc}")

    def invalidate_state_cache(self) -> None:
        """任何會影響 /api/state 內容的改動都要呼叫（須持有 self.lock），同時喚醒 WebSocket 推送。"""
        self._state_cache.clear()
        with self._changed:
            self._state_rev += 1
            self._changed.notify_all()

    def wait_state_change(self, seen_rev: int, timeout: float) -> int:
        with self._changed:
            self._changed.wait_for(lambda: self._state_rev != seen_rev or self._stop_event.is_set(), timeout)
            return self._state_rev

    @property
    def closed(self) -> bool:
        return self._stop_event.is_set()

    def render_state(self, req_viewer: str, client_obs_key: str) -> tuple[int, str, list[Any]]:
        """回傳 (狀態版本, 障礙物版本鍵, 快取項目)；req_viewer 空白時採房主視角。"""
        with self.lock:
            sim = self.sim
            obs_key = self.obs_key()
            slim = client_obs_key == obs_key
            cache_id = (req_viewer, slim)
            entry = self._state_cache.get(cache_id)
            if entry is not None:
                return self._state_rev, obs_key, entry

            human_ids = sorted(f.id for f in sim.fighters if f.is_human_controlled)
            first_human = next((f.id for f in sim.fighters if f.is_human_controlled), None)
            focus_id = req_viewer or first_human
            focus = sim.fighter_by_id.get(focus_id) if focus_id else None
            sees_fog = self.phase == "RUNNING" and focus is not None and focus.form.value != "ELIMINATED"
            snap = sim.get_render_snapshot(viewer_id=focus_id if sees_fog else None)
            snap["obs_key"] = obs_key
            # 輪詢與推送走不同連線，先後順序由 srv（哪個房間實例）與 rev（第幾版）判斷
            snap["srv"] = self._token
            snap["rev"] = self._state_rev
            if slim:
                del snap["obstacles"]
            snap["match_id"] = self.match_id
            snap["phase"] = self.phase
            snap["paused"] = self.paused
            snap["speed"] = self.speed_mult
            snap["schedule_mode"] = self.schedule_mode
            snap["human_id"] = focus_id
            snap["human_ids"] = human_ids
            snap["replay_count"] = self.get_replay_count()
            if self.phase == "DRAFT":
                snap["draft"] = sim.get_draft_state(req_viewer or self.draft_fighter_id)
            entry = [json.dumps(snap, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), None]
            # 只快取真實存在的視角，避免亂填 viewer_id 把記憶體撐大
            if not req_viewer or focus is not None:
                self._state_cache[cache_id] = entry
            return self._state_rev, obs_key, entry

    def submit_action(self, payload: dict[str, Any]) -> None:
        fid = payload.get("fighter_id")
        if not fid:
            return
        try:
            atype = ActionType(payload.get("action", "NONE"))
        except ValueError:
            atype = ActionType.NONE
        try:
            slot_idx = int(payload.get("slot_index", 0))
        except (TypeError, ValueError, OverflowError):
            slot_idx = 0
        tx_raw = payload.get("target_x")
        ty_raw = payload.get("target_y")
        tx_val = _finite_float(tx_raw, float("nan")) if tx_raw is not None else float("nan")
        ty_val = _finite_float(ty_raw, float("nan")) if ty_raw is not None else float("nan")
        act = BotAction(
            move_x=_finite_float(payload.get("move_x", 0.0), 0.0),
            move_y=_finite_float(payload.get("move_y", 0.0), 0.0),
            aim_x=_finite_float(payload.get("aim_x", 1.0), 1.0),
            aim_y=_finite_float(payload.get("aim_y", 0.0), 0.0),
            action=atype,
            slot_index=max(0, min(5, slot_idx)),
            item_id=str(payload.get("item_id", ""))[:48],
            interact_kind=str(payload.get("interact_kind", ""))[:32],
            target_x=tx_val if math.isfinite(tx_val) else None,
            target_y=ty_val if math.isfinite(ty_val) else None,
        )
        with self.lock:
            self.sim.submit_human_action(str(fid), act)

    def obs_key(self) -> str:
        """障礙物資料的版本鍵；每張地圖用隨機碼，換局或房間重建後不會誤判為同一份。"""
        return f"{self.map_token}.{self.sim._obs_version}"

    def _close_adapters(self) -> None:
        for a in self.adapters:
            try:
                a.close()
            except Exception:
                pass
        self.adapters.clear()

    def _new_sim(self, enter_draft: bool = True) -> GameSimulation:
        self._close_adapters()
        specs = list(self.selected_roster)
        expected_n = max(2, min(10, int(self.bot_config.num_fighters)))
        if len(specs) != expected_n:
            specs = self.registry.draw_roster(self.bot_config, seed=self.seed)
            self.selected_roster = specs

        roster: list[tuple[str, Any]] = []
        subproc_entries: list[tuple[int, SubprocessBotAdapter]] = []
        used_names: dict[str, int] = {}
        for idx, entry in enumerate(specs):
            base_label = entry.name or f"Bot_{idx + 1}"
            used_names[base_label] = used_names.get(base_label, 0) + 1
            label = base_label if used_names[base_label] == 1 else f"{base_label} #{used_names[base_label]}"
            if entry.path and Path(entry.path).is_file():
                ad = SubprocessBotAdapter(Path(entry.path), name=label, tick_timeout_ms=25.0)
                self.adapters.append(ad)
                roster.append((label, ad.decide))
                subproc_entries.append((idx, ad))
            elif entry.builtin_kind == "CasualBot":
                cb = CasualBot(label, seed=(self.seed % 1000) + 17 + idx)
                roster.append((label, cb.decide))
            elif entry.builtin_kind == "TacticalZBot":
                zb = TacticalZBot(label, seed=(self.seed % 1000) + 33 + idx)
                roster.append((label, zb.decide))
            else:
                sb = SimpleTacticalBot(label, seed=(self.seed % 1000) + idx)
                roster.append((label, sb.decide))

        skip_ids = {f"f_{idx + 1}" for idx, _ in subproc_entries}
        if enter_draft:
            skip_ids.add(self.draft_fighter_id)
        sim = GameSimulation(
            num_fighters=len(roster),
            schedule_mode=self.schedule_mode,
            seed=self.seed,
            bot_factories=roster,
            skip_draft_ids=skip_ids,
        )
        self.recorder = ActionReplayRecorder.attach(sim)
        self.map_token = secrets.token_hex(4)
        self._clear_replay_players()
        static_map = sim.get_static_map_info()
        for idx, ad in subproc_entries:
            fid = f"f_{idx + 1}"
            ad.start(fid, static_map)
            if enter_draft and fid == self.draft_fighter_id:
                continue
            for _ in range(4):
                d_state = sim.get_draft_state(fid)
                resp = ad.draft_decide(d_state)
                if resp.get("decision") == "REROLL" and d_state.get("coins", 0) >= 10:
                    sim.reroll_power_draft(fid)
                    continue
                pid = str(resp.get("power_id", ""))
                cards = [c["id"] for c in d_state.get("cards", [])]
                if pid not in cards and cards:
                    pid = cards[0]
                sim.select_draft_power(fid, pid)
                break
            else:
                cards = [c["id"] for c in sim.get_draft_state(fid).get("cards", [])]
                if cards:
                    sim.select_draft_power(fid, cards[0])
        return sim

    def reset(
        self,
        schedule_mode: str = "STANDARD",
        seed: int | None = None,
        enter_draft: bool = True,
        reroll_bots: bool | None = None,
        num_fighters: int | None = None,
    ) -> None:
        with self.lock:
            if num_fighters is not None:
                self.bot_config = MatchBotConfig.from_dict({"num_fighters": num_fighters}, prev=self.bot_config)
                reroll_bots = True if reroll_bots is None else reroll_bots
            self.schedule_mode = schedule_mode if schedule_mode in ("COMPACT", "STANDARD") else "STANDARD"
            self.seed = seed if seed is not None else secrets.randbits(31)
            self.match_id += 1
            self.draft_fighter_id = "f_1"
            self.human_ids.clear()
            should_reroll = (
                reroll_bots
                if reroll_bots is not None
                else (self.bot_config.selection_mode == "RANDOM" and self.bot_config.auto_reroll_on_reset)
            )
            if (
                should_reroll
                or self.bot_config.selection_mode != "RANDOM"
                or len(self.selected_roster) != self.bot_config.num_fighters
            ):
                self.selected_roster = self.registry.draw_roster(self.bot_config, seed=self.seed)
            self.sim = self._new_sim(enter_draft=enter_draft)
            self.phase = "DRAFT" if enter_draft else "RUNNING"
            self.paused = enter_draft
            self.invalidate_state_cache()

    def reroll_prematch_roster(self, apply_if_draft: bool = True) -> list[dict[str, Any]]:
        with self.lock:
            draw_seed = secrets.randbits(31)
            self.selected_roster = self.registry.draw_roster(self.bot_config, seed=draw_seed)
            if apply_if_draft and self.phase == "DRAFT":
                self.match_id += 1
                self.sim = self._new_sim(enter_draft=True)
            self.invalidate_state_cache()
            return [e.to_public_dict() for e in self.selected_roster]

    def update_bot_config(self, data: dict[str, Any], apply_if_draft: bool = True) -> dict[str, Any]:
        with self.lock:
            self.bot_config = MatchBotConfig.from_dict(data, prev=self.bot_config)
            draw_seed = secrets.randbits(31)
            self.selected_roster = self.registry.draw_roster(self.bot_config, seed=draw_seed)
            if apply_if_draft and self.phase == "DRAFT":
                self.match_id += 1
                self.sim = self._new_sim(enter_draft=True)
            self.invalidate_state_cache()
            return {
                "config": self.bot_config.to_dict(),
                "preview_seats": [e.to_public_dict() for e in self.selected_roster],
                "phase": self.phase,
            }

    def set_human_controls(self, ids: set[str]) -> None:
        with self.lock:
            self.human_ids = {str(x) for x in ids if x}
            self.sim.set_human_controls(self.human_ids)
            self.invalidate_state_cache()

    def start_from_draft(self, take_over_id: str | None = None) -> None:
        with self.lock:
            if take_over_id:
                self.human_ids = {take_over_id}
            self.sim.set_human_controls(self.human_ids if self.human_ids else ({take_over_id} if take_over_id else set()))
            self.phase = "RUNNING"
            self.paused = False
            self._clear_replay_players()
            self.invalidate_state_cache()

    def select_and_start_draft(self, fid: str, pid: str, take_over: bool) -> bool:
        with self.lock:
            ok = self.sim.select_draft_power(fid, pid)
            if ok:
                if take_over:
                    self.human_ids.add(fid)
                else:
                    self.human_ids.discard(fid)
                self.sim.set_human_controls(self.human_ids)
                self.phase = "RUNNING"
                self.paused = False
                self._clear_replay_players()
                self.invalidate_state_cache()
            return ok

    def step_loop(self) -> None:
        next_deadline = time.perf_counter()
        while not self._stop_event.is_set():
            try:
                with self.lock:
                    spd = max(0.25, min(4.0, self.speed_mult))
                    interval = 1.0 / (TICK_RATE * spd)
                    if self.phase == "RUNNING" and not self.paused and not self.sim.is_finished():
                        self.sim.step()
                        self.invalidate_state_cache()
                now = time.perf_counter()
                next_deadline = max(now, next_deadline + interval)
                sleep_for = next_deadline - now
                if sleep_for > 0.001:
                    time.sleep(min(0.1, sleep_for))
                else:
                    time.sleep(0.002)
            except Exception as exc:
                print(f"[step_loop] 捕獲異常並安全恢復: {exc}")
                time.sleep(0.05)


class RoomManager:
    """多房間獨立模擬管理器：共單一 BotRegistry，非預設房間閒置逾時自動釋放記憶體。"""

    def __init__(self, registry: BotRegistry) -> None:
        self._lock = threading.Lock()
        self.registry = registry
        self.rooms: dict[str, SimulationController] = {}
        self.max_rooms = max(2, int(os.environ.get("MAX_ROOMS", "32")))
        self.idle_ttl_s = max(60.0, float(os.environ.get("ROOM_IDLE_TTL_S", "600")))
        # 單一 IP 同時擁有的房間數上限；0 代表不限制。
        self.max_rooms_per_ip = max(0, int(os.environ.get("MAX_ROOMS_PER_IP", "3")))
        self.room_owner: dict[str, str] = {}
        self._preview_lock = threading.Lock()
        self._preview: SimulationController | None = None

    @staticmethod
    def sanitize_room_id(raw: str | None) -> str:
        s = re.sub(r"[^A-Za-z0-9_-]+", "", (raw or "").strip())[:24]
        return s or "default"

    def _prune_idle_locked(self, now: float) -> None:
        expired = [
            rid for rid, c in self.rooms.items()
            if rid != "default" and (now - c.last_access) > self.idle_ttl_s
        ]
        for rid in expired:
            c = self.rooms.pop(rid, None)
            self.room_owner.pop(rid, None)
            if c is not None:
                c.close()

    def get_or_create(
        self, raw_room_id: str | None = None, client_ip: str | None = None
    ) -> SimulationController | None:
        return self.acquire(raw_room_id, client_ip)[0]

    def acquire(
        self, raw_room_id: str | None = None, client_ip: str | None = None
    ) -> tuple[SimulationController | None, str]:
        """取得或建立房間，失敗時第二個值為 "ip_limit" 或 "full"。

        加入既有房間不受 IP 上限影響；本機迴路與未提供 IP 的內部呼叫不計數。
        """
        rid = self.sanitize_room_id(raw_room_id)
        now = time.time()
        with self._lock:
            self._prune_idle_locked(now)
            ctrl = self.rooms.get(rid)
            if ctrl is not None:
                ctrl.last_access = now
                return ctrl, ""
            owner = client_ip if client_ip and client_ip not in ("127.0.0.1", "::1") else ""
            if rid == "default":
                owner = ""
            if owner and self.max_rooms_per_ip:
                owned = sum(1 for ip in self.room_owner.values() if ip == owner)
                if owned >= self.max_rooms_per_ip:
                    return None, "ip_limit"
            if len(self.rooms) >= self.max_rooms:
                return None, "full"
            ctrl = SimulationController(registry=self.registry)
            ctrl.last_access = now
            self.rooms[rid] = ctrl
            if owner:
                self.room_owner[rid] = owner
            t = threading.Thread(target=ctrl.step_loop, name=f"room-{rid}", daemon=True)
            t.start()
        self._wake_preview()
        return ctrl, ""

    def peek(self, raw_room_id: str | None = None) -> SimulationController | None:
        """只讀查詢：房間存在就回傳（並續命），不存在回 None；絕不建立、不佔名額。"""
        rid = self.sanitize_room_id(raw_room_id)
        now = time.time()
        with self._lock:
            self._prune_idle_locked(now)
            ctrl = self.rooms.get(rid)
            if ctrl is not None:
                ctrl.last_access = now
            return ctrl

    def preview(self) -> SimulationController:
        """房間尚未建立時，只讀請求看到的大廳畫面：不在 rooms 內、沒有時鐘執行緒、不計名額。"""
        with self._preview_lock:
            if self._preview is None:
                ctrl = SimulationController(registry=self.registry)
                ctrl.is_preview = True
                self._preview = ctrl
            return self._preview

    def _wake_preview(self) -> None:
        """有房間被建立時喚醒停在大廳畫面的 WebSocket，讓它們立刻改接真房間。"""
        p = self._preview
        if p is not None:
            with p.lock:
                p.invalidate_state_cache()  # 版本號加一並喚醒等待者

    def count(self) -> int:
        with self._lock:
            return len(self.rooms)

    def close_room(self, raw_room_id: str) -> None:
        rid = self.sanitize_room_id(raw_room_id)
        with self._lock:
            c = self.rooms.pop(rid, None)
            self.room_owner.pop(rid, None)
            if c is not None:
                c.close()


SHARED_REGISTRY = BotRegistry(ROOT)
SHARED_REGISTRY.start_background_sync(interval_s=8.0)
ROOMS = RoomManager(SHARED_REGISTRY)
CTRL = ROOMS.get_or_create("default")


_WS_LOCK = threading.Lock()
_WS_BY_IP: dict[str, int] = {}

_P2P_LOCK = threading.Lock()
_P2P_ROOMS: dict[str, dict[str, Any]] = {}
_P2P_TTL_S = 600.0
_P2P_CODE_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _prune_p2p_rooms(now: float) -> None:
    expired = [code for code, r in _P2P_ROOMS.items() if now - r["updated_at"] > _P2P_TTL_S]
    for code in expired:
        _P2P_ROOMS.pop(code, None)


def _new_p2p_code() -> str:
    for _ in range(32):
        code = "".join(secrets.choice(_P2P_CODE_CHARS) for _ in range(4))
        if code not in _P2P_ROOMS:
            return code
    return "".join(secrets.choice(_P2P_CODE_CHARS) for _ in range(5))


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class ArenaHandler(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(WEB_DIR), **kwargs)

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, data: Any, status: int = HTTPStatus.OK) -> None:
        try:
            body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            use_gzip = len(body) > 1024 and "gzip" in self.headers.get("Accept-Encoding", "").lower()
            if use_gzip:
                body = gzip.compress(body, compresslevel=4)
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            if use_gzip:
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Vary", "Accept-Encoding")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return

    def _client_ip(self) -> str:
        return resolve_client_ip(
            self.client_address[0], self.headers.get("X-Forwarded-For"), TRUST_PROXY_HEADERS
        )

    def _serve_websocket(self, parsed: Any) -> None:
        """推送狀態並接收操作；客戶端連不上或被拒絕時會自行退回 HTTP 輪詢。"""
        self.close_connection = True
        origin = self.headers.get("Origin")
        if origin and urlsplit(origin).netloc.lower() != self.headers.get("Host", "").lower():
            self._send_json({"ok": False, "error": "Origin not allowed"}, status=HTTPStatus.FORBIDDEN)
            return
        reply = handshake_headers(self.headers)
        if reply is None:
            self._send_json({"ok": False, "error": "WebSocket upgrade required"}, status=HTTPStatus.BAD_REQUEST)
            return
        ip = self._client_ip()
        with _WS_LOCK:
            full = sum(_WS_BY_IP.values()) >= WS_MAX_TOTAL or (
                ip not in ("127.0.0.1", "::1") and _WS_BY_IP.get(ip, 0) >= WS_MAX_PER_IP
            )
            if not full:
                _WS_BY_IP[ip] = _WS_BY_IP.get(ip, 0) + 1
        if full:
            self._send_json({"ok": False, "error": "連線數已達上限"}, status=HTTPStatus.TOO_MANY_REQUESTS)
            return
        try:
            # 只讀連線不建房間：房間還沒開時先接大廳樣板，開局後在 _run_websocket 內改接真房間
            ctrl = self._view_ctrl(parsed)
            self.send_response(HTTPStatus.SWITCHING_PROTOCOLS)
            for name, value in reply.items():
                self.send_header(name, value)
            self.end_headers()
            self.connection.settimeout(WS_TIMEOUT_S)
            ws = WebSocketConnection(self.rfile, self.connection, "Sec-WebSocket-Extensions" in reply, WS_MAX_FRAMES_PER_5S)
            self._run_websocket(ws, ctrl, parse_qs(parsed.query).get("viewer_id", [""])[0], self._room_id(parsed))
        except (OSError, WebSocketClosed):
            pass
        finally:
            with _WS_LOCK:
                _WS_BY_IP[ip] -= 1
                if _WS_BY_IP[ip] <= 0:
                    del _WS_BY_IP[ip]

    def _run_websocket(
        self, ws: WebSocketConnection, ctrl: SimulationController, viewer_id: str, room_id: str = "default"
    ) -> None:
        done = threading.Event()
        counts = {"sent": 0, "acked": 0}
        cur = [ctrl]  # 目前接的房間；大廳樣板會在真房間出現時被換掉

        def push() -> None:
            seen_rev, obs_key, last_send, last_beat = -1, "", 0.0, time.monotonic()
            try:
                while not done.is_set() and not cur[0].closed:
                    ctrl = cur[0]
                    if ctrl.is_preview:
                        real = ROOMS.peek(room_id)
                        if real is not None:
                            cur[0] = ctrl = real
                            seen_rev, obs_key = -1, ""
                    ctrl.last_access = time.time()
                    now = time.monotonic()
                    if now - last_beat >= WS_HEARTBEAT_S:
                        # 用文字訊息而非 ping，網頁才看得到，斷線時能自己察覺
                        ws.send_text(b"{}")
                        last_beat = now
                    if counts["sent"] - counts["acked"] >= WS_MAX_IN_FLIGHT:
                        if now - last_send > WS_TIMEOUT_S:
                            return
                        done.wait(0.02)
                        continue
                    if ctrl.wait_state_change(seen_rev, 1.0) == seen_rev or (
                        ctrl.is_preview and ROOMS.peek(room_id) is not None
                    ):
                        continue
                    wait_s = last_send + WS_MIN_INTERVAL_S - time.monotonic()
                    if wait_s > 0:
                        done.wait(wait_s)
                    last_send = time.monotonic()
                    seen_rev, obs_key, entry = ctrl.render_state(viewer_id, obs_key)
                    counts["sent"] += 1
                    ws.send_text(entry[0])
            except WebSocketClosed:
                pass
            finally:
                done.set()
                ws.close(1001)
                try:
                    self.connection.shutdown(socket.SHUT_RDWR)  # 喚醒還卡在讀取的主執行緒
                except OSError:
                    pass

        pusher = threading.Thread(target=push, name="ws-push", daemon=True)
        pusher.start()
        try:
            while not done.is_set():
                data = ws.recv_text()
                if data == b"ack":
                    counts["acked"] += 1
                    continue
                try:
                    payload = json.loads(data)
                except (ValueError, RecursionError):
                    return
                if isinstance(payload, dict) and not cur[0].is_preview:
                    cur[0].submit_action(payload)
        finally:
            done.set()
            pusher.join(timeout=2.0)

    def _room_id(self, parsed: Any = None) -> str:
        raw_room = ""
        if parsed is not None and getattr(parsed, "query", ""):
            qs = parse_qs(parsed.query)
            raw_room = str(qs.get("room", [""])[0] or "")
        if not raw_room:
            raw_room = str(self.headers.get("X-Room-Id", "") or "")
        return raw_room or "default"

    def _view_ctrl(self, parsed: Any = None) -> SimulationController:
        """只讀請求用：房間存在回真房間，否則回大廳樣板；不建房間、不佔名額。"""
        return ROOMS.peek(self._room_id(parsed)) or ROOMS.preview()

    def _get_ctrl(self, parsed: Any = None) -> SimulationController | None:
        """會改變對戰的請求用：房間不存在就建立（受單一 IP 與整台上限約束）。"""
        ctrl, reason = ROOMS.acquire(self._room_id(parsed), self._client_ip())
        if ctrl is None and reason == "ip_limit":
            self._send_json(
                {"ok": False, "error": f"同一個網路最多同時開 {ROOMS.max_rooms_per_ip} 間房，請先關閉其他分頁或稍後再試"},
                status=HTTPStatus.TOO_MANY_REQUESTS,
            )
        elif ctrl is None:
            self._send_json({"ok": False, "error": "伺服器房間數已達上限，請稍後再試"}, status=HTTPStatus.SERVICE_UNAVAILABLE)
        return ctrl

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        route = parsed.path

        if route == "/healthz":
            self._send_json({"ok": True, "rooms": ROOMS.count(), "max_rooms": ROOMS.max_rooms})
            return

        if route == "/api/state":
            ctrl = self._view_ctrl(parsed)
            qs = parse_qs(parsed.query)
            # 客戶端帶上手邊的障礙物版本鍵；相同就省略 obstacles，沒帶則一律回完整狀態
            _, _, entry = ctrl.render_state(qs.get("viewer_id", [""])[0], qs.get("obs_key", [""])[0])
            use_gzip = "gzip" in self.headers.get("Accept-Encoding", "").lower()
            if use_gzip and entry[1] is None:
                entry[1] = gzip.compress(entry[0], compresslevel=4)
            body = entry[1] if use_gzip else entry[0]
            try:
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                if use_gzip:
                    self.send_header("Content-Encoding", "gzip")
                    self.send_header("Vary", "Accept-Encoding")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                return
            return

        if route == "/api/ws":
            self._serve_websocket(parsed)
            return

        if route == "/api/p2p/poll":
            qs = parse_qs(parsed.query)
            code = str(qs.get("code", [""])[0]).strip().upper()
            peer = str(qs.get("peer", [""])[0]).strip()
            now = time.time()
            with _P2P_LOCK:
                _prune_p2p_rooms(now)
                room = _P2P_ROOMS.get(code)
                if not room or peer not in room["peers"]:
                    self._send_json({"ok": False, "error": "Room or peer not found"}, status=HTTPStatus.NOT_FOUND)
                    return
                room["updated_at"] = now
                msgs = room["queues"].pop(peer, [])
                peers_info = [
                    {"peer_id": pid, "fighter_id": p["fighter_id"], "name": p["name"], "is_host": pid == "host"}
                    for pid, p in room["peers"].items()
                ]
            self._send_json({"ok": True, "messages": msgs, "peers": peers_info})
            return

        if route == "/api/replays":
            self._send_json({"replays": _list_saved_replays()})
            return

        if route == "/api/protocol":
            self._send_json(build_protocol_spec())
            return

        if route == "/api/bots":
            ctrl = self._view_ctrl(parsed)
            with ctrl.lock:
                preview =[e.to_public_dict() for e in ctrl.selected_roster]
                cfg = ctrl.bot_config.to_dict()
                phase = ctrl.phase
            self._send_json({
                "bots": ctrl.registry.list_bots(),
                "config": cfg,
                "preview_seats": preview,
                "phase": phase,
                "background_status": ctrl.registry.status_summary(),
            })
            return

        if route == "/api/replay":
            ctrl = self._view_ctrl(parsed)
            qs = parse_qs(parsed.query)
            try:
                idx = int(qs.get("index", ["0"])[0])
            except (TypeError, ValueError):
                idx = 0
            with ctrl.replay_lock:
                with ctrl.lock:
                    ext = ctrl.external_replay
                    rec = ctrl.recorder
                    match_id = ctrl.match_id
                    speed_mult = ctrl.speed_mult
                    schedule_mode = ctrl.schedule_mode
                    if ext is not None:
                        player = ext
                    elif rec is not None:
                        draft_len = len(rec.draft_ops)
                        if (
                            ctrl._live_replay_player is None
                            or ctrl._live_replay_match_id != match_id
                            or ctrl._live_replay_draft_len != draft_len
                        ):
                            ctrl._live_replay_player = ActionReplayPlayer(rec.to_payload())
                            ctrl._live_replay_match_id = match_id
                            ctrl._live_replay_draft_len = draft_len
                        else:
                            ctrl._live_replay_player.sync_actions(rec.actions)
                        player = ctrl._live_replay_player
                    else:
                        player = None
                if player is None or player.frame_count <= 0:
                    self._send_json({"error": "No replay"}, status=HTTPStatus.NOT_FOUND)
                    return
                idx = max(0, min(player.frame_count - 1, idx))
                frame = player.get_frame(idx)
                frame.update({
                    "match_id": match_id,
                    "phase": "REPLAY",
                    "paused": True,
                    "speed": speed_mult,
                    "schedule_mode": schedule_mode,
                    "replay_index": idx,
                    "replay_count": player.frame_count,
                })
            self._send_json(frame)
            return

        if route == "/" or route == "/index.html":
            self.path = "/index.html"
        super().do_GET()

    def send_response(self, code: int, message: str | None = None) -> None:
        self._last_status = int(code)
        super().send_response(code, message)

    def end_headers(self) -> None:
        parts = urlsplit(getattr(self, "path", ""))
        route = parts.path
        versioned_js = route.endswith(".js") and "v" in parse_qs(parts.query)
        if PUBLIC_MODE and versioned_js and getattr(self, "_last_status", 0) in (200, 304):
            self.send_header("Cache-Control", "public, max-age=86400")
        elif route.startswith("/vendor/"):
            self.send_header("Cache-Control", "public, max-age=86400")
        else:
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        super().end_headers()

    def do_POST(self) -> None:
        parsed = urlsplit(self.path)
        route = parsed.path
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except (TypeError, ValueError):
            self._send_json({"error": "Invalid Content-Length"}, status=HTTPStatus.BAD_REQUEST)
            return
        if length < 0 or length > MAX_POST_BYTES:
            self._send_json({"error": "Payload too large"}, status=HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            return

        raw = self.rfile.read(length) if length > 0 else b"{}"
        if PUBLIC_MODE and route in PUBLIC_BLOCKED_ROUTES:
            self._send_json({"ok": False, "error": "公開伺服器不開放此功能"}, status=HTTPStatus.FORBIDDEN)
            return
        try:
            payload = json.loads(raw.decode("utf-8"))
            if not isinstance(payload, dict):
                payload = {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json({"error": "Invalid JSON"}, status=HTTPStatus.BAD_REQUEST)
            return

        if route == "/api/p2p/create":
            now = time.time()
            host_name = str(payload.get("name", "房主 (1號席)"))[:24] or "房主 (1號席)"
            with _P2P_LOCK:
                _prune_p2p_rooms(now)
                code = _new_p2p_code()
                _P2P_ROOMS[code] = {
                    "created_at": now,
                    "updated_at": now,
                    "next_seat": 2,
                    "peers": {"host": {"fighter_id": "f_1", "name": host_name}},
                    "queues": {},
                }
            self._send_json({"ok": True, "code": code, "host_id": "host", "fighter_id": "f_1"})
            return

        if route == "/api/p2p/join":
            code = str(payload.get("code", "")).strip().upper()
            guest_name = str(payload.get("name", ""))[:24]
            now = time.time()
            with _P2P_LOCK:
                _prune_p2p_rooms(now)
                room = _P2P_ROOMS.get(code)
                if not room:
                    self._send_json({"ok": False, "error": "找不到房間號"}, status=HTTPStatus.NOT_FOUND)
                    return
                seat_idx = room["next_seat"]
                if seat_idx > 10:
                    self._send_json({"ok": False, "error": "房間已滿"}, status=HTTPStatus.BAD_REQUEST)
                    return
                room["next_seat"] += 1
                peer_id = f"peer_{seat_idx}"
                fighter_id = f"f_{seat_idx}"
                room["peers"][peer_id] = {
                    "fighter_id": fighter_id,
                    "name": guest_name or f"好友 ({seat_idx}號席)",
                }
                room["updated_at"] = now
                peers_info = [
                    {"peer_id": pid, "fighter_id": p["fighter_id"], "name": p["name"], "is_host": pid == "host"}
                    for pid, p in room["peers"].items()
                ]
            self._send_json({"ok": True, "code": code, "peer_id": peer_id, "fighter_id": fighter_id, "peers": peers_info})
            return

        if route == "/api/p2p/signal":
            code = str(payload.get("code", "")).strip().upper()
            sender = str(payload.get("from", "")).strip()
            target = str(payload.get("to", "")).strip()
            sig_payload = payload.get("payload")
            now = time.time()
            with _P2P_LOCK:
                _prune_p2p_rooms(now)
                room = _P2P_ROOMS.get(code)
                if not room or sender not in room["peers"] or target not in room["peers"]:
                    self._send_json({"ok": False, "error": "Invalid room or peer"}, status=HTTPStatus.NOT_FOUND)
                    return
                room["updated_at"] = now
                room["queues"].setdefault(target, []).append({"from": sender, "payload": sig_payload})
            self._send_json({"ok": True})
            return

        if route == "/api/protocol/regenerate":
            sync_comp = bool(payload.get("sync_competitors", True))
            sdk_path = build_arena_sdk(sync_competitors=sync_comp)
            spec = build_protocol_spec()
            self._send_json({
                "ok": True,
                "sdk_path": str(sdk_path),
                "protocol_version": spec["protocol_version"],
                "protocol_hash": spec["protocol_hash"],
                "counts": spec["counts"],
            })
            return

        if route == "/api/action":
            # 操作只送給已存在的房間；房間不存在代表沒有進行中的對戰，不為它建房
            ctrl = ROOMS.peek(self._room_id(parsed))
            if ctrl is not None:
                ctrl.submit_action(payload)
            self._send_json({"ok": True})
            return

        # 以下都是會改變對戰的請求：第一次出現時才建立房間
        ctrl = self._get_ctrl(parsed)
        if ctrl is None:
            return

        if route == "/api/control":
            with ctrl.lock:
                if "paused" in payload:
                    ctrl.paused = bool(payload["paused"])
                if "speed" in payload:
                    spd = _finite_float(payload["speed"], ctrl.speed_mult)
                    ctrl.speed_mult = max(0.25, min(4.0, spd))
                if "human_id" in payload:
                    hid = payload["human_id"]
                    ctrl.human_ids = {str(hid)} if hid else set()
                    ctrl.sim.set_human_controls(ctrl.human_ids)
                ctrl.invalidate_state_cache()
            self._send_json({"ok": True})
            return

        if route == "/api/multi_human":
            fids_raw = payload.get("fighter_ids", [])
            fids = {str(x) for x in fids_raw if x} if isinstance(fids_raw, list) else set()
            ctrl.set_human_controls(fids)
            self._send_json({"ok": True, "human_ids": sorted(fids)})
            return

        if route == "/api/reset":
            mode = str(payload.get("schedule_mode", "STANDARD"))
            enter_draft = bool(payload.get("enter_draft", True))
            reroll_bots = payload.get("reroll_bots")
            num_f = payload.get("num_fighters")
            ctrl.reset(
                schedule_mode=mode,
                enter_draft=enter_draft,
                reroll_bots=(bool(reroll_bots) if reroll_bots is not None else None),
                num_fighters=(int(num_f) if isinstance(num_f, (int, float, str)) and str(num_f).strip().lstrip("-").isdigit() else None),
            )
            self._send_json({"ok": True})
            return

        if route == "/api/bots/config":
            apply_if_draft = bool(payload.get("apply_if_draft", True))
            res = ctrl.update_bot_config(payload, apply_if_draft=apply_if_draft)
            self._send_json({"ok": True, **res})
            return

        if route == "/api/bots/reroll":
            apply_if_draft = bool(payload.get("apply_if_draft", True))
            seats = ctrl.reroll_prematch_roster(apply_if_draft=apply_if_draft)
            self._send_json({"ok": True, "preview_seats": seats})
            return

        if route == "/api/bots/upload":
            filename = str(payload.get("filename", "uploaded_bot.py"))
            code = payload.get("code", "")
            display_name = str(payload.get("name", ""))
            ok, res = ctrl.registry.upload_bot(filename=filename, code=code, display_name=display_name)
            status = HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST
            self._send_json(res, status=status)
            return

        if route == "/api/bots/fetch":
            source = str(payload.get("source", ""))
            filename = str(payload.get("filename", ""))
            display_name = str(payload.get("name", ""))
            auto_sync = bool(payload.get("auto_sync", False))
            ok, res = ctrl.registry.fetch_bot(
                source=source,
                filename=filename,
                display_name=display_name,
                auto_sync=auto_sync,
            )
            status = HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST
            self._send_json(res, status=status)
            return

        if route == "/api/bots/rescan":
            bots = ctrl.registry.rescan()
            synced = ctrl.registry.sync_fetch_sources()
            self._send_json({
                "ok": True,
                "bots": ctrl.registry.list_bots() if synced else bots,
                "synced": synced,
                "background_status": ctrl.registry.status_summary(),
            })
            return

        if route == "/api/bots/delete":
            bot_id = str(payload.get("bot_id", ""))
            ok = ctrl.registry.delete_uploaded_bot(bot_id)
            self._send_json({"ok": ok}, status=(HTTPStatus.OK if ok else HTTPStatus.NOT_FOUND))
            return

        if route == "/api/draft/reroll":
            fid = str(payload.get("fighter_id", ctrl.draft_fighter_id))
            with ctrl.lock:
                ctrl.draft_fighter_id = fid
                draft = ctrl.sim.reroll_power_draft(fid)
                ctrl.invalidate_state_cache()
            self._send_json({"ok": True, "draft": draft})
            return

        if route == "/api/draft/select":
            fid = str(payload.get("fighter_id", ctrl.draft_fighter_id))
            pid = str(payload.get("power_id", ""))
            take_over = bool(payload.get("take_over", True))
            ok = ctrl.select_and_start_draft(fid, pid, take_over)
            self._send_json({"ok": ok})
            return

        if route == "/api/draft/start":
            tid = payload.get("take_over_id")
            ctrl.start_from_draft(str(tid) if tid else None)
            self._send_json({"ok": True})
            return

        if route == "/api/load_replay":
            fname = Path(str(payload.get("file", ""))).name
            target = (REPLAY_DIR / fname).resolve()
            if not fname.endswith(".replay.json") or target.parent != REPLAY_DIR.resolve() or not target.is_file():
                self._send_json({"error": "Replay file not found"}, status=HTTPStatus.NOT_FOUND)
                return
            try:
                data = json.loads(target.read_text(encoding="utf-8"))
                player = ActionReplayPlayer(data)
            except Exception as exc:
                self._send_json({"error": f"Failed to load replay: {exc}"}, status=HTTPStatus.BAD_REQUEST)
                return
            with ctrl.replay_lock:
                with ctrl.lock:
                    ctrl.paused = True
                    ctrl.phase = "RUNNING"
                    ctrl.match_id += 1
                    ctrl.schedule_mode = str(data.get("schedule_mode", ctrl.schedule_mode))
                    ctrl.external_replay = player
                    ctrl._live_replay_player = None
                    ctrl.invalidate_state_cache()
            self._send_json({"ok": True, "replay_count": player.frame_count, "meta": player.meta})
            return

        self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)


def main(host: str | None = None, port: int | None = None) -> None:
    bind_port = port if port is not None else int(os.environ.get("PORT", "8765"))
    bind_host = host if host is not None else (os.environ.get("HOST") or ("0.0.0.0" if os.environ.get("PORT") else "127.0.0.1"))
    httpd = ReusableThreadingHTTPServer((bind_host, bind_port), ArenaHandler)
    print(f"《變身大亂鬥》2.5D 觀察窗伺服器已啟動：http://{bind_host}:{bind_port}")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
