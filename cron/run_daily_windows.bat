@echo off
REM Windows alternative to GitHub Actions / cron.
REM Register once (runs every day at 08:30):
REM   schtasks /Create /SC DAILY /ST 08:30 /TN "DeniShorts" /TR "\"%~f0\""
chcp 65001 >nul
cd /d "%~dp0.."
if exist .env for /f "usebackq eol=# tokens=1,* delims==" %%A in (".env") do set "%%A=%%B"
if not exist logs mkdir logs
set PYTHONUTF8=1
for %%P in (avdija wolf) do .venv\Scripts\python.exe check_deni_game.py --player %%P --no-upload %* >> "logs\daily.log" 2>&1
