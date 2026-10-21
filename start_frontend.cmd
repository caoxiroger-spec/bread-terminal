@echo off
cd /d "%~dp0frontend"
set NODE=C:\Users\htlh\AppData\Local\OpenAI\Codex\runtimes\cua_node\1b23c930bdf84ed6\bin\node.exe
echo Starting frontend dev server on http://localhost:3000 ...
start "" /min cmd /c "%NODE% --max-old-space-size=3072 node_modules/next/dist/bin/next dev -p 3000 > ..\frontend_dev.log 2>&1"
