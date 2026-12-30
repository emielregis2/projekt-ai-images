@echo off
setlocal
cd /d "%~dp0"
echo AI Images - benchmark modeli, bez wyswietlania obrazow
echo Upewnij sie, ze ComfyUI ma status GOTOWY.
echo.
"C:\work\comfyui-venv\Scripts\python.exe" -B "%~dp0benchmark.py" %*
echo.
echo Wyniki: %~dp0output\benchmark
pause
