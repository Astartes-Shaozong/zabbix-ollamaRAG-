#!/bin/bash
# ============================================================
# 【在有网络的电脑上运行此脚本】
# 下载所有 Python 依赖包到 offline_packages/ 目录
# 然后把整个 ops-ai/ 文件夹传到服务器即可离线安装
# ============================================================
# 使用方法：
#   1. 在有网络的 Linux/Mac/Windows(WSL) 上执行本脚本
#   2. 执行：bash download_packages.sh
#   3. 下载完成后，将整个 ops-ai/ 目录（含 offline_packages/）
#      上传到 Zabbix 服务器：
#      scp -r ops-ai/ root@192.168.200.13:/opt/
#   4. 在服务器上执行：bash /opt/ops-ai/install.sh
# ============================================================

set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OFFLINE_DIR="$(dirname "$SCRIPT_DIR")/offline_packages"

echo "============================================"
echo "  开始下载 Python 离线依赖包"
echo "  目标目录：$OFFLINE_DIR"
echo "============================================"

mkdir -p "$OFFLINE_DIR"

# 检测 Python 版本（尽量与服务器一致，Rocky Linux 9 默认 Python 3.9）
PY_VER=$(python3 -c "import sys; print(f'{sys.version_info.major}{sys.version_info.minor}')")
echo "当前 Python 版本：$PY_VER"
echo ""

pip3 download \
    fastapi==0.111.0 \
    uvicorn==0.30.1 \
    aiohttp==3.9.5 \
    requests==2.32.3 \
    pdfplumber==0.11.0 \
    python-docx==1.1.2 \
    PyPDF2==3.0.1 \
    python-multipart==0.0.9 \
    chromadb==0.5.3 \
    -d "$OFFLINE_DIR" \
    --platform manylinux2014_x86_64 \
    --python-version 39 \
    --only-binary=:all: \
    2>&1

echo ""
echo "============================================"
TOTAL=$(ls "$OFFLINE_DIR" | wc -l)
SIZE=$(du -sh "$OFFLINE_DIR" | cut -f1)
echo "  ✅ 下载完成！共 $TOTAL 个包，大小约 $SIZE"
echo "  离线包位置：$OFFLINE_DIR"
echo "============================================"
echo ""
echo "下一步：将整个 ops-ai/ 目录上传到服务器："
echo "  scp -r $(dirname "$SCRIPT_DIR")/ root@192.168.200.13:/opt/"
echo ""
