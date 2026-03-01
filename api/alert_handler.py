"""
告警处理器 - 解析 Zabbix Webhook，调用 RAG + Ollama 生成解决方案
"""
import json
import uuid
import logging
from datetime import datetime
from typing import Optional
from collections import deque

logger = logging.getLogger(__name__)

# 告警严重性映射
SEVERITY_MAP = {
    "0": "未分类",
    "1": "信息",
    "2": "警告",
    "3": "一般严重",
    "4": "严重",
    "5": "灾难",
    "not classified": "未分类",
    "information": "信息",
    "warning": "警告",
    "average": "一般严重",
    "high": "严重",
    "disaster": "灾难"
}

# 告警类型识别规则（用于精准检索）
ALERT_PATTERNS = {
    "link_down": {
        "keywords": ["link down", "interface", "ethernet"],
        "category": "network",
        "search_query": "网络接口 link down 端口断开 解决方案"
    },
    "half_duplex": {
        "keywords": ["half-duplex", "half duplex", "duplex"],
        "category": "network",
        "search_query": "网络接口半双工模式 duplex mismatch 解决方案"
    },
    "cpu_high": {
        "keywords": ["cpu", "processor", "utilization"],
        "category": "server",
        "search_query": "CPU 利用率过高 处理方法"
    },
    "memory_high": {
        "keywords": ["memory", "ram", "swap"],
        "category": "server",
        "search_query": "内存不足 内存使用率高 解决方案"
    },
    "disk_full": {
        "keywords": ["disk", "filesystem", "space", "inode"],
        "category": "server",
        "search_query": "磁盘空间不足 文件系统满 解决方案"
    },
    "service_down": {
        "keywords": ["service", "process", "not running", "unavailable"],
        "category": "server",
        "search_query": "服务宕机 进程不存在 重启服务"
    },
    "package_changed": {
        "keywords": ["installed packages", "package"],
        "category": "os",
        "search_query": "Linux 软件包变更 安全审计"
    },
    "version_changed": {
        "keywords": ["version", "has changed"],
        "category": "software",
        "search_query": "软件版本升级 版本变更"
    },
    "ping_failed": {
        "keywords": ["ping", "icmp", "unreachable", "no response"],
        "category": "network",
        "search_query": "主机不可达 ping失败 网络连通性"
    }
}

class AlertHandler:
    def __init__(self, rag_retriever, ollama_client):
        self.rag = rag_retriever
        self.ollama = ollama_client
        self.history = deque(maxlen=200)  # 内存中保留最近200条
        self.feedback_store = {}
    
    def parse_alert(self, webhook_body: dict) -> dict:
        """解析 Zabbix Webhook 数据为结构化告警"""
        # Zabbix Webhook 字段提取（兼容多种格式）
        alert = {
            "id": str(uuid.uuid4()),
            "timestamp": datetime.now().isoformat(),
            "host": webhook_body.get("host", webhook_body.get("HOST", "未知主机")),
            "host_ip": webhook_body.get("host_ip", webhook_body.get("HOSTIP", "")),
            "trigger": webhook_body.get("trigger", webhook_body.get("TRIGGER", 
                        webhook_body.get("problem", ""))),
            "severity": webhook_body.get("severity", webhook_body.get("SEVERITY", "未知")),
            "value": webhook_body.get("value", webhook_body.get("VALUE", "")),
            "item_key": webhook_body.get("item_key", webhook_body.get("ITEMKEY", "")),
            "event_id": webhook_body.get("event_id", webhook_body.get("EVENTID", "")),
            "status": webhook_body.get("status", "PROBLEM"),
            "raw": webhook_body
        }
        
        # 标准化严重性
        sev = alert["severity"].lower()
        alert["severity_cn"] = SEVERITY_MAP.get(sev, SEVERITY_MAP.get(alert["severity"], alert["severity"]))
        
        # 识别告警类型
        trigger_lower = alert["trigger"].lower()
        alert["alert_type"] = "unknown"
        alert["search_query"] = alert["trigger"]
        
        for pattern_name, pattern in ALERT_PATTERNS.items():
            if any(kw in trigger_lower for kw in pattern["keywords"]):
                alert["alert_type"] = pattern_name
                alert["search_query"] = pattern["search_query"]
                alert["category"] = pattern.get("category", "general")
                break
        
        return alert
    
    async def process_alert(self, webhook_body: dict) -> dict:
        """完整处理告警流程"""
        alert = self.parse_alert(webhook_body)
        
        logger.info(f"处理告警 [{alert['id']}]: {alert['host']} - {alert['trigger']}")
        
        # 构建检索查询（多维度）
        search_queries = [
            alert["search_query"],
            f"{alert['host']} {alert['trigger']}",
            alert["trigger"]
        ]
        
        # RAG 检索
        all_contexts = []
        seen_ids = set()
        for query in search_queries[:2]:  # 避免过多检索
            contexts = self.rag.search(query, top_k=3)
            for ctx in contexts:
                ctx_id = ctx.get("id", ctx.get("content", "")[:50])
                if ctx_id not in seen_ids:
                    all_contexts.append(ctx)
                    seen_ids.add(ctx_id)
        
        # 去重，保留最相关的5条
        contexts = all_contexts[:5]
        
        # 构建 Prompt
        prompt = self._build_prompt(alert, contexts)
        
        # 调用 Ollama
        solution = await self.ollama.generate_solution(prompt, contexts=[])
        
        result = {
            "alert_id": alert["id"],
            "alert": alert,
            "contexts_count": len(contexts),
            "solution": solution,
            "timestamp": alert["timestamp"]
        }
        
        # 保存到历史
        self.history.appendleft(result)
        
        logger.info(f"告警 [{alert['id']}] 处理完成，检索到 {len(contexts)} 条相关知识")
        
        return result
    
    def _build_prompt(self, alert: dict, contexts: list) -> str:
        """构建 Ollama Prompt"""
        
        # 知识库上下文
        context_text = ""
        if contexts:
            context_text = "\n\n【参考知识库】\n"
            for i, ctx in enumerate(contexts, 1):
                content = ctx.get("content", ctx.get("text", ""))
                source = ctx.get("metadata", {}).get("source", ctx.get("source", ""))
                context_text += f"\n[知识{i}]{f' 来源:{source}' if source else ''}\n{content}\n"
        else:
            context_text = "\n\n【参考知识库】\n暂无相关历史记录，请根据通用运维知识进行分析。\n"
        
        # 设备信息（神州数码设备）
        device_info = ""
        host = alert.get("host", "")
        if "sw" in host.lower() or "switch" in host.lower():
            device_info = "设备类型：神州数码交换机（可能是 CS6200-2800Pro 系列）"
        elif "router" in host.lower() or "rt" in host.lower():
            device_info = "设备类型：神州数码路由器（可能是 DCR-2855 系列）"
        elif "ap" in host.lower() or "wlan" in host.lower() or "dcws" in host.lower():
            device_info = "设备类型：神州数码无线控制器（DCWS6028）"
        
        prompt = f"""你是一名专业的网络运维工程师，请根据以下 Zabbix 告警信息和知识库内容，提供详细的排查和解决方案。

【告警信息】
主机名称：{alert.get('host', '未知')}
主机IP：{alert.get('host_ip', '未知')}
告警内容：{alert.get('trigger', '未知')}
严重级别：{alert.get('severity_cn', alert.get('severity', '未知'))}
告警值：{alert.get('value', '未知')}
监控项：{alert.get('item_key', '未知')}
{device_info}
{context_text}

请按以下格式输出（使用中文）：

## 告警分析
[简要说明这个告警的含义和可能原因，2-3句话]

## 排查步骤
[给出具体的排查命令和步骤，对于网络设备给出CLI命令，对于Linux服务器给出Shell命令]

## 解决方案
[给出具体的修复操作，按优先级排列]

## 预防措施
[给出1-2条长期优化建议]
"""
        return prompt
    
    def get_history(self, limit: int = 20) -> list:
        """获取告警处理历史"""
        return list(self.history)[:limit]
    
    async def save_feedback(self, alert_id: str, useful: bool, comment: str = "") -> dict:
        """保存反馈，有效的解决方案回流到知识库"""
        self.feedback_store[alert_id] = {
            "useful": useful,
            "comment": comment,
            "timestamp": datetime.now().isoformat()
        }
        
        # 如果反馈有效，将告警+解决方案写入知识库
        if useful:
            for item in self.history:
                if item.get("alert_id") == alert_id:
                    alert = item.get("alert", {})
                    solution = item.get("solution", "")
                    
                    knowledge_text = f"""
告警类型：{alert.get('trigger', '')}
主机：{alert.get('host', '')}
解决方案：
{solution}
"""
                    # 回写知识库
                    await self.rag.add_text(
                        text=knowledge_text,
                        metadata={
                            "source": "feedback",
                            "alert_id": alert_id,
                            "host": alert.get("host", ""),
                            "trigger": alert.get("trigger", ""),
                            "timestamp": datetime.now().isoformat(),
                            "category": alert.get("category", "general")
                        }
                    )
                    logger.info(f"告警 [{alert_id}] 解决方案已回流知识库")
                    break
        
        return {"status": "ok", "message": "反馈已保存" + ("，有效方案已入库" if useful else "")}
