# vision_parser.py
import fitz  # PyMuPDF
import base64
import os
import dashscope
from core.config import settings

dashscope.api_key = settings.DASHSCOPE_API_KEY

def extract_page_with_vl(file_path: str, page_num: int = 1) -> str:
    """
    使用通义千问 VL 模型，通过视觉能力提取 PDF 单页的完美 Markdown
    """
    if not os.path.exists(file_path):
        return f"❌ 找不到文件: {file_path}"

    print(f"👁️ 正在通过视觉模型解析 {file_path} 的第 {page_num} 页...")
    
    # 1. 使用 PyMuPDF 打开并渲染页面
    doc = fitz.open(file_path)
    # 注意：索引从 0 开始，所以第 1 页是 doc[0]
    page = doc[page_num - 1]
    
    # 将页面转为高清图片 (dpi=150 兼顾了清晰度和传输大小)
    pix = page.get_pixmap(dpi=150)
    img_bytes = pix.tobytes("png")
    
    # 2. 转成 Base64 编码供 API 使用
    base64_image = base64.b64encode(img_bytes).decode('utf-8')
    
    # 3. 组装多模态 Prompt
    prompt = (
        "你是一个专业的企业文档解析助手。请精确提取这张图片中的所有文本内容。\n"
        "要求：\n"
        "1. 普通的文本段落直接输出。\n"
        "2. 遇到表格，**必须**使用 Markdown 表格格式输出，严格保持表头和数据对应，绝不能串行。\n"
        "3. 不要输出任何额外的解释，直接输出解析后的 Markdown 纯文本。"
    )
    
    messages = [
        {
            "role": "user",
            "content": [
                {"image": f"data:image/png;base64,{base64_image}"},
                {"text": prompt}
            ]
        }
    ]
    
    try:
        # 4. 调用带视觉能力的模型。qwen3-vl-flash 已于 2026-10-10 下线，
        # 官方替代是 qwen3.6-flash。关闭思考，直接返回解析后的正文。
        response = dashscope.MultiModalConversation.call(
            model="qwen3.6-flash",
            messages=messages,
            enable_thinking=False,
        )
        
        if response.status_code == 200:
            result_text = response.output.choices[0].message.content[0]["text"]
            print(f"✅ 第 {page_num} 页解析成功！")
            return result_text
        else:
            return f"❌ API 调用失败: {response.code} - {response.message}"
            
    except Exception as e:
        return f"❌ 解析异常: {str(e)}"

if __name__ == "__main__":
    # 测试解析第 2 页（就是我们之前发现表格串行的那一页）
    markdown_result = extract_page_with_vl("data/test.pdf", page_num=2)
    
    print("\n" + "="*40 + " 解析结果 " + "="*40)
    print(markdown_result)
    print("="*90)