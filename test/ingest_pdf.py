# ingest_pdf.py
import os
from parse_pdf_demo import extract_pdf_content
from services.rag import rag_engine

if __name__ == "__main__":
    pdf_path = "data/test.pdf"
    
    # 1. 提取文档
    docs = extract_pdf_content(pdf_path)
    
    print(f"\n🚀 开始将 {len(docs)} 个数据块灌入 RAG 知识库...")
    
    # 2. 灌入 RAG
    for doc in docs:
        # 我们把你写的 metadata 也顺手存起来
        rag_engine.add_document(doc["content"], chunk_size=200)
        
    print("✅ 知识库灌入完成！")
    
    # 3. 测试检索
    test_queries = [
        "公司文件编号是多少？",
        "北京总部的地址和电话是多少？",
        "员工手册的修订记录里，V3.2 是谁批准的？"
    ]
    
    print("\n--- 🔍 开始检索测试 ---")
    for q in test_queries:
        print(f"\n用户提问: {q}")
        results = rag_engine.search(q, top_k=1)
        if results:
            print(f"最高匹配分: {results[0]['score']:.4f}")
            print(f"检索到的内容:\n{results[0]['content']}")
        else:
            print("未找到相关记录。")