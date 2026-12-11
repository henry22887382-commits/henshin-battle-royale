# 《變身大亂鬥》6 人配對種子輪換積分賽一鍵開打腳本
# 用法（在專案根目錄或 competitors 目錄執行）：
#   powershell -ExecutionPolicy Bypass -File competitors\run_tournament.ps1
# 可帶參數調整組數與模式：
#   powershell -ExecutionPolicy Bypass -File competitors\run_tournament.ps1 -Seeds 5 -Mode COMPACT

param(
    [int]$Seeds = 5,
    [ValidateSet("COMPACT", "STANDARD")]
    [string]$Mode = "COMPACT",
    [string]$Out = "tournament_report.json"
)

$Root = Split-Path -Parent $PSScriptRoot
Push-Location $Root
try {
    python arena\tournament.py `
        --bots `
            competitors\neon\submission\bot.py `
            competitors\gremini\submission\bot.py `
            competitors\opus\submission\bot.py `
            competitors\sonnet\submission\bot.py `
            competitors\6.2sol\submission\bot.py `
            competitors\strong_bot\submission\bot.py `
        --seeds $Seeds `
        --mode $Mode `
        --out $Out
} finally {
    Pop-Location
}
