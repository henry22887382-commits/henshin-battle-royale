"""一鍵建立 6 人獨立隔離競賽工作目錄（competitors/）。"""
from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WS = ROOT / "workspace"
COMP_ROOT = ROOT / "competitors"

AI_SLOTS = [
    ("neon", "Neon"),
    ("gremini", "Gremini"),
    ("opus", "Opus"),
    ("sonnet", "Sonnet"),
    ("6.2sol", "6.2sol"),
]


def setup_all() -> None:
    COMP_ROOT.mkdir(exist_ok=True)
    for folder, display_name in AI_SLOTS:
        dst = COMP_ROOT / folder
        shutil.copytree(WS, dst, dirs_exist_ok=True)
        bot_file = dst / "submission" / "bot.py"
        txt = bot_file.read_text(encoding="utf-8").replace('name = "MySubmissionBot"', f'name = "{display_name}"')
        bot_file.write_text(txt, encoding="utf-8")

    # 第六人：官方強 Bot (StrongBot，以 lv3_tactical.py 為基底)
    strong_dst = COMP_ROOT / "strong_bot"
    shutil.copytree(WS, strong_dst, dirs_exist_ok=True)
    lv3_src = (WS / "sparring" / "lv3_tactical.py").read_text(encoding="utf-8").replace('name = "Lv3_Tactical"', 'name = "StrongBot"')
    (strong_dst / "submission" / "bot.py").write_text(lv3_src, encoding="utf-8")
    print("Created 6 competitor workspaces:", [p.name for p in sorted(COMP_ROOT.iterdir()) if p.is_dir()])


if __name__ == "__main__":
    setup_all()
