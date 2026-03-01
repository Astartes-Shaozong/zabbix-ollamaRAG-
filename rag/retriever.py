"""
RAG 检索器 - 基于 ChromaDB 向量数据库
使用 Ollama bge-m3 做 Embedding
"""
import os
import logging
import requests
import json
from typing import List, Dict, Optional
from datetime import datetime

logger = logging.getLogger(__name__)

# 配置
OLLAMA_BASE_URL = os.getenv("OLLAMA_URL", "http://192.168.20.254:11434")
EMBED_MODEL = os.getenv("EMBED_MODEL", "bge-m3")  # 推荐，中文效果好
CHROMA_PERSIST_DIR = os.getenv("CHROMA_DIR", "/opt/ops-ai/chroma_db")
COLLECTION_NAME = "ops_knowledge"


class RAGRetriever:
    def __init__(self):
        self.client = None
        self.collection = None
        self._init_chroma()
    
    def _init_chroma(self):
        """初始化 ChromaDB"""
        try:
            import chromadb
            from chromadb.config import Settings
            
            os.makedirs(CHROMA_PERSIST_DIR, exist_ok=True)
            
            self.client = chromadb.PersistentClient(
                path=CHROMA_PERSIST_DIR,
                settings=Settings(anonymized_telemetry=False)
            )
            
            # 获取或创建集合
            self.collection = self.client.get_or_create_collection(
                name=COLLECTION_NAME,
                metadata={"hnsw:space": "cosine"}  # 余弦相似度
            )
            
            logger.info(f"ChromaDB 初始化成功，当前文档数: {self.collection.count()}")
        except Exception as e:
            logger.error(f"ChromaDB 初始化失败: {e}")
            raise
    
    def _get_embedding(self, text: str) -> List[float]:
        """调用 Ollama 获取文本向量"""
        try:
            resp = requests.post(
                f"{OLLAMA_BASE_URL}/api/embeddings",
                json={"model": EMBED_MODEL, "prompt": text},
                timeout=30
            )
            resp.raise_for_status()
            return resp.json()["embedding"]
        except Exception as e:
            logger.error(f"获取 Embedding 失败: {e}")
            # 降级：使用简单哈希向量（仅用于测试）
            return self._fallback_embedding(text)
    
    def _fallback_embedding(self, text: str) -> List[float]:
        """降级 Embedding（当 Ollama 不可用时）"""
        import hashlib
        import struct
        # 生成 384 维的伪向量
        hash_bytes = hashlib.sha256(text.encode()).digest()
        vec = []
        for i in range(0, min(len(hash_bytes), 48), 4):
            val = struct.unpack('f', hash_bytes[i:i+4])[0]
            vec.append(float(val % 1.0))
        while len(vec) < 384:
            vec.extend(vec[:384-len(vec)])
        return vec[:384]
    
    def _get_embeddings_batch(self, texts: List[str]) -> List[List[float]]:
        """批量获取向量"""
        embeddings = []
        for text in texts:
            emb = self._get_embedding(text)
            embeddings.append(emb)
        return embeddings
    
    def add_documents(self, texts: List[str], metadatas: List[Dict], ids: List[str] = None):
        """批量添加文档到知识库"""
        if not texts:
            return 0
        
        if ids is None:
            import uuid
            ids = [str(uuid.uuid4()) for _ in texts]
        
        logger.info(f"正在向量化 {len(texts)} 个文档片段...")
        embeddings = self._get_embeddings_batch(texts)
        
        # 确保 metadata 中的值都是字符串/数字/布尔（ChromaDB 要求）
        clean_metadatas = []
        for meta in metadatas:
            clean_meta = {}
            for k, v in meta.items():
                if isinstance(v, (str, int, float, bool)):
                    clean_meta[k] = v
                else:
                    clean_meta[k] = str(v)
            clean_metadatas.append(clean_meta)
        
        self.collection.add(
            embeddings=embeddings,
            documents=texts,
            metadatas=clean_metadatas,
            ids=ids
        )
        
        logger.info(f"成功入库 {len(texts)} 个片段")
        return len(texts)
    
    async def add_text(self, text: str, metadata: Dict = None):
        """添加单条文本（用于反馈回流）"""
        import uuid
        doc_id = str(uuid.uuid4())
        self.add_documents(
            texts=[text],
            metadatas=[metadata or {}],
            ids=[doc_id]
        )
        return doc_id
    
    def search(self, query: str, top_k: int = 5, category: str = None) -> List[Dict]:
        """语义检索"""
        try:
            if self.collection.count() == 0:
                return []
            
            query_embedding = self._get_embedding(query)
            
            # 构建过滤条件
            where = None
            if category:
                where = {"category": category}
            
            results = self.collection.query(
                query_embeddings=[query_embedding],
                n_results=min(top_k, self.collection.count()),
                where=where,
                include=["documents", "metadatas", "distances"]
            )
            
            contexts = []
            if results and results["documents"]:
                for i, doc in enumerate(results["documents"][0]):
                    meta = results["metadatas"][0][i] if results["metadatas"] else {}
                    distance = results["distances"][0][i] if results["distances"] else 1.0
                    similarity = 1 - distance  # 转换为相似度
                    
                    if similarity > 0.3:  # 过滤低相关度
                        contexts.append({
                            "content": doc,
                            "metadata": meta,
                            "similarity": round(similarity, 4),
                            "source": meta.get("source", ""),
                            "category": meta.get("category", "")
                        })
            
            contexts.sort(key=lambda x: x["similarity"], reverse=True)
            return contexts
            
        except Exception as e:
            logger.error(f"RAG 检索失败: {e}")
            return []
    
    def get_stats(self) -> Dict:
        """获取知识库统计"""
        try:
            count = self.collection.count()
            
            # 获取所有 metadata 统计
            if count > 0:
                all_meta = self.collection.get(include=["metadatas"])
                categories = {}
                sources = set()
                for meta in all_meta.get("metadatas", []):
                    cat = meta.get("category", "general")
                    categories[cat] = categories.get(cat, 0) + 1
                    src = meta.get("original_filename", meta.get("source", ""))
                    if src:
                        sources.add(src)
                
                return {
                    "total_documents": count,
                    "categories": categories,
                    "unique_sources": len(sources),
                    "sources": list(sources)[:20]
                }
            return {"total_documents": 0, "categories": {}, "unique_sources": 0, "sources": []}
        except Exception as e:
            logger.error(f"获取统计失败: {e}")
            return {"total_documents": 0, "error": str(e)}
    
    def list_documents(self) -> List[Dict]:
        """列出已入库的文档（按源文件分组）"""
        try:
            if self.collection.count() == 0:
                return []
            
            all_data = self.collection.get(include=["metadatas"])
            
            # 按源文件分组
            doc_map = {}
            for i, meta in enumerate(all_data.get("metadatas", [])):
                filename = meta.get("original_filename", meta.get("source", "unknown"))
                if filename not in doc_map:
                    doc_map[filename] = {
                        "filename": filename,
                        "category": meta.get("category", "general"),
                        "description": meta.get("description", ""),
                        "upload_time": meta.get("upload_time", ""),
                        "chunk_count": 0
                    }
                doc_map[filename]["chunk_count"] += 1
            
            return sorted(doc_map.values(), key=lambda x: x.get("upload_time", ""), reverse=True)
        except Exception as e:
            logger.error(f"列出文档失败: {e}")
            return []
    
    def delete_document(self, filename: str) -> Dict:
        """删除指定源文件的所有片段"""
        try:
            all_data = self.collection.get(include=["metadatas"])
            ids_to_delete = []
            
            for i, meta in enumerate(all_data.get("metadatas", [])):
                if meta.get("original_filename") == filename or meta.get("source") == filename:
                    ids_to_delete.append(all_data["ids"][i])
            
            if ids_to_delete:
                self.collection.delete(ids=ids_to_delete)
                return {"status": "ok", "deleted": len(ids_to_delete), "filename": filename}
            else:
                return {"status": "not_found", "filename": filename}
        except Exception as e:
            return {"status": "error", "error": str(e)}
