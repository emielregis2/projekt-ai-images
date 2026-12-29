@echo off
rem Skrot: gen.bat "opis obrazu" [--n 4] [--model chroma] [--no-llm] [--seed 123]
"C:\work\comfyui-venv\Scripts\python.exe" "%~dp0generate.py" %*
