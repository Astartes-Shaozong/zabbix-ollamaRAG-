#!/bin/bash
# ============================================================
# Zabbix + Ollama + RAG 自动运维系统 - 一键安装脚本
# Rocky Linux 9 / Python 3.x / pip 清华镜像源
# ============================================================
set -e

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'
BLUE='\033[0;34m'; CYAN='\033[0;36m'; NC='\033[0m'

INSTALL_DIR="/opt/ops-ai"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TSINGHUA="https://pypi.tuna.tsinghua.edu.cn/simple"

log()  { echo -e "${GREEN}[✓]${NC} $1"; }
warn() { echo -e "${YELLOW}[!]${NC} $1"; }
err()  { echo -e "${RED}[✗]${NC} $1"; exit 1; }
info() { echo -e "${BLUE}[→]${NC} $1"; }
step() { echo -e "\n${CYAN}━━━ $1 ━━━${NC}"; }

echo -e "\n${CYAN}╔══════════════════════════════════════════╗
║   Zabbix AI 自动运维系统 - 安装向导      ║
╚══════════════════════════════════════════╝${NC}\n"

# ── Step 0：检查 root ────────────────────
[[ $EUID -ne 0 ]] && err "请用 root 执行：sudo bash install.sh"

# ── Step 1：检查 Python ──────────────────
step "Step 1: 检查 Python 环境"
command -v python3 &>/dev/null || err "未找到 python3，请先执行：dnf install python3 python3-pip -y"
PY_VER=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
log "Python 版本：$PY_VER"
command -v pip3 &>/dev/null || { info "安装 pip3..."; dnf install python3-pip -y; }
log "pip3 已就绪"

# ── Step 2：配置清华源（永久）───────────
step "Step 2: 配置 pip 清华镜像源（永久）"
info "升级 pip..."
python3 -m pip install --upgrade pip -i "$TSINGHUA" --quiet 2>&1 | grep -v "^$" || true
pip3 config set global.index-url "$TSINGHUA"
pip3 config set global.trusted-host "pypi.tuna.tsinghua.edu.cn"
log "清华源已永久配置：$TSINGHUA"

# ── Step 3：创建目录 ─────────────────────
step "Step 3: 创建目录结构"
mkdir -p "$INSTALL_DIR"/{knowledge_base/uploads,chroma_db,logs}
log "目录已创建：$INSTALL_DIR"

# ── Step 4：复制项目文件 ─────────────────
step "Step 4: 复制项目文件"
rsync -a --exclude='offline_packages' --exclude='__pycache__' \
    --exclude='*.pyc' --exclude='.env' \
    "$SCRIPT_DIR/" "$INSTALL_DIR/" 2>/dev/null || \
    cp -r "$SCRIPT_DIR"/* "$INSTALL_DIR/"
touch "$INSTALL_DIR"/api/__init__.py \
      "$INSTALL_DIR"/rag/__init__.py \
      "$INSTALL_DIR"/llm/__init__.py
log "文件已复制到 $INSTALL_DIR"

# ── Step 5：安装编译工具 + Python 依赖 ──
step "Step 5: 安装 Python 依赖（清华源 + 自动跳过冲突）"

# chroma-hnswlib 需要 gcc 编译，先确保编译工具已安装
info "检查编译工具（gcc / python3-devel）..."
if ! command -v gcc &>/dev/null; then
    info "安装 gcc gcc-c++ python3-devel..."
    dnf install -y gcc gcc-c++ python3-devel 2>&1 | tail -3
    log "编译工具安装完成"
else
    log "gcc 已存在：$(gcc --version | head -1)"
fi

info "正在安装 Python 依赖，首次约需 5~10 分钟，请耐心等待..."

pip3 install \
    fastapi==0.111.0 \
    "uvicorn[standard]==0.30.1" \
    aiohttp==3.9.5 \
    pdfplumber==0.11.0 \
    python-docx==1.1.2 \
    PyPDF2==3.0.1 \
    python-multipart==0.0.9 \
    chromadb==0.5.3 \
    requests \
    -i "$TSINGHUA" \
    --trusted-host pypi.tuna.tsinghua.edu.cn \
    --ignore-installed \
    2>&1 | grep -E "(Successfully installed|already satisfied|ERROR|Building wheel|error:)" || true

log "依赖安装阶段完成"

# 验证关键包，失败则强制重试
info "验证关键依赖..."
if python3 -c "import fastapi, chromadb, aiohttp, pdfplumber" 2>/dev/null; then
    log "关键依赖验证通过 ✓"
else
    warn "验证失败，强制重试安装..."
    pip3 install fastapi "uvicorn[standard]" chromadb aiohttp pdfplumber \
        python-docx PyPDF2 python-multipart requests \
        -i "$TSINGHUA" --ignore-installed 2>&1 | tail -5 || true

    if python3 -c "import fastapi, chromadb, aiohttp, pdfplumber" 2>/dev/null; then
        log "重试成功，关键依赖验证通过 ✓"
    else
        err "依赖安装失败！错误原因请看上方日志。
常见解决：dnf install -y gcc gcc-c++ python3-devel 后重新运行 bash install.sh"
    fi
fi

# ── Step 6：交互配置 ─────────────────────
step "Step 6: 配置参数（直接回车使用默认值）"
echo ""
read -rp "  Zabbix 地址   [http://192.168.200.13]: " ZABBIX_URL
ZABBIX_URL=${ZABBIX_URL:-"http://192.168.200.13"}
read -rp "  Zabbix 用户名 [Admin]: " ZABBIX_USER
ZABBIX_USER=${ZABBIX_USER:-"Admin"}
read -rsp "  Zabbix 密码   [zabbix]: " ZABBIX_PASSWORD
ZABBIX_PASSWORD=${ZABBIX_PASSWORD:-"zabbix"}
echo ""
read -rp "  Ollama 地址   [http://192.168.20.254:11434]: " OLLAMA_URL
OLLAMA_URL=${OLLAMA_URL:-"http://192.168.20.254:11434"}
echo ""

cat > "$INSTALL_DIR/.env" << EOF
# Zabbix（浏览器直接输入 IP，不带 /zabbix 路径）
ZABBIX_URL=${ZABBIX_URL}
ZABBIX_USER=${ZABBIX_USER}
ZABBIX_PASSWORD=${ZABBIX_PASSWORD}
# Ollama
OLLAMA_URL=${OLLAMA_URL}
LLM_MODEL=qwen2.5:3b
EMBED_MODEL=bge-m3
# 存储
CHROMA_DIR=${INSTALL_DIR}/chroma_db
EOF
log "配置已写入 $INSTALL_DIR/.env"

# ── Step 7：连通性检测 ───────────────────
step "Step 7: 连通性检测"

info "检测 Zabbix API（$ZABBIX_URL/api_jsonrpc.php）..."
ZBX=$(curl -sf --max-time 8 -X POST "$ZABBIX_URL/api_jsonrpc.php" \
    -H "Content-Type: application/json" \
    -d '{"jsonrpc":"2.0","method":"apiinfo.version","params":{},"id":1}' 2>/dev/null || echo "FAIL")
if echo "$ZBX" | grep -q '"result"'; then
    VER=$(echo "$ZBX" | python3 -c "import sys,json; print(json.load(sys.stdin).get('result','?'))" 2>/dev/null)
    log "Zabbix API 正常，版本：$VER"
else
    warn "Zabbix API 未响应，请确认地址或稍后手动测试：curl -X POST $ZABBIX_URL/api_jsonrpc.php -H 'Content-Type: application/json' -d '{\"jsonrpc\":\"2.0\",\"method\":\"apiinfo.version\",\"params\":{},\"id\":1}'"
fi

info "检测 Ollama（$OLLAMA_URL）..."
if curl -sf --max-time 8 "$OLLAMA_URL/api/tags" > /dev/null 2>&1; then
    MODELS=$(curl -s "$OLLAMA_URL/api/tags" | python3 -c \
        "import sys,json; d=json.load(sys.stdin); print(', '.join(m['name'] for m in d.get('models',[])))" 2>/dev/null)
    log "Ollama 正常，已有模型：${MODELS:-（无）}"
    echo "$MODELS" | grep -q "bge-m3"     || warn "⚠  请在 Ollama 服务器执行：ollama pull bge-m3"
    echo "$MODELS" | grep -q "qwen2.5:3b" || warn "⚠  请在 Ollama 服务器执行：ollama pull qwen2.5:3b"
else
    warn "Ollama 无法访问，请确认 Ollama 已监听 0.0.0.0（修改 OLLAMA_HOST=0.0.0.0）"
fi

# ── Step 8：Systemd 服务 ─────────────────
step "Step 8: 创建 systemd 服务"
cat > /etc/systemd/system/ops-ai.service << EOF
[Unit]
Description=Zabbix AI 自动运维系统
After=network.target
StartLimitIntervalSec=60
StartLimitBurst=3

[Service]
Type=simple
WorkingDirectory=${INSTALL_DIR}
EnvironmentFile=${INSTALL_DIR}/.env
ExecStart=/usr/bin/python3 ${INSTALL_DIR}/api/main_v2.py
Restart=always
RestartSec=10
StandardOutput=append:/var/log/ops-ai.log
StandardError=append:/var/log/ops-ai.log

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable ops-ai.service
log "systemd 服务已创建并设置开机自启"

# ── Step 9：防火墙 ───────────────────────
step "Step 9: 防火墙配置"
if command -v firewall-cmd &>/dev/null && systemctl is-active --quiet firewalld; then
    firewall-cmd --permanent --add-port=8000/tcp &>/dev/null && \
    firewall-cmd --reload &>/dev/null && log "防火墙端口 8000 已开放" || \
    warn "防火墙配置失败，请手动：firewall-cmd --permanent --add-port=8000/tcp && firewall-cmd --reload"
else
    warn "firewalld 未运行，跳过防火墙配置（若已禁用防火墙可忽略此提示）"
fi

# ── Step 10：启动服务 ────────────────────
step "Step 10: 启动服务"
systemctl start ops-ai.service
sleep 5

if systemctl is-active --quiet ops-ai.service; then
    log "ops-ai 服务启动成功！"
    sleep 2
    HEALTH=$(curl -sf --max-time 5 http://localhost:8000/health 2>/dev/null || echo "等待中...")
    log "健康检查：$HEALTH"
else
    warn "服务启动失败，检查原因并自动修复..."
    # 检查是否 ModuleNotFoundError
    if journalctl -u ops-ai -n 10 --no-pager 2>/dev/null | grep -q "ModuleNotFoundError"; then
        warn "检测到缺少 Python 模块，自动重新安装依赖..."
        pip3 install fastapi "uvicorn[standard]" chromadb aiohttp pdfplumber \
            python-docx PyPDF2 python-multipart requests \
            -i "$TSINGHUA" --ignore-installed 2>&1 | tail -5
        info "重新启动服务..."
        systemctl restart ops-ai.service
        sleep 5
        if systemctl is-active --quiet ops-ai.service; then
            log "自动修复成功！ops-ai 服务已正常运行 ✓"
            HEALTH=$(curl -sf --max-time 5 http://localhost:8000/health 2>/dev/null || echo "启动中...")
            log "健康检查：$HEALTH"
        else
            warn "修复后仍失败，完整日志："
            journalctl -u ops-ai -n 20 --no-pager
        fi
    else
        warn "服务启动失败，完整错误日志："
        journalctl -u ops-ai -n 20 --no-pager
    fi
fi

# ── Step 11：自动预加载内置知识库 ───────
step "Step 11: 预加载内置知识库"
if systemctl is-active --quiet ops-ai.service; then
    if python3 "$INSTALL_DIR/scripts/preload_kb.py" 2>&1 | tail -6; then
        log "内置知识库预加载完成 ✓"
    else
        warn "预加载失败，稍后可手动执行：python3 $INSTALL_DIR/scripts/preload_kb.py"
    fi
else
    warn "服务未运行，跳过预加载。修复服务后手动执行：python3 $INSTALL_DIR/scripts/preload_kb.py"
fi

# ── Step 12：自动配置 Zabbix Webhook ───
step "Step 12: 自动配置 Zabbix Webhook"
if systemctl is-active --quiet ops-ai.service; then
    info "正在调用 Zabbix API 自动完成 Webhook 配置..."
    export ZABBIX_URL ZABBIX_USER ZABBIX_PASSWORD
    export OPSAI_HOST=$(hostname -I | awk '{print $1}')
    export OPSAI_PORT="8000"
    if python3 "$INSTALL_DIR/scripts/setup_zabbix_webhook.py"; then
        log "Zabbix Webhook 自动配置成功 ✓"
    else
        warn "Webhook 自动配置失败，稍后可手动执行："
        echo "  export ZABBIX_URL=$ZABBIX_URL ZABBIX_USER=$ZABBIX_USER ZABBIX_PASSWORD=$ZABBIX_PASSWORD"
        echo "  python3 $INSTALL_DIR/scripts/setup_zabbix_webhook.py"
    fi
else
    warn "服务未运行，跳过 Webhook 配置。服务正常后执行："
    echo "  python3 $INSTALL_DIR/scripts/setup_zabbix_webhook.py"
fi

# ── 完成提示 ────────────────────────────
LOCAL_IP=$(hostname -I | awk '{print $1}')
echo -e "\n${CYAN}╔══════════════════════════════════════════════════════╗
║  ✅ 安装完成！                                        ║
╠══════════════════════════════════════════════════════╣${NC}"
echo -e "${CYAN}║${NC}  Web UI  ：${GREEN}http://${LOCAL_IP}:8000${NC}"
echo -e "${CYAN}║${NC}  Webhook ：${GREEN}http://${LOCAL_IP}:8000/webhook/zabbix${NC}"
echo -e "${CYAN}║${NC}  健康检查：${GREEN}http://${LOCAL_IP}:8000/health${NC}"
echo -e "${CYAN}╠══════════════════════════════════════════════════════╣${NC}"
echo -e "${CYAN}║${NC}  服务管理：systemctl status/restart ops-ai"
echo -e "${CYAN}║${NC}  查看日志：tail -f /var/log/ops-ai.log"
echo -e "${CYAN}╠══════════════════════════════════════════════════════╣${NC}"
echo -e "${CYAN}║${NC}  服务已就绪，可选操作："
echo -e "${CYAN}║${NC}  重新配置 Webhook：${YELLOW}python3 ${INSTALL_DIR}/scripts/setup_zabbix_webhook.py${NC}"
echo -e "${CYAN}║${NC}  重新预加载知识库：${YELLOW}python3 ${INSTALL_DIR}/scripts/preload_kb.py${NC}"
echo -e "${CYAN}╚══════════════════════════════════════════════════════╝${NC}\n"
