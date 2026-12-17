@echo off
rem Uruchamia ComfyUI (ROCm, Radeon 8060S). UI: http://127.0.0.1:8188
rem --disable-mmap: zalecane dla Strix Halo (mapowanie pamieci >64 GB bywa bardzo wolne); usun, jesli ladowanie modeli sie pogorszy.
cd /d C:\work\ComfyUI
call C:\work\comfyui-venv\Scripts\activate.bat
python main.py --listen 127.0.0.1 --port 8188 --disable-mmap
pause
