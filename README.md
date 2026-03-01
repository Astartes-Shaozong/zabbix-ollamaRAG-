# Zabbix + Ollama + RAG 自动运维系统

## 环境信息

| 项目 | 配置 |
|------|------|
| Zabbix 服务器 | 192.168.200.13（Rocky Linux 9.0，Zabbix 7.2） |
| Zabbix 访问方式 | 浏览器直接输入 `192.168.200.13`（无 /zabbix 前缀） |
| Zabbix API 端点 | `http://192.168.200.13/api_jsonrpc.php` |
| Zabbix 账号 | Admin / zabbix |
| Ollama 服务器 | 192.168.20.254（RTX 3060，qwen2.5:3b） |
| 支持设备 | 神州数码 CS6200-2800Pro、DCR-2855、DCWS6028 |

---

## 快速部署（共 3 步）

### 第 1 步：上传项目到 Zabbix 服务器

```bash
# 在本地执行（上传 zip 包）
scp ops-ai.zip root@192.168.200.13:/opt/

# SSH 登录服务器
ssh root@192.168.200.13
cd /opt
unzip ops-ai.zip
```

### 第 2 步：一键安装（自动配置清华 pip 源）

```bash
cd /opt/ops-ai
chmod +x install.sh
bash install.sh
# 全程按回车使用默认值即可
```

安装脚本会自动完成：
- 永久配置 pip 清华镜像源
- 安装所有 Python 依赖
- 检测 Zabbix API 和 Ollama 连通性
- 创建 systemd 服务（开机自启）
- 开放防火墙 8000 端口

### 第 3 步：预加载内置知识库 + 上传文档

```bash
# 预加载神州数码设备内置知识
python3 /opt/ops-ai/scripts/preload_kb.py

# 然后浏览器打开 Web UI 上传更多文档
# http://192.168.200.13:8000
```

---

## 在 Ollama 服务器拉取模型

```bash
ssh root@192.168.20.254

# 推理模型（已有则跳过）
ollama pull qwen2.5:3b

# ★ Embedding 模型（RAG 必须）
ollama pull bge-m3

# 确认
ollama list
```

> ⚠️ **Ollama 必须监听 0.0.0.0 才能被 Zabbix 服务器访问：**
> ```bash
> systemctl edit ollama
> # 添加：
> [Service]
> Environment="OLLAMA_HOST=0.0.0.0"
>
> systemctl daemon-reload && systemctl restart ollama
> ss -tlnp | grep 11434  # 确认显示 0.0.0.0:11434
> ```

---

## Zabbix Webhook 配置

登录 Zabbix → 告警 → 媒介类型 → 创建媒介类型

**类型：Webhook**

**参数（Parameters）：**

| 名称 | 值 |
|------|----|
| host | {HOST.NAME} |
| host_ip | {HOST.IP} |
| trigger | {TRIGGER.NAME} |
| severity | {TRIGGER.SEVERITY} |
| value | {ITEM.VALUE} |
| item_key | {ITEM.KEY} |
| event_id | {EVENT.ID} |
| status | {TRIGGER.STATUS} |

**脚本（Script）：**

```javascript
var params = JSON.parse(value);
var req = new HttpRequest();
req.addHeader('Content-Type: application/json');
var resp = req.post(
    'http://192.168.200.13:8000/webhook/zabbix',
    JSON.stringify(params)
);
if (req.getStatus() != 200) {
    throw 'OpsAI 请求失败: ' + resp;
}
return resp;
```

---

## 系统管理

```bash
# 服务状态
systemctl status ops-ai

# 重启
systemctl restart ops-ai

# 实时日志
tail -f /var/log/ops-ai.log

# 健康检查
curl http://192.168.200.13:8000/health

# 手动测试 Webhook（模拟一条交换机 Link down 告警）
curl -X POST http://localhost:8000/webhook/zabbix \
  -H "Content-Type: application/json" \
  -d '{
    "host": "SW1",
    "host_ip": "192.168.1.1",
    "trigger": "Network Generic Device: Interface Ethernet1/0/3(): Link down",
    "severity": "Average",
    "value": "down",
    "item_key": "net.if.status[ifOperStatus.3]",
    "event_id": "99999",
    "status": "PROBLEM"
  }'
```

---

## pip 清华源（手动配置）

```bash
# 永久配置（推荐）
pip3 config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple
pip3 config set global.trusted-host pypi.tuna.tsinghua.edu.cn

# 临时使用（单次）
pip3 install 包名 -i https://pypi.tuna.tsinghua.edu.cn/simple
```

---

## 文件结构

```
/opt/ops-ai/
├── api/
│   ├── main_v2.py          # FastAPI 主服务
│   └── alert_handler.py    # 告警解析 + Prompt 构建
├── rag/
│   ├── retriever.py        # ChromaDB 向量检索
│   ├── ingest.py           # 文档解析分块入库
│   └── zabbix_sync.py      # Zabbix 7.x API 历史同步
├── llm/
│   └── ollama_client.py    # Ollama 推理调用
├── web/
│   └── index.html          # Web UI
├── knowledge_base/
│   ├── digital_china_knowledge.md  # 内置神州数码知识库
│   └── uploads/            # 上传文档存储
├── scripts/
│   └── preload_kb.py       # 知识库预加载
├── chroma_db/              # 向量数据库（自动创建）
├── .env                    # 配置文件（安装时生成）
├── requirements.txt
└── install.sh              # 一键安装脚本
```

---

## 常见问题

**Q：pip 安装慢或失败**
```bash
pip3 config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple
pip3 install -r /opt/ops-ai/requirements.txt
```

**Q：ChromaDB 安装失败**
```bash
dnf install gcc python3-devel -y
pip3 install chromadb -i https://pypi.tuna.tsinghua.edu.cn/simple
```

**Q：Ollama 无法从 Zabbix 服务器访问**
```bash
# 在 Ollama 服务器（192.168.20.254）上
systemctl edit ollama
# 添加 Environment="OLLAMA_HOST=0.0.0.0"
systemctl daemon-reload && systemctl restart ollama
```

**Q：服务启动失败**
```bash
journalctl -u ops-ai -n 50 --no-pager
# 或手动运行查看报错
source /opt/ops-ai/.env && python3 /opt/ops-ai/api/main_v2.py
```

**Q：Zabbix API 返回 404**
```bash
# 测试正确的 API 地址（注意无 /zabbix 前缀）
curl -X POST http://192.168.200.13/api_jsonrpc.php \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","method":"apiinfo.version","params":{},"id":1}'
# 正常返回：{"jsonrpc":"2.0","result":"7.2.x","id":1}
```
