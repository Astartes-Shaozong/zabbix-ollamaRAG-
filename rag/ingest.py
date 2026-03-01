"""
文档入库模块 - 支持 PDF/Word/TXT/Markdown 解析和分块
"""
import os
import re
import logging
import uuid
from typing import List, Dict, Tuple

logger = logging.getLogger(__name__)

# 分块配置
CHUNK_SIZE = 500       # 每块字符数
CHUNK_OVERLAP = 50     # 重叠字符数


class DocumentIngestor:
    def __init__(self, retriever):
        self.retriever = retriever
    
    async def ingest_file(self, file_path: str, metadata: Dict = None) -> int:
        """入库单个文件，返回切分的 chunk 数量"""
        ext = os.path.splitext(file_path)[1].lower()
        metadata = metadata or {}
        metadata["file_path"] = file_path
        
        logger.info(f"开始解析文件: {file_path} (类型: {ext})")
        
        if ext == '.pdf':
            text = self._parse_pdf(file_path)
        elif ext in ['.docx', '.doc']:
            text = self._parse_docx(file_path)
        elif ext in ['.txt', '.md']:
            text = self._parse_text(file_path)
        else:
            raise ValueError(f"不支持的文件类型: {ext}")
        
        if not text.strip():
            raise ValueError("文件内容为空")
        
        logger.info(f"文件解析完成，共 {len(text)} 个字符")
        
        # 文本分块
        chunks = self._split_text(text)
        logger.info(f"文本分块完成，共 {len(chunks)} 个片段")
        
        # 构建 metadata 和 IDs
        metadatas = []
        ids = []
        for i, chunk in enumerate(chunks):
            chunk_meta = {**metadata, "chunk_index": i, "total_chunks": len(chunks)}
            metadatas.append(chunk_meta)
            ids.append(f"{uuid.uuid4()}")
        
        # 入库
        count = self.retriever.add_documents(chunks, metadatas, ids)
        return count
    
    def _parse_pdf(self, file_path: str) -> str:
        """解析 PDF 文件"""
        try:
            import pdfplumber
            text_parts = []
            with pdfplumber.open(file_path) as pdf:
                for page in pdf.pages:
                    page_text = page.extract_text()
                    if page_text:
                        text_parts.append(page_text)
            return "\n\n".join(text_parts)
        except ImportError:
            # 尝试 PyPDF2
            try:
                import PyPDF2
                text_parts = []
                with open(file_path, 'rb') as f:
                    reader = PyPDF2.PdfReader(f)
                    for page in reader.pages:
                        text_parts.append(page.extract_text() or "")
                return "\n\n".join(text_parts)
            except ImportError:
                logger.error("需要安装 pdfplumber 或 PyPDF2: pip install pdfplumber")
                raise
    
    def _parse_docx(self, file_path: str) -> str:
        """解析 Word 文档"""
        try:
            from docx import Document
            doc = Document(file_path)
            text_parts = []
            for para in doc.paragraphs:
                if para.text.strip():
                    text_parts.append(para.text)
            # 处理表格
            for table in doc.tables:
                for row in table.rows:
                    row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                    if row_text:
                        text_parts.append(row_text)
            return "\n".join(text_parts)
        except ImportError:
            logger.error("需要安装 python-docx: pip install python-docx")
            raise
    
    def _parse_text(self, file_path: str) -> str:
        """解析纯文本/Markdown 文件"""
        encodings = ['utf-8', 'gbk', 'gb2312', 'utf-8-sig']
        for enc in encodings:
            try:
                with open(file_path, 'r', encoding=enc) as f:
                    return f.read()
            except (UnicodeDecodeError, LookupError):
                continue
        raise ValueError(f"无法解析文件编码: {file_path}")
    
    def _split_text(self, text: str) -> List[str]:
        """智能文本分块"""
        # 清理文本
        text = re.sub(r'\n{3,}', '\n\n', text)
        text = re.sub(r' {3,}', ' ', text)
        text = text.strip()
        
        chunks = []
        
        # 优先按段落分割
        paragraphs = re.split(r'\n\n+', text)
        
        current_chunk = ""
        for para in paragraphs:
            para = para.strip()
            if not para:
                continue
            
            # 如果加入这段落后超出大小，先保存当前块
            if len(current_chunk) + len(para) > CHUNK_SIZE and current_chunk:
                chunks.append(current_chunk.strip())
                # 保留重叠部分
                overlap_text = current_chunk[-CHUNK_OVERLAP:] if len(current_chunk) > CHUNK_OVERLAP else current_chunk
                current_chunk = overlap_text + "\n\n" + para
            else:
                current_chunk += ("\n\n" if current_chunk else "") + para
            
            # 如果单段落超长，强制分割
            if len(current_chunk) > CHUNK_SIZE * 2:
                # 按句子分割
                sentences = re.split(r'([。！？\.\!\?])', current_chunk)
                temp = ""
                for j in range(0, len(sentences), 2):
                    sentence = sentences[j]
                    punct = sentences[j+1] if j+1 < len(sentences) else ""
                    temp += sentence + punct
                    if len(temp) >= CHUNK_SIZE:
                        chunks.append(temp.strip())
                        temp = temp[-CHUNK_OVERLAP:] if len(temp) > CHUNK_OVERLAP else ""
                if temp.strip():
                    current_chunk = temp.strip()
                else:
                    current_chunk = ""
        
        if current_chunk.strip():
            chunks.append(current_chunk.strip())
        
        # 过滤太短的块（少于20字符）
        chunks = [c for c in chunks if len(c) >= 20]
        
        return chunks
    
    def ingest_text(self, text: str, metadata: Dict = None) -> int:
        """直接入库文本内容（用于 Zabbix 历史数据）"""
        if not text.strip():
            return 0
        
        chunks = self._split_text(text)
        if not chunks:
            return 0
        
        metadata = metadata or {}
        metadatas = [{**metadata, "chunk_index": i} for i in range(len(chunks))]
        ids = [str(uuid.uuid4()) for _ in chunks]
        
        return self.retriever.add_documents(chunks, metadatas, ids)
