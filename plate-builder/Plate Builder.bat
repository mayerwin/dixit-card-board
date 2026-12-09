@echo off
rem Dixit plate builder: pick parts, get checked print-ready plates (opens in the browser).
cd /d "%~dp0"
py -3 server.py
pause
