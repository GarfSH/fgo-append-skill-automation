@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" fgo_skill_max.py %*
) else (
    python fgo_skill_max.py %*
)
if "%~1"=="" pause
