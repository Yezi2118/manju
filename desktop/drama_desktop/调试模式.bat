@echo off
rem ============================================================
rem  Debug launcher: keeps the console so you can read live logs.
rem  Written in GBK on purpose - cmd.exe parses .bat in the ANSI
rem  codepage, so UTF-8 Chinese would be mangled into bogus commands.
rem ============================================================
setlocal
cd /d "%~dp0"

set "ROOT=%~dp0.."
set "PY=%ROOT%\python\python.exe"
if not exist "%PY%" set "PY=python"

echo ============================================================
echo  漫剧桌面端 · 调试模式（保留控制台，能看到实时日志）
echo  关闭这个窗口即退出。
echo ============================================================
echo.
"%PY%" "%~dp0app.py" --force-new
echo.
echo 已退出。
pause
