# pipelines/parser_pipeline.py
import os
import fitz
import base64
import dashscope
import time
import json
from core.config import settings

dashscope.api_key = settings.DASHSCOPE_API_KEY

def parse_pdf_to_json(pdf_path: str, output_json_path: str, model: str = "qwen3.6-flash"):
    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"找不到文件: {pdf_path}")

    doc = fitz.open(pdf_path)
    total_pages = len(doc)
    
    # 🌟 企业级细节：读取已有的缓存，支持断点续传
    existing_docs = {}
    if os.path.exists(output_json_path):
        with open(output_json_path, "r", encoding="utf-8") as f:
            try:
                for d in json.load(f):
                    existing_docs[d["metadata"]["page"]] = d
                print(f"📦 发现已有缓存 {len(existing_docs)} 页，将跳过解析。")
            except:
                pass

    documents = list(existing_docs.values())
    print(f"👁️ 开始处理 PDF: {pdf_path} (共 {total_pages} 页)")

    for page_num in range(1, total_pages + 1):
        if page_num in existing_docs:
            continue
            
        print(f"  正在解析第 {page_num}/{total_pages} 页...")
        page = doc[page_num - 1]
        pix = page.get_pixmap(dpi=150)
        base64_image = base64.b64encode(pix.tobytes("png")).decode('utf-8')
        
        prompt = (
            "你是一个企业文档解析助手。请精确提取这张图片中的所有文本内容。\n"
            "要求：\n"
            "1. 普通文本段落直接输出。\n"
            "2. 遇到表格，**必须**使用 Markdown 表格格式输出，严格保持表头和数据对应。\n"
            "3. 不要输出任何额外的解释。"
        )
        
        messages = [{"role": "user", "content": [{"image": f"data:image/png;base64,{base64_image}"}, {"text": prompt}]}]
        
        try:
            response = dashscope.MultiModalConversation.call(model=model, messages=messages)
            if response.status_code == 200:
                text = response.output.choices[0].message.content[0]["text"]
                doc_item = {
                    "content": text,
                    "metadata": {"source": os.path.basename(pdf_path), "page": page_num}
                }
                documents.append(doc_item)
                # 解析一页存一页，防止中途崩溃
                os.makedirs(os.path.dirname(output_json_path), exist_ok=True)
                with open(output_json_path, "w", encoding="utf-8") as f:
                    json.dump(documents, f, ensure_ascii=False, indent=2)
                print(f"    ✅ 第 {page_num} 页解析成功")
            else:
                print(f"    ❌ 第 {page_num} 页失败: {response.message}")
        except Exception as e:
            print(f"    ❌ 第 {page_num} 页异常: {e}")
            
        time.sleep(1) # 控制频率

    print(f"\n💾 全部解析完成！数据已保存至 {output_json_path}")

if __name__ == "__main__":
    parse_pdf_to_json("data/test.pdf", "data/parsed_manual.json")