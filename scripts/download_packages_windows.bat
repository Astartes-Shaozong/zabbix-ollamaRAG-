@echo off
REM ============================================================
REM 【在有网络的 Windows 电脑上运行此脚本】
REM 下载所有 Python 依赖包到 offline_packages\ 目录
REM ============================================================
REM 前提：本机已安装 Python 3.x 和 pip
REM 使用方法：
REM   1. 双击运行本脚本（或在 cmd 中运行）
REM   2. 下载完成后，将整个 ops-ai\ 目录上传到服务器
REM   3. 可以用 WinSCP 或 xftp 传输
REM ============================================================

setlocal
set SCRIPT_DIR=%~dp0
set OFFLINE_DIR=%SCRIPT_DIR%..\offline_packages

echo ============================================
echo   开始下载 Python 离线依赖包（面向 Rocky Linux 9 x86_64）
echo   目标目录：%OFFLINE_DIR%
echo ============================================

if not exist "%OFFLINE_DIR%" mkdir "%OFFLINE_DIR%"

pip download ^
    fastapi==0.111.0 ^
    uvicorn==0.30.1 ^
    aiohttp==3.9.5 ^
    requests==2.32.3 ^
    pdfplumber==0.11.0 ^
    python-docx==1.1.2 ^
    PyPDF2==3.0.1 ^
    python-multipart==0.0.9 ^
    chromadb==0.5.3 ^
    -d "%OFFLINE_DIR%" ^
    --platform manylinux2014_x86_64 ^
    --python-version 39 ^
    --only-binary=:all:

echo.
echo ============================================
echo   下载完成！请用 WinSCP 或 xftp 将整个
echo   ops-ai\ 目录上传到服务器 /opt/ 目录下
echo ============================================
pause
