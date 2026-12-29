@echo off
rem Restarts the PoE2 Build Assistant: stops every assistant server of this folder on port 8766 (only this
rem tool's own Python, also a second one that was started by mistake) and starts it again with start.cmd.
rem The start.cmd window goes first: cmd reads a batch file while it runs, so a window left over from an older
rem start.cmd could otherwise carry on with the changed file and start another server.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$root = (Resolve-Path .).Path.TrimEnd('\') + '\';" ^
  "function Stop-Assistants {" ^
  "  $mine = @(Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^pythonw?\.exe$' -and $_.CommandLine -match 'poe2_assistant' -and $_.CommandLine -match '--serve' -and $_.CommandLine -notmatch '--port\s+(?!8766\b)\d+' -and $_.ExecutablePath -and $_.ExecutablePath.StartsWith($root, [StringComparison]::OrdinalIgnoreCase) });" ^
  "  foreach ($p in $mine) {" ^
  "    $parent = Get-CimInstance Win32_Process -Filter \"ProcessId=$($p.ParentProcessId)\";" ^
  "    if ($parent -and $parent.Name -eq 'cmd.exe' -and $parent.CommandLine -match '\bstart\.cmd') { Stop-Process -Id $parent.ProcessId -Force -ErrorAction SilentlyContinue };" ^
  "    Write-Host ('Stopping the assistant (process ' + $p.ProcessId + ')');" ^
  "    Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue;" ^
  "  };" ^
  "  return $mine.Count" ^
  "};" ^
  "for ($round = 0; $round -lt 3 -and (Stop-Assistants) -gt 0; $round++) {" ^
  "  for ($i = 0; $i -lt 20 -and (Get-NetTCPConnection -LocalPort 8766 -State Listen -ErrorAction SilentlyContinue); $i++) { Start-Sleep -Milliseconds 250 }" ^
  "};" ^
  "$c = Get-NetTCPConnection -LocalPort 8766 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1;" ^
  "if ($c) { $o = Get-CimInstance Win32_Process -Filter \"ProcessId=$($c.OwningProcess)\"; Write-Host ('Port 8766 is used by ' + $o.Name + ' (' + $o.ExecutablePath + '), not by this assistant. Not stopped.'); exit 1 };" ^
  "exit 0"
if errorlevel 1 (
  pause
  exit /b 1
)
rem In its own window, so the server keeps running when this was started without a console
rem (e.g. from a script or a scheduled task) or when this window closes
rem Without opening the browser again: open pages (tabs, widgets) reconnect by themselves
echo Starting the assistant in a new window.
start "PoE2 Build Assistant" "%~dp0start.cmd" --no-browser
