#!/usr/bin/env python3
"""
预加载脚本 - 将内置知识库文档入库
在 ops-ai 服务首次启动后运行
"""
import sys
import os
import asyncio

# 添加项目路径
sys.path.insert(0, '/opt/ops-ai')

async def main():
    print("=" * 50)
    print("开始预加载知识库...")
    print("=" * 50)
    
    from rag.retriever import RAGRetriever
    from rag.ingest import DocumentIngestor
    
    retriever = RAGRetriever()
    ingestor = DocumentIngestor(retriever)
    
    # 内置知识库路径
    kb_dir = '/opt/ops-ai/knowledge_base'
    
    # 要入库的文件
    files = [
        (os.path.join(kb_dir, 'digital_china_knowledge.md'), 'network', '神州数码设备故障处理知识库'),
    ]
    
    for file_path, category, description in files:
        if not os.path.exists(file_path):
            print(f"[跳过] 文件不存在: {file_path}")
            continue
        
        print(f"\n[入库] {file_path}")
        print(f"  分类: {category}")
        print(f"  描述: {description}")
        
        try:
            chunk_count = await ingestor.ingest_file(file_path, {
                "category": category,
                "description": description,
                "original_filename": os.path.basename(file_path),
                "upload_time": "2024-01-01T00:00:00",
                "source": "builtin"
            })
            print(f"  ✅ 成功入库 {chunk_count} 个知识片段")
        except Exception as e:
            print(f"  ❌ 入库失败: {e}")
    
    # 统计
    stats = retriever.get_stats()
    print("\n" + "=" * 50)
    print(f"知识库预加载完成！")
    print(f"总知识片段数: {stats.get('total_documents', 0)}")
    print(f"分类统计: {stats.get('categories', {})}")
    print("=" * 50)

if __name__ == "__main__":
    asyncio.run(main())
