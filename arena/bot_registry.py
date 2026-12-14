"""機器人註冊中心：支援自動掃描、上傳、URL/路徑抓取、背景同步與隨機抽籤。"""
from __future__ import annotations

import ast
import hashlib
import json
import random
import re
import tempfile
import threading
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from arena.sandbox import SubprocessBotAdapter, audit_bot_source

ROOT = Path(__file__).resolve().parent.parent
UPLOADED_DIR = ROOT / "bots" / "uploaded"
SOURCES_FILE = UPLOADED_DIR / "sources.json"
MAX_BOT_CODE_BYTES = 262_144  # 256 KB
FETCH_TIMEOUT_S = 8.0

VALID_SOURCES = ("uploaded", "competitor", "workspace", "sparring", "builtin")
VALID_MODES = ("PRESET", "RANDOM", "CUSTOM")
MIN_FIGHTERS = 2
MAX_FIGHTERS = 10
DEFAULT_FIGHTERS = 6


def clamp_fighters(n: Any, default: int = DEFAULT_FIGHTERS) -> int:
    try:
        v = int(n)
    except (TypeError, ValueError):
        v = default
    return max(MIN_FIGHTERS, min(MAX_FIGHTERS, v))


def _safe_slug(raw: str, fallback: str = "custom_bot") -> str:
    stem = Path(raw).stem if raw else fallback
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", stem).strip("._-")
    return (cleaned or fallback)[:48]


def _extract_bot_display_name(path: Path, fallback: str) -> str:
    try:
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                for stmt in node.body:
                    if isinstance(stmt, ast.Assign):
                        for t in stmt.targets:
                            if isinstance(t, ast.Name) and t.id == "name":
                                if isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
                                    val = stmt.value.value.strip()
                                    if val:
                                        return val[:40]
    except Exception:
        pass
    return fallback


@dataclass
class BotEntry:
    bot_id: str
    name: str
    source_kind: str  # "uploaded" | "competitor" | "workspace" | "sparring" | "builtin"
    path: str | None = None
    builtin_kind: str | None = None  # "SimpleTacticalBot" | "TacticalZBot"
    audit_ok: bool = True
    violations: list[str] = field(default_factory=list)
    sha256: str = ""
    updated_at: float = 0.0
    origin_url: str = ""

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "bot_id": self.bot_id,
            "name": self.name,
            "source_kind": self.source_kind,
            "path": self.path,
            "builtin_kind": self.builtin_kind,
            "audit_ok": self.audit_ok,
            "violations": list(self.violations),
            "sha256": self.sha256[:12] if self.sha256 else "",
            "updated_at": round(self.updated_at, 2),
            "origin_url": self.origin_url,
        }


@dataclass
class MatchBotConfig:
    selection_mode: str = "PRESET"  # "PRESET" | "RANDOM" | "CUSTOM"
    allow_duplicates: bool = False
    include_sources: list[str] = field(default_factory=lambda: list(VALID_SOURCES))
    seat_1_reserved: bool = True
    auto_reroll_on_reset: bool = True
    custom_seats: list[str] = field(default_factory=list)
    num_fighters: int = DEFAULT_FIGHTERS

    @classmethod
    def from_dict(cls, data: dict[str, Any], prev: MatchBotConfig | None = None) -> MatchBotConfig:
        base = prev or cls()
        mode = str(data.get("selection_mode", base.selection_mode)).upper()
        if mode not in VALID_MODES:
            mode = base.selection_mode
        sources_raw = data.get("include_sources", base.include_sources)
        if isinstance(sources_raw, list):
            sources = [str(s) for s in sources_raw if str(s) in VALID_SOURCES]
        else:
            sources = list(base.include_sources)
        if not sources:
            sources = list(VALID_SOURCES)
        custom_raw = data.get("custom_seats", base.custom_seats)
        custom = [str(x) for x in custom_raw[:MAX_FIGHTERS]] if isinstance(custom_raw, list) else list(base.custom_seats)
        return cls(
            selection_mode=mode,
            allow_duplicates=bool(data.get("allow_duplicates", base.allow_duplicates)),
            include_sources=sources,
            seat_1_reserved=bool(data.get("seat_1_reserved", base.seat_1_reserved)),
            auto_reroll_on_reset=bool(data.get("auto_reroll_on_reset", base.auto_reroll_on_reset)),
            custom_seats=custom,
            num_fighters=clamp_fighters(data.get("num_fighters", base.num_fighters), base.num_fighters),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class BotRegistry:
    """管理本地/上傳/遠端抓取的 Bot 池，並提供背景同步與隨機抽籤。"""

    def __init__(self, root: Path | None = None) -> None:
        self.root = (root or ROOT).resolve()
        self.incoming_dir = self.root / "bots" / "incoming"
        self.uploaded_dir = self.root / "bots" / "uploaded"
        self.rejected_dir = self.root / "bots" / "rejected"
        self.sources_file = self.uploaded_dir / "sources.json"
        self.incoming_dir.mkdir(parents=True, exist_ok=True)
        self.uploaded_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._entries: dict[str, BotEntry] = {}
        self._audit_cache: dict[str, tuple[float, bool, list[str], str, str]] = {}
        self._last_scan_at: float = 0.0
        self._last_fetch_at: float = 0.0
        self._last_fetch_error: str = ""
        self._bg_running: bool = False
        self._bg_stop = threading.Event()
        self._bg_thread: threading.Thread | None = None
        self.rescan()

    def smoke_test_bot(self, bot_path: Path) -> tuple[bool, str]:
        """對 Bot 執行 AST 安全稽核 + 子進程 1-Tick 冒煙測試。"""
        audit = audit_bot_source(bot_path)
        if not audit.ok:
            return False, "AST 違規: " + "; ".join(audit.violations[:5])
        sdk_dir = (self.root / "workspace") if (self.root / "workspace" / "arena_sdk.py").is_file() else (ROOT / "workspace")
        ad = SubprocessBotAdapter(
            bot_path,
            name=bot_path.stem,
            sdk_dir=sdk_dir,
            init_timeout_ms=1500.0,
            draft_timeout_ms=500.0,
            tick_timeout_ms=250.0,
            enforce_audit=False,
        )
        try:
            ok = ad.start("f_1", {"map_size": 500.0, "cell_size": 100.0, "vending_machines": []})
            if not ok or ad.telemetry.disqualified or ad.telemetry.crashed:
                return False, f"啟動失敗: {ad.telemetry.dq_reason or 'crashed'}"
            ad.draft_decide({"coins": 30, "cards": [{"id": "speed_king", "tier": 1, "atk_mult": 1.0, "speed_mult": 1.2}]})
            ad.decide({
                "tick": 1,
                "map_size": 500.0,
                "cell_size": 100.0,
                "self": {
                    "id": "f_1", "x": 250.0, "y": 250.0, "vx": 0.0, "vy": 0.0,
                    "facing_x": 1.0, "facing_y": 0.0, "z_layer": 0, "standing_elev": 0.0, "elev": 0.0,
                    "form": "TRANSFORMED", "energy": 100.0, "max_energy": 100.0,
                    "finisher_slots_energy": 2.0, "max_finisher_slots_energy": 2.0,
                    "coins": 30, "shop_costs": {"draw": 25, "sell": 12, "upgrade_power": 50, "upgrade_driver": 55},
                    "attack_mode": "BASIC", "power": "speed_king", "power_level": 1,
                    "special_form_unlocked": False, "special_form_active": False,
                    "armors": [], "armor_combos": [], "finishers": [], "armor_slots": 1, "finisher_slots": 1,
                    "bag_powers": [], "bag_armors": [], "bag_finishers": [],
                    "has_final_enhancer": False, "has_z_mobility": False, "enchant_charges": 0,
                    "defending": False, "stealthed": False, "stealth_ticks": 0,
                    "casting": False, "casting_ticks": 0, "switching": False, "switching_ticks": 0,
                    "invuln_ticks": 0, "pending_finisher_id": "", "pending_finisher_ticks": 0,
                    "apm_remaining": 6, "vision_radius": 26.0, "xray_radius": 0.0, "statuses": [],
                    "cooldowns": {"attack": 0, "dodge": 0, "power_active": 0, "finisher": 0, "armor_special": 0, "detransform": 0},
                },
                "visible_fighters": [], "visible_projectiles": [], "visible_warnings": [],
                "visible_monsters": [], "visible_drops": [], "visible_devices": [],
                "visible_vending_machines": [], "known_vending_machines": [],
                "visible_obstacles": [], "visible_terrains": [], "airdrops": [],
                "grid_status": [["SAFE"] * 5 for _ in range(5)],
                "grid_countdown": [[0] * 5 for _ in range(5)],
            })
            if ad.telemetry.crashed or ad.telemetry.disqualified:
                return False, f"執行失敗: {ad.telemetry.dq_reason or 'crashed'}"
            return True, "ok"
        except Exception as exc:
            return False, f"冒煙測試例外: {exc}"
        finally:
            ad.close()

    def process_incoming_bots(self) -> tuple[int, int]:
        """自動掃描 bots/incoming/*.py：通過 AST+冒煙測試即自動轉入 bots/uploaded/，失敗移至 bots/rejected/。"""
        if not self.incoming_dir.is_dir():
            return 0, 0
        accepted = 0
        rejected = 0
        meta = self._load_sources_meta()
        meta_changed = False
        for p in sorted(self.incoming_dir.glob("*.py")):
            slug = _safe_slug(p.name, fallback="incoming_bot")
            target_name = f"{slug}.py"
            ok, reason = self.smoke_test_bot(p)
            if ok:
                self.uploaded_dir.mkdir(parents=True, exist_ok=True)
                dest = self.uploaded_dir / target_name
                dest.write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
                p.unlink(missing_ok=True)
                meta[target_name] = {
                    "source": "incoming",
                    "name": _extract_bot_display_name(dest, slug),
                    "auto_sync": False,
                    "updated_at": time.time(),
                }
                meta_changed = True
                accepted += 1
            else:
                self.rejected_dir.mkdir(parents=True, exist_ok=True)
                rej_dest = self.rejected_dir / target_name
                rej_dest.write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
                (self.rejected_dir / f"{slug}.error.txt").write_text(reason + "\n", encoding="utf-8")
                p.unlink(missing_ok=True)
                rejected += 1
        if meta_changed:
            self._save_sources_meta(meta)
        return accepted, rejected

    def _load_sources_meta(self) -> dict[str, dict[str, Any]]:
        if not self.sources_file.is_file():
            return {}
        try:
            data = json.loads(self.sources_file.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save_sources_meta(self, meta: dict[str, dict[str, Any]]) -> None:
        self.uploaded_dir.mkdir(parents=True, exist_ok=True)
        self.sources_file.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    def _inspect_file(self, bot_id: str, path: Path, source_kind: str, fallback_name: str, origin_url: str = "") -> BotEntry:
        st = path.stat()
        mtime = st.st_mtime
        key = str(path.resolve())
        cached = self._audit_cache.get(key)
        if cached and cached[0] == mtime:
            _, ok, viols, sha, name = cached
        else:
            audit = audit_bot_source(path)
            raw_bytes = path.read_bytes()
            sha = hashlib.sha256(raw_bytes).hexdigest()
            name = _extract_bot_display_name(path, fallback_name)
            ok = audit.ok
            viols = list(audit.violations)
            self._audit_cache[key] = (mtime, ok, viols, sha, name)
        return BotEntry(
            bot_id=bot_id,
            name=name,
            source_kind=source_kind,
            path=str(path.resolve()),
            audit_ok=ok,
            violations=viols,
            sha256=sha,
            updated_at=mtime,
            origin_url=origin_url,
        )

    def rescan(self) -> list[dict[str, Any]]:
        self.process_incoming_bots()
        sources_meta = self._load_sources_meta()
        found: dict[str, BotEntry] = {}

        # 1. 已上傳 / 抓取的 Bot (bots/uploaded/*.py)
        if self.uploaded_dir.is_dir():
            for p in sorted(self.uploaded_dir.glob("*.py")):
                bid = f"uploaded:{p.stem}"
                origin = str((sources_meta.get(p.name) or {}).get("source", ""))
                custom_name = str((sources_meta.get(p.name) or {}).get("name", "")).strip()
                entry = self._inspect_file(bid, p, "uploaded", custom_name or p.stem, origin_url=origin)
                if custom_name:
                    entry.name = custom_name
                found[bid] = entry

        # 2. 競賽選手 (competitors/*/submission/bot.py)
        comp_dir = self.root / "competitors"
        if comp_dir.is_dir():
            for sub in sorted(comp_dir.iterdir()):
                bot_py = sub / "submission" / "bot.py"
                if sub.is_dir() and bot_py.is_file():
                    bid = f"competitor:{sub.name}"
                    found[bid] = self._inspect_file(bid, bot_py, "competitor", sub.name)

        # 3. 選手開發區 (workspace/submission/bot.py)
        ws_bot = self.root / "workspace" / "submission" / "bot.py"
        if ws_bot.is_file():
            found["workspace:submission"] = self._inspect_file("workspace:submission", ws_bot, "workspace", "MySubmissionBot")

        # 4. 陪練機器人 (workspace/sparring/*.py)
        sparring_dir = self.root / "workspace" / "sparring"
        if sparring_dir.is_dir():
            for p in sorted(sparring_dir.glob("*.py")):
                bid = f"sparring:{p.stem}"
                found[bid] = self._inspect_file(bid, p, "sparring", p.stem)

        # 5. 內建標準 Bot
        found["builtin:casual"] = BotEntry(
            bot_id="builtin:casual",
            name="休閒練習 (CasualBot)",
            source_kind="builtin",
            builtin_kind="CasualBot",
            audit_ok=True,
            updated_at=time.time(),
        )
        found["builtin:tactical_z"] = BotEntry(
            bot_id="builtin:tactical_z",
            name="Z軸風箏 (TacticalZ)",
            source_kind="builtin",
            builtin_kind="TacticalZBot",
            audit_ok=True,
            updated_at=time.time(),
        )
        found["builtin:simple_tactical"] = BotEntry(
            bot_id="builtin:simple_tactical",
            name="標準戰術 (SimpleTactical)",
            source_kind="builtin",
            builtin_kind="SimpleTacticalBot",
            audit_ok=True,
            updated_at=time.time(),
        )

        with self._lock:
            self._entries = found
            self._last_scan_at = time.time()
            return [e.to_public_dict() for e in found.values()]

    def list_bots(self) -> list[dict[str, Any]]:
        with self._lock:
            return [e.to_public_dict() for e in self._entries.values()]

    def get_entry(self, bot_id: str) -> BotEntry | None:
        with self._lock:
            return self._entries.get(bot_id)

    def upload_bot(self, filename: str, code: str, display_name: str = "") -> tuple[bool, dict[str, Any]]:
        if not isinstance(code, str) or not code.strip():
            return False, {"error": "Bot 程式碼不得為空"}
        raw = code.encode("utf-8")
        if len(raw) > MAX_BOT_CODE_BYTES:
            return False, {"error": f"檔案過大（上限 {MAX_BOT_CODE_BYTES // 1024} KB）"}

        slug = _safe_slug(filename, fallback="uploaded_bot")
        target_name = f"{slug}.py"

        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td) / target_name
            tmp_path.write_text(code, encoding="utf-8")
            audit = audit_bot_source(tmp_path)
            if not audit.ok:
                return False, {
                    "error": "AST 安全稽核未通過",
                    "violations": audit.violations,
                }

        self.uploaded_dir.mkdir(parents=True, exist_ok=True)
        dest = self.uploaded_dir / target_name
        dest.write_text(code, encoding="utf-8")

        meta = self._load_sources_meta()
        clean_disp = display_name.strip()[:40] if display_name else ""
        meta[target_name] = {
            "source": "upload",
            "name": clean_disp,
            "auto_sync": False,
            "updated_at": time.time(),
        }
        self._save_sources_meta(meta)
        self.rescan()
        entry = self.get_entry(f"uploaded:{slug}")
        return True, {"ok": True, "bot": entry.to_public_dict() if entry else {"bot_id": f"uploaded:{slug}"}}

    def fetch_bot(
        self,
        source: str,
        filename: str = "",
        display_name: str = "",
        auto_sync: bool = False,
    ) -> tuple[bool, dict[str, Any]]:
        src = str(source or "").strip()
        if not src:
            return False, {"error": "請提供 Bot URL 或本機檔案路徑"}

        parsed = urlparse(src)
        code = ""
        inferred_name = ""
        if parsed.scheme in ("http", "https"):
            try:
                req = urllib.request.Request(src, headers={"User-Agent": "HenshinArena-BotFetcher/1.0"})
                with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT_S) as resp:
                    raw = resp.read(MAX_BOT_CODE_BYTES + 1)
                    if len(raw) > MAX_BOT_CODE_BYTES:
                        return False, {"error": f"遠端檔案超過大小上限 ({MAX_BOT_CODE_BYTES // 1024} KB)"}
                    code = raw.decode("utf-8")
                inferred_name = Path(parsed.path).name or "fetched_bot.py"
            except (urllib.error.URLError, TimeoutError, UnicodeDecodeError, ValueError) as exc:
                return False, {"error": f"抓取遠端 Bot 失敗: {exc}"}
        else:
            p = Path(src)
            if not p.is_absolute():
                p = (self.root / src).resolve()
            if not p.is_file():
                return False, {"error": f"找不到本機檔案: {src}"}
            raw = p.read_bytes()
            if len(raw) > MAX_BOT_CODE_BYTES:
                return False, {"error": f"檔案過大（上限 {MAX_BOT_CODE_BYTES // 1024} KB）"}
            code = raw.decode("utf-8")
            inferred_name = p.name

        slug = _safe_slug(filename or inferred_name, fallback="fetched_bot")
        target_name = f"{slug}.py"

        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td) / target_name
            tmp_path.write_text(code, encoding="utf-8")
            audit = audit_bot_source(tmp_path)
            if not audit.ok:
                return False, {
                    "error": "抓取的 Bot 未通過 AST 安全稽核",
                    "violations": audit.violations,
                }

        self.uploaded_dir.mkdir(parents=True, exist_ok=True)
        dest = self.uploaded_dir / target_name
        dest.write_text(code, encoding="utf-8")

        meta = self._load_sources_meta()
        meta[target_name] = {
            "source": src,
            "name": display_name.strip()[:40] if display_name else "",
            "auto_sync": bool(auto_sync),
            "updated_at": time.time(),
        }
        self._save_sources_meta(meta)
        self.rescan()
        entry = self.get_entry(f"uploaded:{slug}")
        return True, {"ok": True, "bot": entry.to_public_dict() if entry else {"bot_id": f"uploaded:{slug}"}}

    def delete_uploaded_bot(self, bot_id: str) -> bool:
        if not bot_id.startswith("uploaded:"):
            return False
        slug = bot_id.split(":", 1)[1]
        target = (self.uploaded_dir / f"{_safe_slug(slug)}.py").resolve()
        if target.parent != self.uploaded_dir.resolve() or not target.is_file():
            return False
        target.unlink()
        meta = self._load_sources_meta()
        if target.name in meta:
            meta.pop(target.name, None)
            self._save_sources_meta(meta)
        self.rescan()
        return True

    def sync_fetch_sources(self) -> int:
        meta = self._load_sources_meta()
        updated = 0
        for fname, info in list(meta.items()):
            if not isinstance(info, dict) or not info.get("auto_sync"):
                continue
            src = str(info.get("source", "")).strip()
            if not src or src == "upload":
                continue
            ok, res = self.fetch_bot(
                src,
                filename=fname,
                display_name=str(info.get("name", "")),
                auto_sync=True,
            )
            if ok:
                updated += 1
                self._last_fetch_error = ""
            else:
                self._last_fetch_error = str(res.get("error", ""))
        self._last_fetch_at = time.time()
        return updated

    def start_background_sync(self, interval_s: float = 8.0) -> None:
        if self._bg_running:
            return
        self._bg_running = True
        self._bg_stop.clear()

        def _worker() -> None:
            tick_count = 0
            while not self._bg_stop.wait(interval_s):
                try:
                    self.rescan()
                    tick_count += 1
                    # 每 3 輪（約 24 秒）同步一次自動抓取遠端來源
                    if tick_count % 3 == 0:
                        self.sync_fetch_sources()
                except Exception as exc:
                    self._last_fetch_error = str(exc)

        self._bg_thread = threading.Thread(target=_worker, name="bot-registry-bg", daemon=True)
        self._bg_thread.start()

    def stop_background_sync(self) -> None:
        self._bg_running = False
        self._bg_stop.set()

    def status_summary(self) -> dict[str, Any]:
        meta = self._load_sources_meta()
        auto_sync_count = sum(1 for v in meta.values() if isinstance(v, dict) and v.get("auto_sync"))
        with self._lock:
            total = len(self._entries)
            valid = sum(1 for e in self._entries.values() if e.audit_ok)
        return {
            "bg_running": self._bg_running,
            "total_bots": total,
            "valid_bots": valid,
            "auto_sync_sources": auto_sync_count,
            "last_scan_at": round(self._last_scan_at, 2),
            "last_fetch_at": round(self._last_fetch_at, 2),
            "last_fetch_error": self._last_fetch_error,
        }

    def preset_roster(self, n: int = DEFAULT_FIGHTERS) -> list[BotEntry]:
        """預設對戰陣容：以友善休閒 AI 為主、搭配 1~2 隻標準戰術 Bot，新手易上手且可隨時至設定調高強度。"""
        with self._lock:
            entries = dict(self._entries)
        preset_ids = [
            ("builtin:casual", "休閒練習 (玩家席)"),
            ("builtin:casual", "休閒練習 A"),
            ("builtin:casual", "休閒練習 B"),
            ("builtin:casual", "休閒練習 C"),
            ("builtin:simple_tactical", "標準戰術 (SimpleTactical)"),
            ("builtin:tactical_z", "Z軸風箏 (TacticalZ)"),
            ("builtin:casual", "休閒練習 D"),
            ("builtin:simple_tactical", "標準戰術 B"),
            ("competitor:general_apex", "GeneralApex (全域適配)"),
            ("competitor:apex", "Apex (精準單挑)"),
        ][: clamp_fighters(n)]
        out: list[BotEntry] = []
        for bid, label in preset_ids:
            e = entries.get(bid)
            if e and e.audit_ok:
                out.append(BotEntry(**{**asdict(e), "name": label}))
            else:
                out.append(
                    BotEntry(
                        bot_id="builtin:casual",
                        name=label,
                        source_kind="builtin",
                        builtin_kind="CasualBot",
                        audit_ok=True,
                    )
                )
        return out

    def draw_roster(self, config: MatchBotConfig, seed: int | None = None) -> list[BotEntry]:
        """依設定從機器人池產生 6 席出賽陣容（支援 PRESET / RANDOM / CUSTOM）。"""
        n = clamp_fighters(config.num_fighters)
        if config.selection_mode == "PRESET":
            return self.preset_roster(n)

        with self._lock:
            all_entries = dict(self._entries)

        if config.selection_mode == "CUSTOM":
            preset = self.preset_roster(n)
            out: list[BotEntry] = []
            for idx in range(n):
                bid = config.custom_seats[idx] if idx < len(config.custom_seats) else ""
                e = all_entries.get(bid)
                if e and e.audit_ok:
                    out.append(e)
                else:
                    out.append(preset[idx])
            return out

        # RANDOM 模式
        pool = [
            e
            for e in all_entries.values()
            if e.audit_ok and e.source_kind in config.include_sources
        ]
        if not pool:
            pool = [e for e in all_entries.values() if e.audit_ok]
        if not pool:
            return self.preset_roster(n)

        rng = random.Random(seed)
        preset = self.preset_roster(n)
        roster: list[BotEntry] = []

        if config.seat_1_reserved:
            seat1 = all_entries.get(config.custom_seats[0]) if config.custom_seats else None
            if not (seat1 and seat1.audit_ok):
                seat1 = preset[0]
            roster.append(seat1)
            need = n - 1
        else:
            need = n

        if config.allow_duplicates or len(pool) < need:
            picked = [rng.choice(pool) for _ in range(need)]
        else:
            picked = rng.sample(pool, need)

        roster.extend(picked)
        return roster
