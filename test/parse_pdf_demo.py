# parse_pdf_demo.py
import pdfplumber
import os

def extract_pdf_content(file_path: str):
    """
    企业级 PDF 解析器 (基础版)
    负责把 PDF 里的文本和表格分开提取，并保留页码元数据
    """
    if not os.path.exists(file_path):
        print(f"❌ 找不到文件: {file_path}")
        return []

    documents = []  # 用来存放所有解析出来的文档块

    print(f"🚀 开始解析 PDF: {file_path}")
    
    with pdfplumber.open(file_path) as pdf:
        # 遍历每一页
        for page_num, page in enumerate(pdf.pages, start=1):
            # 1. 提取当前页的表格
            tables = page.extract_tables()
            # 2. 提取当前页的纯文本 (但为了避免表格内容在纯文本里也出现一遍，我们需要把表格区域挖空)
            # 企业级做法：如果识别出表格，就把该页包含表格的 bbox（坐标区域）的文本剔除
            # 这里为了让你理解原理，我们简单处理：有表格的时候，只提表格；没表格的时候，只提文本。
            if tables:
                for table_idx, table in enumerate(tables):
                    # 把二维数组的表格转成 Markdown 格式 (大模型最喜欢这种格式)
                    markdown_table = table_to_markdown(table)
                    if markdown_table.strip():
                        documents.append({
                            "content": markdown_table,
                            "metadata": {
                                "source": os.path.basename(file_path),
                                "page": page_num,
                                "type": "table",
                                "table_index": table_idx
                            }
                        })
            else:
                # 提取该页纯文本
                text = page.extract_text()
                if text and text.strip():
                    documents.append({
                        "content": text.strip(),
                        "metadata": {
                            "source": os.path.basename(file_path),
                            "page": page_num,
                            "type": "text"
                        }
                    })
                    
    print(f"✅ 解析完成，共提取出 {len(documents)} 个数据块 (Documents)")
    return documents

def table_to_markdown(table: list) -> str:
    """
    辅助函数：将二维数组转为 Markdown 表格
    """
    if not table or len(table) < 1:
        return ""
    
    # 清理单元格内的换行符，防止破坏 Markdown 表格结构
    cleaned_table = []
    for row in table:
        cleaned_row = []
        for cell in row:
            if cell is None:
                cleaned_row.append("")
            else:
                # 把单元格里的换行替换成空格
                cleaned_row.append(str(cell).replace("\n", " ").strip())
        cleaned_table.append(cleaned_row)

    # 组装 Markdown
    headers = cleaned_table[0]
    markdown = "| " + " | ".join(headers) + " |\n"
    markdown += "| " + " | ".join(["---"] * len(headers)) + " |\n"
    
    for row in cleaned_table[1:]:
        # 处理列数不匹配的情况
        if len(row) < len(headers):
            row += [""] * (len(headers) - len(row))
        markdown += "| " + " | ".join(row[:len(headers)]) + " |\n"
        
    return markdown

if __name__ == "__main__":
    # 测试一下（确保 test.pdf 放在 data 目录下）
    pdf_path = "data/test.pdf"
    results = extract_pdf_content(pdf_path)
    
    # 打印前两个结果看看效果
    for i, doc in enumerate(results[:3]):
        print(f"\n--- 块 {i+1} [{doc['metadata']['type']}] 第 {doc['metadata']['page']} 页 ---")
        print(doc["content"][:300]) # 只打印前 300 个字符看效果