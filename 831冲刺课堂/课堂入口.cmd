@echo off
setlocal
set PYTHONUTF8=1
python -B -X utf8 "%~dp0classroom.py" enter
if errorlevel 1 pause
