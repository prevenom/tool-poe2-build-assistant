@echo off
rem Starts the PoE2 Build Assistant and opens it in the browser (start.cmd --no-browser: without the browser).
cd /d "%~dp0"
if not exist python\python.exe (
  echo Run setup.cmd first.
  pause
  exit /b 1
)
rem Opens the browser, except with --no-browser (restart.cmd: the open pages follow the server by themselves)
if /i not "%~1"=="--no-browser" start "" cmd /c "timeout /t 4 /nobreak >nul & start http://127.0.0.1:8766"
python\python.exe -m poe2_assistant --serve
pause
