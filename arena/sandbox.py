"""《變身大亂鬥》子進程 JSONL 裁判沙盒與 AST 安全稽核器。

設計對標 chen-006/meow-ai-arena：
- AST 靜態稽核：禁止聯網、子進程、系統命令、直接引用引擎內部模組。
- 獨立子進程 JSONL 通訊（stdin/stdout）：支援 init (1500ms) / draft (500ms) / tick (20ms) 嚴格超時控制。
- 寬容降級：單 Tick 超時或無效回傳降級沿用上一 Tick 位移 + ActionType.NONE，累計達上限（預設 30 次）或崩潰判失格。
- 完整遙測：avg_ms / p99_ms / max_ms / timeouts / invalid_outputs / crashed。
"""
from __future__ import annotations

import ast
import json
import math
import os
import queue
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from engine.models import ActionType, BotAction

FORBIDDEN_IMPORTS = {
    "socket", "ssl", "http", "urllib", "requests", "httpx", "aiohttp", "ftplib", "smtplib",
    "subprocess", "multiprocessing", "ctypes", "cffi", "pty", "fcntl", "winreg",
    "engine", "server", "arena", "bots",
}
FORBIDDEN_CALLS = {"eval", "exec", "compile", "__import__"}
FORBIDDEN_OS_ATTRS = {"system", "popen", "spawnl", "spawnv", "execv", "execl", "fork", "kill", "remove", "unlink", "rmdir"}


@dataclass
class AuditResult:
    ok: bool
    violations: list[str] = field(default_factory=list)


def audit_bot_source(bot_path: Path) -> AuditResult:
    """靜態 AST 稽核參賽程式碼，攔截聯網、開子進程、直接讀取引擎模組等違規行為。"""
    violations: list[str] = []
    try:
        src = bot_path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(bot_path))
    except Exception as exc:
        return AuditResult(ok=False, violations=[f"語法或讀取錯誤: {exc}"])

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top in FORBIDDEN_IMPORTS:
                    violations.append(f"L{node.lineno}: 禁止 import `{alias.name}`")
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                top = node.module.split(".")[0]
                if top in FORBIDDEN_IMPORTS:
                    violations.append(f"L{node.lineno}: 禁止 from `{node.module}` import")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                violations.append(f"L{node.lineno}: 禁止呼叫 `{node.func.id}()`")
            elif isinstance(node.func, ast.Attribute):
                if isinstance(node.func.value, ast.Name) and node.func.value.id == "os" and node.func.attr in FORBIDDEN_OS_ATTRS:
                    violations.append(f"L{node.lineno}: 禁止呼叫 `os.{node.func.attr}()`")
    return AuditResult(ok=len(violations) == 0, violations=violations)


@dataclass
class BotTelemetry:
    name: str
    bot_path: str
    ticks: int = 0
    timeouts: int = 0
    invalid_outputs: int = 0
    crashed: bool = False
    disqualified: bool = False
    dq_reason: str = ""
    latencies_ms: list[float] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        lats = sorted(self.latencies_ms)
        avg_ms = (sum(lats) / len(lats)) if lats else 0.0
        p99_ms = lats[min(len(lats) - 1, int(len(lats) * 0.99))] if lats else 0.0
        max_ms = lats[-1] if lats else 0.0
        return {
            "name": self.name,
            "bot_path": self.bot_path,
            "ticks": self.ticks,
            "timeouts": self.timeouts,
            "invalid_outputs": self.invalid_outputs,
            "crashed": self.crashed,
            "disqualified": self.disqualified,
            "dq_reason": self.dq_reason,
            "avg_ms": round(avg_ms, 3),
            "p99_ms": round(p99_ms, 3),
            "max_ms": round(max_ms, 3),
        }


def _safe_float(v: Any, default: float = 0.0) -> float:
    try:
        f = float(v)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


class SubprocessBotAdapter:
    """以獨立子進程 JSONL 管線執行參賽 Bot，具嚴格計時與超時降級保護。"""

    def __init__(
        self,
        bot_path: str | Path,
        name: str | None = None,
        sdk_dir: str | Path | None = None,
        init_timeout_ms: float = 1500.0,
        draft_timeout_ms: float = 500.0,
        tick_timeout_ms: float = 20.0,
        max_timeouts: int = 30,
        enforce_audit: bool = True,
    ) -> None:
        self.bot_path = Path(bot_path).resolve()
        self.sdk_dir = Path(sdk_dir).resolve() if sdk_dir else (Path(__file__).resolve().parent.parent / "workspace")
        self.name = name or self.bot_path.stem
        self.init_timeout_s = init_timeout_ms / 1000.0
        self.draft_timeout_s = draft_timeout_ms / 1000.0
        self.tick_timeout_s = tick_timeout_ms / 1000.0
        self.max_timeouts = max_timeouts
        self.enforce_audit = enforce_audit

        self.telemetry = BotTelemetry(name=self.name, bot_path=str(self.bot_path))
        self._proc: subprocess.Popen[str] | None = None
        self._out_q: queue.Queue[str | None] = queue.Queue()
        self._reader_thread: threading.Thread | None = None
        self._last_move: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 0.0)
        self._started = False

    def start(self, fighter_id: str, static_map: dict[str, Any]) -> bool:
        if self._started:
            return not self.telemetry.disqualified
        self._started = True

        if self.enforce_audit:
            audit = audit_bot_source(self.bot_path)
            if not audit.ok:
                self.telemetry.disqualified = True
                self.telemetry.dq_reason = "AST 違規: " + "; ".join(audit.violations[:3])
                return False

        env = os.environ.copy()
        env["PYTHONNOUSERSITE"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONPATH"] = str(self.sdk_dir)

        try:
            self._proc = subprocess.Popen(
                [sys.executable, "-u", str(self.bot_path)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                cwd=str(self.sdk_dir),
                env=env,
                bufsize=1,
            )
        except Exception as exc:
            self.telemetry.crashed = True
            self.telemetry.disqualified = True
            self.telemetry.dq_reason = f"無法啟動子進程: {exc}"
            return False

        self._reader_thread = threading.Thread(target=self._stdout_reader, daemon=True)
        self._reader_thread.start()

        resp = self._rpc({"type": "init", "fighter_id": fighter_id, "static_map": static_map}, self.init_timeout_s)
        if not resp or resp.get("type") != "ready":
            self.telemetry.disqualified = True
            self.telemetry.dq_reason = "init 超時或未回傳 ready"
            self.close()
            return False
        if resp.get("name"):
            self.name = str(resp["name"])[:32]
            self.telemetry.name = self.name
        return True

    def _stdout_reader(self) -> None:
        assert self._proc is not None and self._proc.stdout is not None
        try:
            for line in self._proc.stdout:
                self._out_q.put(line)
        except Exception:
            pass
        finally:
            self._out_q.put(None)

    def _rpc(self, payload: dict[str, Any], timeout_s: float) -> dict[str, Any] | None:
        if self.telemetry.disqualified or self._proc is None or self._proc.stdin is None:
            return None
        if self._proc.poll() is not None:
            self.telemetry.crashed = True
            self.telemetry.disqualified = True
            self.telemetry.dq_reason = f"子進程提前退出 (code={self._proc.returncode})"
            return None
        try:
            self._proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            self._proc.stdin.flush()
        except Exception as exc:
            self.telemetry.crashed = True
            self.telemetry.disqualified = True
            self.telemetry.dq_reason = f"寫入 stdin 失敗: {exc}"
            return None

        try:
            line = self._out_q.get(timeout=timeout_s)
        except queue.Empty:
            return None

        if line is None:
            self.telemetry.crashed = True
            self.telemetry.disqualified = True
            self.telemetry.dq_reason = "子進程關閉 stdout (崩潰)"
            return None
        try:
            data = json.loads(line)
            return data if isinstance(data, dict) else None
        except Exception:
            self.telemetry.invalid_outputs += 1
            return None

    def draft_decide(self, draft_state: dict[str, Any]) -> dict[str, Any]:
        cards = draft_state.get("cards", [])
        fallback = {"decision": "SELECT", "power_id": cards[0]["id"] if cards else ""}
        if self.telemetry.disqualified:
            return fallback
        resp = self._rpc({"type": "draft", "state": draft_state}, self.draft_timeout_s)
        if not resp:
            return fallback
        return resp

    def decide(self, obs: dict[str, Any]) -> BotAction:
        if self.telemetry.disqualified:
            return BotAction()

        t0 = time.perf_counter()
        resp = self._rpc({"type": "tick", "obs": obs}, self.tick_timeout_s)
        dt_ms = (time.perf_counter() - t0) * 1000.0
        self.telemetry.ticks += 1
        self.telemetry.latencies_ms.append(dt_ms)

        if resp is None:
            if not self.telemetry.crashed:
                self.telemetry.timeouts += 1
                if self.telemetry.timeouts >= self.max_timeouts:
                    self.telemetry.disqualified = True
                    self.telemetry.dq_reason = f"累計超時達 {self.max_timeouts} 次"
                    self.close()
            mx, my, ax, ay = self._last_move
            return BotAction(move_x=mx, move_y=my, aim_x=ax, aim_y=ay, action=ActionType.NONE, reason="timeout_fallback")

        mx = max(-1.0, min(1.0, _safe_float(resp.get("move_x", 0.0))))
        my = max(-1.0, min(1.0, _safe_float(resp.get("move_y", 0.0))))
        ax = _safe_float(resp.get("aim_x", 1.0), 1.0)
        ay = _safe_float(resp.get("aim_y", 0.0), 0.0)
        self._last_move = (mx, my, ax, ay)

        raw_act = str(resp.get("action", "NONE"))
        try:
            atype = ActionType(raw_act)
        except ValueError:
            self.telemetry.invalid_outputs += 1
            atype = ActionType.NONE

        try:
            slot_idx = max(0, min(2, int(resp.get("slot_index", 0))))
        except (TypeError, ValueError):
            slot_idx = 0

        tx_raw = resp.get("target_x")
        ty_raw = resp.get("target_y")
        tx_val = _safe_float(tx_raw, float("nan")) if tx_raw is not None else float("nan")
        ty_val = _safe_float(ty_raw, float("nan")) if ty_raw is not None else float("nan")

        return BotAction(
            move_x=mx,
            move_y=my,
            aim_x=ax,
            aim_y=ay,
            action=atype,
            slot_index=slot_idx,
            item_id=str(resp.get("item_id", ""))[:40],
            interact_kind=str(resp.get("interact_kind", ""))[:32],
            target_x=tx_val if math.isfinite(tx_val) else None,
            target_y=ty_val if math.isfinite(ty_val) else None,
            reason=str(resp.get("reason", ""))[:40],
        )

    def close(self) -> None:
        if self._proc is None:
            return
        try:
            if self._proc.poll() is None and self._proc.stdin is not None:
                self._proc.stdin.write('{"type":"shutdown"}\n')
                self._proc.stdin.flush()
                self._proc.wait(timeout=0.3)
        except Exception:
            pass
        try:
            if self._proc.poll() is None:
                self._proc.kill()
                self._proc.wait(timeout=0.3)
        except Exception:
            pass
        for stream in (self._proc.stdin, self._proc.stdout):
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass
        self._proc = None
