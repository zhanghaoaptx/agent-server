# eval/rag_eval.py
import sys
import os

# 把父目录加入 path，方便引入 services
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services.rag import rag_engine
import dashscope
from core.config import settings

dashscope.api_key = settings.DASHSCOPE_API_KEY

# 🌟 评测集：包含问题、期望的关键词/标准答案
TEST_CASES = [
    {
        "question": "公司年假有几天？",
        "expected_keywords": ["5天", "10天", "15天"]
    },
    {
        "question": "报销打车费有什么限制？",
        "expected_keywords": ["200元", "发票"]
    },
    {
        "question": "北京总部在哪里？",
        "expected_keywords": ["海淀区"]
    },
    {
        "question": "我想买个iphone，怎么报销？", # 故意问个知识库里没有的
        "expected_keywords": [] # 期望它说查不到
    }
]

def evaluate():
    print("🚀 开始 RAG 自动化评测...\n")
    
    # 1. 灌入知识库（和你 main.py 里一致）
    manual = """
第一章：考勤制度。核心工作时间为10:00到16:00。
第二章：休假制度。入职满一年享有5天年假；满三年享有10天；满五年享有15天。
第三章：报销制度。因公打车单次不得超过200元，需提供发票。
第四章：办公地点。北京总部位于海淀区，上海分部位于徐汇区。
"""
    rag_engine.add_document(manual, chunk_size=60)

    pass_count = 0

    for idx, case in enumerate(TEST_CASES):
        q = case["question"]
        expected = case["expected_keywords"]
        
        # 1. 检索阶段
        results = rag_engine.search(q, top_k=1)
        
        # 评估 Context Precision (找得准不准)
        is_hit = False
        context_content = ""
        if results and results[0]["score"] > 0.45:
            context_content = results[0]["content"]
            # 检查找出来的上下文，有没有包含期望的关键词
            if expected:
                is_hit = any(kw in context_content for kw in expected)
            else:
                is_hit = True # 如果是预期查不到的问题，只要没触发死循环就行

        print(f"测试用例 {idx + 1}: {q}")
        if results and results[0]["score"] > 0.45:
            print(f"  ↳ 检索命中 (得分 {results[0]['score']:.2f}): {context_content[:20]}...")
        else:
            print("  ↳ 未命中知识库")

        # 2. 生成阶段（模拟 Agent 的回答逻辑）
        if results and results[0]["score"] > 0.45:
            sys_prompt = f"请严格根据以下资料回答：\n{context_content}"
            messages = [{"role": "system", "content": sys_prompt}, {"role": "user", "content": q}]
            res = dashscope.Generation.call(model="qwen-turbo", messages=messages, result_format="message")
            answer = res.output.choices[0].message.content
            
            # 评估 Faithfulness (答得对不对)
            # 简单粗暴地用关键词校验，真实企业里会用更强的大模型来打分
            answer_correct = any(kw in answer for kw in expected) if expected else True
            
            print(f"  ↳ AI 回答: {answer[:30]}...")
            print(f"  ↳ 答案准确率: {'✅ 通过' if answer_correct else '❌ 失败'}")
            
            if answer_correct and is_hit:
                pass_count += 1
        else:
            print("  ↳ AI 回答: (直接回复不知道)")
            if not expected: # 如果本来就不期待命中，这算通过
                pass_count += 1
                print("  ↳ 兜底拦截: ✅ 通过 (成功拒绝了瞎编)")
            else:
                print("  ↳ 兜底拦截: ❌ 失败 (漏召回了)")
        
        print("-" * 40)

    accuracy = (pass_count / len(TEST_CASES)) * 100
    print(f"\n🎯 最终评测报告：共 {len(TEST_CASES)} 条用例，通过 {pass_count} 条，综合准确率：{accuracy:.1f}%")

if __name__ == "__main__":
    evaluate()