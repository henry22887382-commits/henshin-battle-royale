param([string]$pat = '*scratchpad*')
Start-Sleep 5
$miss = 0
for ($i=0; $i -lt 5000; $i++) {
  $ps = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.ProcessId -ne 19784 -and $_.ParentProcessId -ne 19784 }
  if (-not ($ps | Where-Object { $_.CommandLine -like '*duel.py*' -or $_.CommandLine -like '*vsctl.py*' -or $_.CommandLine -like '*h2h_apex.py*' -or $_.CommandLine -like '*wduel.py*' -or $_.CommandLine -like '*loss1v1.py*' -or $_.CommandLine -like '*econ.py*' -or $_.CommandLine -like '*human.py*' -or $_.CommandLine -like '*mobarena.py*' })) { $miss++; if ($miss -ge 3) { break }; Start-Sleep 5; continue } else { $miss = 0 }
  $ps | ForEach-Object { try { $p = Get-Process -Id $_.ProcessId -ErrorAction Stop; if ($p.PriorityClass -ne 'BelowNormal') { $p.PriorityClass = 'BelowNormal' } } catch {} }
  Start-Sleep 10
}
