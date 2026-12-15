# CLAUDE.md — 《變身大亂鬥》開發與雙向交接入口

本專案支援 **Antigravity (AGY) ↔ Claude** 雙向協作開發。每次新會話開始時，請**先依序完成以下動作**再執行任何工作：

1. 閱讀雙向交接協議：[docs/handoff/PROTOCOL.md](docs/handoff/PROTOCOL.md)
2. 閱讀最新交接狀態：[docs/handoff/LATEST.md](docs/handoff/LATEST.md)
3. 執行 `git status --short` 與 `git log -n 5 --oneline` 核對目前工作區是否與交接檔一致。

## 不可違反的硬性規範（Hard Rules）

- **刪除政策**：所有刪除檔案／資料夾一律移至 Windows 資源回收桶（`SendToRecycleBin`），**嚴禁永久刪除**。
- **禁止擅自動作**：未經 Henry 明確指示，**嚴禁** `git commit`、`git push`、啟動／重開／終止 `server.py`、或複製檔案到 `bots/incoming/`。
- **禁區檔案**：**嚴禁**讀取 `bots/uploaded/Goal_control.py`。
- **模組化與 SDK 同步**：維持 `engine/`、`web/art/`、`arena/` 的表驅動／單點註冊架構；若修改 `engine/` 的池子、技能或動作規格，必須執行 `python arena\build_sdk.py --sync-competitors`。
- **前端快取**：修改 `web/` 下任何 JS 時，同步遞增 `web/index.html` 對應的 `?v=N` query 參數。
- **回覆規範**：使用**繁體中文**簡潔回覆，引用檔案附可點擊路徑，嚴格只陳述實際看過的檔案內容與測試輸出。

## 交還給 Antigravity 時

完成階段開發或需要由 Antigravity / CLI 子代理接手時，請依 `docs/handoff/PROTOCOL.md` 跑完對應測試，將交接報告同步寫入 `docs/handoff/LATEST.md` 與 `docs/handoff/history/YYYY-MM-DD-NNN-claude-to-agy.md`。
