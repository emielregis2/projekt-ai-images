@echo off
rem Uruchamia serwer API LM Studio (http://127.0.0.1:1234/v1)
"%USERPROFILE%\.lmstudio\bin\lms.exe" server start
"%USERPROFILE%\.lmstudio\bin\lms.exe" ls
echo.
echo Zaladuj model jezykowy np.: lms load nazwa-modelu --gpu max
pause
