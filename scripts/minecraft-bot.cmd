@echo off
setlocal
pushd "C:\Projects\Minecraft bot"
".venv\Scripts\python.exe" -m minecraft_bot %*
set EXIT_CODE=%ERRORLEVEL%
popd
exit /b %EXIT_CODE%
