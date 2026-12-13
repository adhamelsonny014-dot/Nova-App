@echo off
rem Teaches NOVA your own products with short videos, then tests them.
rem Close NOVA first: only one program can use the camera.
rem   TEACH_PRODUCTS.bat              record (SPACE record, N skip, U undo, Q quit), then test
rem   TEACH_PRODUCTS.bat --evaluate   only test what is already recorded
cd /d "%~dp0"
set "PY=%~dp001_Application\05_python-env\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" -u 01_Application\03_tools\teach_products.py %*
pause
