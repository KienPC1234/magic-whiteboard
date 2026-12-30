@echo off
chcp 65001 >nul
title AI Classroom
cd /d "%~dp0"
where uv >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Khong tim thay 'uv' trong PATH. Vui long cai dat uv truoc.
    pause
    exit /b 1
)
uv run python tools\desktop_app.py
if errorlevel 1 (
    echo [ERROR] AI Classroom thoat voi loi. Nhan phim bat ky de dong.
    pause
    exit /b 1
)
