@echo off
rem Uruchamia ComfyUI (ROCm, Radeon 8060S). UI: http://127.0.0.1:8188
cd /d C:\work\ComfyUI
call C:\work\comfyui-venv\Scripts\activate.bat
python main.py --listen 127.0.0.1 --port 8188
pause
