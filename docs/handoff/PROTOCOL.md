# Antigravity ↔ Claude 雙向交接協議（Bidirectional Handoff Protocol）

本文件定義 `《變身大亂鬥》`（`henshin-battle-royale`）在 **Antigravity (AGY)** 與 **Claude** 之間無縫交替開發、審查與協作的標準機制。

---

## 1. 協作分工模式

- **主力與支援角色**：
  - 當 Antigravity 額度低／重置前，由 **Claude** 擔任主力開發，**Antigravity** 保留額度負責 CLI 子代理任務、平行驗證或跨模型複查。
  - 額度重置後或依需求切換，任一方皆可透過同一套交接格式將開發權交還對方（雙向對等）。
- **接手原則**：
  - 不依賴對話記憶。每一次換手都以工作區檔案為準，**先讀 `CLAUDE.md` 與最新交接檔，再用 Git 核對現況**，確認無誤後才開始寫碼。

---

## 2. 單一事實來源（Single Source of Truth）

| 檔案路徑 | 用途 | 更新規則 |
|---|---|---|
| `CLAUDE.md` | 專案根目錄自動載入入口 | 維持精簡；指向本協議與 `LATEST.md`，列出硬性規範 |
| `docs/handoff/PROTOCOL.md` | 雙向交接協議本文 | 僅在調整協作流程或規範時更新 |
| `docs/handoff/LATEST.md` | 永遠保存**最新一次**交接內容 | 每次交接覆寫更新；接手方必讀的第一份交接檔 |
| `docs/handoff/history/YYYY-MM-DD-NNN-<from>-to-<to>.md` | 不可變歷史交接快照 | 每次覆寫 `LATEST.md` 前，同步寫入一份相同內容的歷史檔（編號三位數遞增：`001`, `002`…） |

---

## 3. 不可違反的專案硬性規範（Hard Rules — 雙方共同遵守）

1. **刪除政策（Windows 資源回收桶優先）**：
   - 所有刪除檔案或資料夾一律移至 Windows 資源回收桶（PowerShell 使用 `[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile` / `DeleteDirectory`，選項設為 `'SendToRecycleBin'`），**嚴禁永久刪除**（禁止 `rm -rf` 或不進回收桶的 `Remove-Item`）。
2. **禁止擅自執行高影響動作**：
   - 未經 Henry 明確指示，**嚴禁**：
     - `git commit`
     - `git push`
     - 啟動、重開或終止 `server.py`
     - 複製或覆寫檔案到 `bots/incoming/`
3. **禁區檔案**：
   - **嚴禁**讀取 `bots/uploaded/Goal_control.py`。
4. **架構與 SDK 同步原則**：
   - 維持「表驅動／單點註冊」模組化架構（`engine/`、`web/art/`、`arena/`），避免散落特例寫死。
   - 只要修改 `engine/` 內的技能池、技能屬性或動作規格，必須執行：
     ```powershell
     python arena\build_sdk.py --sync-competitors
     ```
   - 修改 `web/` 前端 JS 時，記得同步遞增 `web/index.html` 引用處的 `?v=N` 版本參數以破除瀏覽器快取。
5. **回覆與溝通風格**：
   - 以**繁體中文**簡潔回覆；提及工作區檔案時附帶可點擊的 `file:///` 連結（Windows 路徑使用正斜線 `/`）。
   - 不確定 Henry 的需求時先詢問確認，不擅自腦補未要求的條件或架構。
   - 不宣稱未親眼跑過或未親眼看過檔案的結果；測試結果須如實說明範圍與通過／失敗情形。
6. **Windows PowerShell 5.1 環境注意**：
   - 預設終端為 Windows PowerShell 5.1，**不支援** bash 的 `&&` 與 `||` 串接指令，請改用分號 `;` 並檢查 `$LASTEXITCODE` 或 `$?`。

---

## 4. 標準交接格式（YAML Frontmatter + 7 固定區塊）

每次交接寫入 `docs/handoff/LATEST.md` 與 `docs/handoff/history/...` 時，必須完整包含以下 Frontmatter 與 7 個區塊：

```markdown
---
handoff_id: "001"
timestamp: "YYYY-MM-DDTHH:MM:SS+08:00"
from_agent: "antigravity" # 或 "claude"
to_agent: "claude"        # 或 "antigravity"
branch: "main"
head_commit: "<short-sha>"
working_tree: "<clean 或 dirty 摘要>"
server_status: "<stopped 或 running 說明>"
sdk_protocol: "v2.1.0"
---

## 1. 本次交接摘要與鎖定決策
## 2. 近期已完成變更（Commit 與關鍵檔案）
## 3. 已知環境與關鍵檔案地圖
## 4. 關鍵架構不變量與踩坑提醒
## 5. 驗證指令與最近通過結果
## 6. 待辦優先佇列（Next Priorities）
## 7. 本次交接給接手方的特別提醒（如有 CLI 子代理需求可附精簡簡報）
```

---

## 5. 雙向交接 SOP

### A. 交出方檢查清單（`AGY → Claude` 或 `Claude → AGY`）
1. 檢查 `git status --short` 與 `git log -n 5 --oneline`，確認是否有未提交改動。
2. 執行與本次改動相關的驗證指令（如 `python -m tests.test_vertical_combat`、`python -m tests.test_action_replay`、`python -m py_compile`、`node --check`），若未跑完整測試須在交接檔如實註記。
3. 確認沒有遺留非預期背景 `server.py` 寫入日誌（本機玩完應停止背景伺服器）。
4. 寫入新的歷史檔 `docs/handoff/history/YYYY-MM-DD-NNN-<from>-to-<to>.md`，並以完全相同內容更新 `docs/handoff/LATEST.md`。
5. 若仍處於未提交狀態（未奉指示不擅自 commit），在交接摘要明確標註哪些檔案是未提交的新增或修改。

### B. 接手方檢查清單
1. 依序讀取：`CLAUDE.md` → `docs/handoff/PROTOCOL.md`（首次或協議更新時）→ `docs/handoff/LATEST.md`。
2. 在工作區執行 `git status --short` 與 `git log -n 5 --oneline`，核對實際 repo 狀態是否與 `LATEST.md` Frontmatter 一致。
3. 若發現工作區有 `LATEST.md` 未記載的改動或 `head_commit` 不符，先向 Henry 回報或比對 `git diff`，確認後再繼續開發。

---

## 6. CLI 子代理輕量協作約定（省額度原則）

當主力開發方（例如 Claude）需要委派 **Antigravity CLI 子代理**（或反過來委派）執行特定研究、平行檢查或跨模型驗證時，請遵守以下簡報格式，避免子代理重複掃描整座倉庫浪費額度：

1. **明確邊界**：只寫「要處理的問題 / 目標檔案 / 禁止觸碰的檔案」。
2. **附帶上下文**：附上相關函式名稱或行號範圍，讓子代理直接定位。
3. **明確驗收條件**：寫明完成後要跑哪條驗證指令、回傳什麼格式摘要。
4. **權限鎖定**：重申「不得執行 `git commit`、`git push`、重開 `server.py` 或永久刪除檔案」。

### CLI 子代理任務簡報範本
```text
任務目標：<一句話說明目的>
目標檔案：<精確檔案清單>
禁止事項：勿改動目標檔案以外的程式；勿 commit/push/重開 server.py；刪除一律進資源回收桶。
驗收指令：<例如 python -m tests.test_vertical_combat>
回報格式：條列改動位置、驗證指令實際輸出、以及未處理風險（繁體中文）。
```
