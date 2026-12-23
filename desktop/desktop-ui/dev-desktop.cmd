@echo off
REM ══════════════════════════════════════════════════════════════════
REM  漫剧桌面端 · 开发预览（热更新）
REM
REM  做两件事：
REM    1) 起 Vite dev（5273），/api/* 代理到 Python 后端 8760
REM    2) 用 Edge/Chrome 的 --app 模式开一个**无地址栏**窗口
REM       —— 和 `python app.py` 打开的窗口是同一套 chrome，
REM          区别只是页面来自 dev server，改代码即时生效
REM
REM  ⚠️ Python 后端必须先在跑（E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\python app.py）。
REM  ⚠️ 关掉这个黑窗口 = 停掉 dev server，桌面窗口会失去热更新。
REM ══════════════════════════════════════════════════════════════════
setlocal
cd /d "%~dp0"

set PORT=5273
set URL=http://127.0.0.1:%PORT%/ui/?page=storyboard

if not exist node_modules (
  echo [dev] 首次运行，安装依赖...
  call npm install || goto :fail
)

echo [dev] 启动 Vite (%PORT%)...
start "drama-dev" cmd /c "npm run dev -- --host 127.0.0.1 --port %PORT% --strictPort"

echo [dev] 等待端口就绪...
for /l %%i in (1,1,60) do (
  powershell -NoProfile -Command "$c=New-Object Net.Sockets.TcpClient; try{ $c.Connect('127.0.0.1',%PORT%); $c.Close(); exit 0 }catch{ exit 1 }" >nul 2>&1
  if not errorlevel 1 goto :ready
  timeout /t 1 >nul
)
echo [dev] 端口超时，请检查另一窗口里的报错。
goto :fail

:ready
set PROFILE=%LOCALAPPDATA%\drama-desktop\dev-profile
if not exist "%PROFILE%" mkdir "%PROFILE%"

set EDGE=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe
if not exist "%EDGE%" set EDGE=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe
if not exist "%EDGE%" set EDGE=%ProgramFiles%\Google\Chrome\Application\chrome.exe

if not exist "%EDGE%" (
  echo [dev] 没找到 Edge/Chrome，请手动打开 %URL%
  goto :end
)

echo [dev] 打开桌面窗口 %URL%
start "" "%EDGE%" --app=%URL% --user-data-dir="%PROFILE%" --window-size=1680,1000 --no-first-run --no-default-browser-check
goto :end

:fail
echo [dev] 启动失败。
:end
if not defined DRAMA_DEV_NOPAUSE pause
endlocal
