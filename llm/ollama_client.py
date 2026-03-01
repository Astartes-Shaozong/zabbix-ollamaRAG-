"""
Ollama 客户端 - 调用本地 qwen2.5:3b 模型生成运维解决方案
"""
import os
import logging
import aiohttp
import json
from typing import List, Dict, Optional

logger = logging.getLogger(__name__)

OLLAMA_BASE_URL = os.getenv("OLLAMA_URL", "http://192.168.20.254:11434")
LLM_MODEL = os.getenv("LLM_MODEL", "qwen2.5:3b")


class OllamaClient:
    def __init__(self):
        self.base_url = OLLAMA_BASE_URL
        self.model = LLM_MODEL
        logger.info(f"Ollama 客户端初始化: {self.base_url} 模型: {self.model}")
    
    async def generate_solution(self, prompt: str, contexts: List[Dict] = None) -> str:
        """调用 Ollama 生成运维解决方案"""
        try:
            async with aiohttp.ClientSession() as session:
                payload = {
                    "model": self.model,
                    "prompt": prompt,
                    "stream": False,
                    "options": {
                        "temperature": 0.3,      # 运维场景要准确，低温度
                        "top_p": 0.9,
                        "num_ctx": 4096,         # qwen2.5:3b 上下文
                        "num_predict": 1024,     # 最大输出 token
                        "repeat_penalty": 1.1
                    }
                }
                
                async with session.post(
                    f"{self.base_url}/api/generate",
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=120)  # 2分钟超时
                ) as resp:
                    if resp.status != 200:
                        error_text = await resp.text()
                        raise Exception(f"Ollama 返回错误 {resp.status}: {error_text}")
                    
                    data = await resp.json()
                    response_text = data.get("response", "")
                    
                    logger.info(f"Ollama 推理完成，输出 {len(response_text)} 字符")
                    return response_text
                    
        except aiohttp.ClientConnectorError:
            logger.error(f"无法连接 Ollama 服务: {self.base_url}")
            return f"⚠️ 无法连接 AI 服务（{self.base_url}），请检查 Ollama 是否运行。"
        except Exception as e:
            logger.error(f"Ollama 调用失败: {e}")
            return f"⚠️ AI 分析失败: {str(e)}"
    
    async def health_check(self) -> bool:
        """检查 Ollama 服务状态"""
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    f"{self.base_url}/api/tags",
                    timeout=aiohttp.ClientTimeout(total=5)
                ) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        models = [m["name"] for m in data.get("models", [])]
                        logger.info(f"Ollama 可用模型: {models}")
                        return True
        except Exception as e:
            logger.warning(f"Ollama 健康检查失败: {e}")
        return False
    
    async def list_models(self) -> List[str]:
        """列出可用模型"""
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(f"{self.base_url}/api/tags") as resp:
                    data = await resp.json()
                    return [m["name"] for m in data.get("models", [])]
        except Exception:
            return []
