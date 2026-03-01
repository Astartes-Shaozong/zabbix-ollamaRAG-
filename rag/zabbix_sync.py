"""
Zabbix API 历史告警同步 - 将历史告警+处理记录入库 RAG
适配 Zabbix 7.x（无 /zabbix 路径前缀，使用 Bearer Token 认证）
"""
import os
import logging
import aiohttp
from datetime import datetime, timedelta
from typing import List, Dict

logger = logging.getLogger(__name__)

# 你的 Zabbix：浏览器输入 192.168.200.13 直接进入，URL 不带 /zabbix
ZABBIX_URL = os.getenv("ZABBIX_URL", "http://192.168.200.13")
ZABBIX_USER = os.getenv("ZABBIX_USER", "Admin")
ZABBIX_PASSWORD = os.getenv("ZABBIX_PASSWORD", "zabbix")
API_ENDPOINT = "/api_jsonrpc.php"


class ZabbixHistorySync:
    def __init__(self, retriever):
        self.retriever = retriever
        self.token = None

    def _api_url(self):
        return f"{ZABBIX_URL}{API_ENDPOINT}"

    async def _get_token(self, session) -> str:
        """获取 Zabbix API Token（Zabbix 7.x user.login 仍然支持）"""
        payload = {
            "jsonrpc": "2.0",
            "method": "user.login",
            "params": {"username": ZABBIX_USER, "password": ZABBIX_PASSWORD},
            "id": 1
        }
        try:
            async with session.post(
                self._api_url(), json=payload,
                timeout=aiohttp.ClientTimeout(total=15)
            ) as resp:
                if resp.status != 200:
                    raise Exception(f"HTTP {resp.status}: {await resp.text()}")
                data = await resp.json(content_type=None)
                if "error" in data:
                    raise Exception(f"登录失败: {data['error'].get('data', data['error'])}")
                token = data.get("result", "")
                if not token:
                    raise Exception("返回 token 为空")
                logger.info("Zabbix API 登录成功")
                return token
        except aiohttp.ClientConnectorError:
            raise Exception(f"无法连接 Zabbix ({self._api_url()})，检查 IP 和防火墙")

    async def _api_call(self, session, method: str, params: dict):
        """调用 Zabbix JSON-RPC API（Zabbix 7.x 用 Bearer Token）"""
        payload = {"jsonrpc": "2.0", "method": method, "params": params, "id": 1}
        headers = {"Authorization": f"Bearer {self.token}"}
        async with session.post(
            self._api_url(), json=payload, headers=headers,
            timeout=aiohttp.ClientTimeout(total=30)
        ) as resp:
            data = await resp.json(content_type=None)
            if "error" in data:
                raise Exception(f"API [{method}] 错误: {data['error']}")
            return data.get("result", [])

    async def sync(self, days: int = 30) -> int:
        """同步有处理记录的历史告警入库"""
        time_from = int((datetime.now() - timedelta(days=days)).timestamp())
        async with aiohttp.ClientSession() as session:
            self.token = await self._get_token(session)
            logger.info(f"同步最近 {days} 天已处理告警...")
            try:
                events = await self._api_call(session, "event.get", {
                    "output": ["eventid", "clock", "name", "severity", "acknowledged"],
                    "selectAcknowledges": ["clock", "message", "action"],
                    "selectHosts": ["host", "ip"],
                    "selectRelatedObject": ["description", "comments"],
                    "value": 0, "time_from": time_from,
                    "acknowledged": True,
                    "sortfield": "clock", "sortorder": "DESC", "limit": 500
                })
            except Exception as e:
                logger.error(f"拉取告警失败: {e}")
                return 0

            texts, metadatas = [], []
            for event in events:
                hosts = event.get("hosts", [])
                host_name = hosts[0].get("host", "未知") if hosts else "未知"
                host_ip = hosts[0].get("ip", "") if hosts else ""
                trigger_name = event.get("name", "")
                event_time = datetime.fromtimestamp(int(event.get("clock", 0))).strftime("%Y-%m-%d %H:%M:%S")
                ack_notes = [a["message"] for a in event.get("acknowledges", []) if a.get("message", "").strip()]
                if not ack_notes:
                    continue
                related = event.get("relatedObject") or {}
                trigger_desc = related.get("comments", "")
                text = (f"告警时间：{event_time}\n主机：{host_name}（{host_ip}）\n"
                        f"告警内容：{trigger_name}\n")
                if trigger_desc:
                    text += f"告警说明：{trigger_desc}\n"
                text += "\n处理记录：\n" + "\n".join(f"- {n}" for n in ack_notes)
                texts.append(text)
                metadatas.append({
                    "source": "zabbix_history", "category": self._categorize(trigger_name),
                    "host": host_name, "trigger": trigger_name,
                    "event_time": event_time, "original_filename": f"zabbix_event_{event['eventid']}"
                })

            if not texts:
                logger.info("没有带处理记录的历史告警")
                return 0
            count = self.retriever.add_documents(texts, metadatas)
            logger.info(f"成功入库 {count} 条")
            return count

    def _categorize(self, trigger_name: str) -> str:
        t = trigger_name.lower()
        if any(k in t for k in ["interface", "link", "ethernet", "port", "duplex"]):
            return "network"
        if any(k in t for k in ["cpu", "memory", "disk", "swap", "load"]):
            return "server"
        if any(k in t for k in ["service", "process", "nginx", "mysql"]):
            return "service"
        if any(k in t for k in ["ping", "icmp", "reachable"]):
            return "connectivity"
        return "general"
