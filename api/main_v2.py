"""
Zabbix + Ollama + RAG 自动运维系统
主入口 - FastAPI 服务（含 Web UI）
"""
import os
import json
import logging
from datetime import datetime
from typing import Optional
from fastapi import FastAPI, Request, UploadFile, File, Form, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
import uvicorn
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rag.retriever import RAGRetriever
from rag.ingest import DocumentIngestor
from llm.ollama_client import OllamaClient
from api.alert_handler import AlertHandler

# 日志配置
os.makedirs('/var/log', exist_ok=True)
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
    allow_methods=["*"],
    allow_headers=["*"],
)

# 全局组件（懒加载）
_rag_retriever = None
_doc_ingestor = None
_ollama_client = None
_alert_handler = None

def get_components():
    global _rag_retriever, _doc_ingestor, _ollama_client, _alert_handler
    if _rag_retriever is None:
        _rag_retriever = RAGRetriever()
        _doc_ingestor = DocumentIngestor(_rag_retriever)
        _ollama_client = OllamaClient()
        _alert_handler = AlertHandler(_rag_retriever, _ollama_client)
    return _rag_retriever, _doc_ingestor, _ollama_client, _alert_handler

# Web UI
WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'web')

@app.get("/", response_class=HTMLResponse)
async def web_ui():
    index_path = os.path.join(WEB_DIR, 'index.html')
    with open(index_path, 'r', encoding='utf-8') as f:
        return f.read()

@app.get("/browser-detect", response_class=HTMLResponse)
async def browser_detect():
    path = os.path.join(WEB_DIR, 'browser-detect.html')
    with open(path, 'r', encoding='utf-8') as f:
        return f.read()

@app.get("/api/client-ip")
async def client_ip(request: Request):
    # 优先取代理头
    ip = (request.headers.get("X-Forwarded-For","").split(",")[0].strip()
          or request.headers.get("X-Real-IP","")
          or (request.client.host if request.client else "未知"))
    return JSONResponse({"ip": ip or "未知"})

# ==================== Zabbix Webhook ====================

@app.post("/webhook/zabbix")
async def receive_zabbix_alert(request: Request):
    try:
        body = await request.json()
        logger.info(f"收到 Zabbix 告警: {json.dumps(body, ensure_ascii=False)}")
        _, _, _, handler = get_components()
        result = await handler.process_alert(body)
        return JSONResponse(content={"status": "ok", "result": result})
    except Exception as e:
        logger.error(f"处理告警失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ==================== 知识库接口 ====================

@app.post("/kb/upload")
async def upload_document(
    file: UploadFile = File(...),
    category: str = Form(default="general"),
    description: str = Form(default="")
):
    retriever, ingestor, _, _ = get_components()
    filename = file.filename or ""
    ext = os.path.splitext(filename)[1].lower()
    
    if ext not in ['.pdf', '.docx', '.txt', '.md', '.doc']:
        raise HTTPException(status_code=400, detail=f"不支持的文件类型: {ext}")
    
    upload_dir = "/opt/ops-ai/knowledge_base/uploads"
    os.makedirs(upload_dir, exist_ok=True)
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    save_path = os.path.join(upload_dir, f"{timestamp}_{filename}")
    
    content = await file.read()
    with open(save_path, 'wb') as f:
        f.write(content)
    
    try:
        chunk_count = await ingestor.ingest_file(save_path, {
            "category": category,
            "description": description,
            "original_filename": filename,
            "upload_time": datetime.now().isoformat()
        })
        return {"status": "success", "message": f"入库成功，{chunk_count} 个片段", "filename": filename, "chunks": chunk_count}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"入库失败: {str(e)}")

@app.get("/kb/stats")
async def get_kb_stats():
    retriever, _, _, _ = get_components()
    return retriever.get_stats()

@app.get("/kb/list")
async def list_documents():
    retriever, _, _, _ = get_components()
    return {"documents": retriever.list_documents()}

@app.delete("/kb/delete/{doc_id}")
async def delete_document(doc_id: str):
    retriever, _, _, _ = get_components()
    return retriever.delete_document(doc_id)

# ==================== 查询接口 ====================

@app.post("/query")
async def manual_query(request: Request):
    body = await request.json()
    question = body.get("question", "")
    if not question:
        raise HTTPException(status_code=400, detail="question 不能为空")
    
    retriever, _, ollama, _ = get_components()
    contexts = retriever.search(question, top_k=3)
    
    prompt = f"""你是一名专业的网络和Linux运维工程师。请回答以下运维问题。

问题：{question}

{"参考知识：" + chr(10) + chr(10).join([c.get("content","") for c in contexts[:3]]) if contexts else ""}

请用中文给出详细的排查步骤和解决方案，包括具体命令。"""
    
    answer = await ollama.generate_solution(prompt)
    return {"question": question, "contexts": contexts, "answer": answer}

# ==================== 告警历史 ====================

@app.get("/alerts/history")
async def get_alert_history(limit: int = 20):
    _, _, _, handler = get_components()
    return {"history": handler.get_history(limit)}

@app.post("/alerts/{alert_id}/feedback")
async def submit_feedback(alert_id: str, request: Request):
    body = await request.json()
    _, _, _, handler = get_components()
    return await handler.save_feedback(alert_id, body.get("useful", True), body.get("comment", ""))

# ==================== Zabbix 历史同步 ====================

@app.post("/sync/zabbix-history")
async def sync_zabbix_history(request: Request):
    body = await request.json()
    days = body.get("days", 30)
    retriever, _, _, _ = get_components()
    from rag.zabbix_sync import ZabbixHistorySync
    syncer = ZabbixHistorySync(retriever)
    count = await syncer.sync(days=days)
    return {"status": "ok", "synced_count": count}

# ==================== 健康检查 ====================

@app.get("/health")
async def health_check():
    retriever, _, ollama, _ = get_components()
    ollama_ok = await ollama.health_check()
    return {
        "status": "ok",
        "ollama": "connected" if ollama_ok else "disconnected",
        "kb_docs": retriever.get_stats().get("total_documents", 0)
    }

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=False)
