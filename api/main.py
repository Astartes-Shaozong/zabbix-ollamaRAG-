"""
Zabbix + Ollama + RAG 自动运维系统
主入口 - FastAPI 服务
"""
import os
import json
import logging
from datetime import datetime
from typing import Optional
from fastapi import FastAPI, Request, UploadFile, File, Form, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

# 添加上级目录到路径
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rag.retriever import RAGRetriever
from rag.ingest import DocumentIngestor
from llm.ollama_client import OllamaClient
from api.alert_handler import AlertHandler

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('/var/log/ops-ai.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

app = FastAPI(title="Zabbix AI 自动运维系统", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 全局组件
rag_retriever = RAGRetriever()
doc_ingestor = DocumentIngestor(rag_retriever)
ollama_client = OllamaClient()
alert_handler = AlertHandler(rag_retriever, ollama_client)

# ==================== Zabbix Webhook 接收 ====================

@app.post("/webhook/zabbix")
async def receive_zabbix_alert(request: Request):
    """接收 Zabbix Webhook 告警"""
    try:
        body = await request.json()
        logger.info(f"收到 Zabbix 告警: {json.dumps(body, ensure_ascii=False)}")
        
        result = await alert_handler.process_alert(body)
        return JSONResponse(content={"status": "ok", "result": result})
    except Exception as e:
        logger.error(f"处理告警失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ==================== 知识库管理接口 ====================

@app.post("/kb/upload")
async def upload_document(
    file: UploadFile = File(...),
    category: str = Form(default="general"),
    description: str = Form(default="")
):
    """上传知识库文档（支持 PDF/Word/TXT/Markdown）"""
    allowed_types = {
        'application/pdf': '.pdf',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document': '.docx',
        'text/plain': '.txt',
        'text/markdown': '.md',
        'application/octet-stream': ''  # 兜底
    }
    
    # 检查文件扩展名
    filename = file.filename or ""
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ['.pdf', '.docx', '.txt', '.md', '.doc']:
        raise HTTPException(status_code=400, detail=f"不支持的文件类型: {ext}")
    
    # 保存文件
    upload_dir = "/opt/ops-ai/knowledge_base/uploads"
    os.makedirs(upload_dir, exist_ok=True)
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    save_filename = f"{timestamp}_{category}_{filename}"
    save_path = os.path.join(upload_dir, save_filename)
    
    content = await file.read()
    with open(save_path, 'wb') as f:
        f.write(content)
    
    logger.info(f"文件已保存: {save_path}")
    
    # 异步入库
    try:
        chunk_count = await doc_ingestor.ingest_file(save_path, {
            "category": category,
            "description": description,
            "original_filename": filename,
            "upload_time": datetime.now().isoformat()
        })
        return {
            "status": "success",
            "message": f"文档已成功入库，共切分 {chunk_count} 个知识片段",
            "filename": filename,
            "chunks": chunk_count
        }
    except Exception as e:
        logger.error(f"文档入库失败: {e}")
        raise HTTPException(status_code=500, detail=f"文档入库失败: {str(e)}")

@app.get("/kb/stats")
async def get_kb_stats():
    """获取知识库统计信息"""
    stats = rag_retriever.get_stats()
    return stats

@app.get("/kb/list")
async def list_documents():
    """列出已入库的文档"""
    docs = rag_retriever.list_documents()
    return {"documents": docs}

@app.delete("/kb/delete/{doc_id}")
async def delete_document(doc_id: str):
    """删除知识库文档"""
    result = rag_retriever.delete_document(doc_id)
    return result

# ==================== 手动查询接口 ====================

@app.post("/query")
async def manual_query(request: Request):
    """手动查询（测试用）"""
    body = await request.json()
    question = body.get("question", "")
    if not question:
        raise HTTPException(status_code=400, detail="question 不能为空")
    
    # RAG 检索
    contexts = rag_retriever.search(question, top_k=3)
    
    # Ollama 推理
    answer = await ollama_client.generate_solution(question, contexts)
    
    return {
        "question": question,
        "contexts": contexts,
        "answer": answer
    }

# ==================== 告警历史接口 ====================

@app.get("/alerts/history")
async def get_alert_history(limit: int = 20):
    """获取告警处理历史"""
    history = alert_handler.get_history(limit)
    return {"history": history}

@app.post("/alerts/{alert_id}/feedback")
async def submit_feedback(alert_id: str, request: Request):
    """提交解决方案反馈（有效/无效）"""
    body = await request.json()
    useful = body.get("useful", True)
    comment = body.get("comment", "")
    
    result = await alert_handler.save_feedback(alert_id, useful, comment)
    return result

# ==================== 从 Zabbix API 同步历史告警 ====================

@app.post("/sync/zabbix-history")
async def sync_zabbix_history(request: Request):
    """从 Zabbix API 拉取历史告警入库"""
    body = await request.json()
    days = body.get("days", 30)
    
    from rag.zabbix_sync import ZabbixHistorySync
    syncer = ZabbixHistorySync(rag_retriever)
    count = await syncer.sync(days=days)
    return {"status": "ok", "synced_count": count}

# ==================== 健康检查 ====================

@app.get("/health")
async def health_check():
    ollama_ok = await ollama_client.health_check()
    return {
        "status": "ok",
        "ollama": "connected" if ollama_ok else "disconnected",
        "kb_docs": rag_retriever.get_stats().get("total_documents", 0)
    }

@app.get("/")
async def root():
    return {"message": "Zabbix AI 自动运维系统运行中", "version": "1.0.0"}

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=False)
