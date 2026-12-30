@echo off
rem Instaluje szybki wezel v4 (comfy_nodes\aig_fast_qwen.py) w ComfyUI. Cofniecie: usun plik z custom_nodes i zrestartuj ComfyUI.
rem Wylaczenie samej precyzji polowicznej: ustaw AIG_FAST_DTYPE=0 przed startem ComfyUI. Calkowite wylaczenie: AIG_FAST_QWEN=0.
set DEST=C:\work\ComfyUI\custom_nodes
copy /Y "%~dp0comfy_nodes\aig_fast_qwen.py" "%DEST%\aig_fast_qwen.py"
if errorlevel 1 (echo BLAD kopiowania & pause & exit /b 1)
echo Zainstalowano. Zrestartuj ComfyUI (start_comfyui.bat), aby wezel zostal wczytany.
pause
