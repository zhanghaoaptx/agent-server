# ingest_full_pdf.py
import os
import fitz
import base64
import dashscope
import time
from core.config import settings
from services.rag import rag_engine

dashscope.api_key = settings.DASHSCOPE_API_KEY

def parse_full_pdf_with_vl(file_path: str):
    """逐页解析整本 PDF，并返回带有页码 Metadata 的 Document 列表"""
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"找不到文件: {file_path}")

    documents = []
    doc = fitz.open(file_path)
    total_pages = len(doc)
    print(f"📄 发现 {total_pages} 页 PDF，开始逐页视觉解析...")

    for page_num in range(total_pages):
        page = doc[page_num]
        # 渲染为图片
        pix = page.get_pixmap(dpi=150)
        base64_image = base64.b64encode(pix.tobytes("png")).decode('utf-8')
        
        prompt = (
            "你是一个专业的企业文档解析助手。请精确提取这张图片中的所有文本内容。\n"
            "要求：\n"
            "1. 普通的文本段落直接输出。\n"
            "2. 遇到表格，**必须**使用 Markdown 表格格式输出，严格保持表头和数据对应。\n"
            "3. 不要输出任何额外的解释。"
        )
        
        messages = [
            {"role": "user", "content": [{"image": f"data:image/png;base64,{base64_image}"}, {"text": prompt}]}
        ]
        
        try:
            # 调用视觉模型 (使用最新的 qwen3-vl-flash)
            response = dashscope.MultiModalConversation.call(model="qwen3.6-flash", messages=messages)
            
            if response.status_code == 200:
                text = response.output.choices[0].message.content[0]["text"]
                documents.append({
                    "content": text,
                    "metadata": {
                        "source": os.path.basename(file_path),
                        "page": page_num + 1,
                        "type": "vlm_parsed"
                    }
                })
                print(f"  ✅ 第 {page_num + 1}/{total_pages} 页解析完成")
            else:
                print(f"  ❌ 第 {page_num + 1} 页失败: {response.message}")
        except Exception as e:
            print(f"  ❌ 第 {page_num + 1} 页异常: {e}")
        
        # 稍微休眠一下防止触发 API 限流
        time.sleep(1)

    return documents

if __name__ == "__main__":
    pdf_path = "data/test.pdf"
    
    # 1. 解析整本 PDF
    docs = parse_full_pdf_with_vl(pdf_path)
    
    # 2. 灌入 RAG 引擎
    print(f"\n🚀 准备将 {len(docs)} 页内容灌入 RAG 知识库...")
    for doc in docs:
        # 注意：VLM 解析出的 Markdown 中，表格可能会很长。
        # 我们直接把每一页作为一个大块灌入，因为 Markdown 的表格不能被拦腰截断。
        rag_engine.add_document(doc["content"], chunk_size=800) 
        
    print("✅ 全量 PDF 知识库灌入完成！你现在可以启动前端，人工测试效果了。")