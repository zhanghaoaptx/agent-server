# services/agent.py
import json
import dashscope
from starlette.concurrency import run_in_threadpool
from core.config import settings
from services.citations import BAD_CITATION, NO_EVIDENCE, citation_problems, evidence_blocks, format_context
from services.rag import rag_engine
from services.trace import format_trace

dashscope.api_key = settings.DASHSCOPE_API_KEY

def make_sse(content: str, is_status: bool = False) -> str:
    if is_status:
        payload = json.dumps({"type": "status", "content": content}, ensure_ascii=False)
    else:
        payload = json.dumps({"choices": [{"delta": {"content": content}}]}, ensure_ascii=False)
    return f"data: {payload}\n\n"

def manage_context(messages: list, max_turns: int = 6) -> list:
    if len(messages) <= max_turns: return messages
    return messages[-max_turns:]

async def generate_stream(history_messages: list, role: str = "employee"):
    try:
        safe_messages = manage_context(history_messages, max_turns=6)
        user_query = safe_messages[-1]["content"]
        yield make_sse("正在思考...", is_status=True)

        # 1. RAG 检索。权限在取前 30 块时就过滤，重排只看这个角色能看的块。
        search_results, trace_info = await run_in_threadpool(
            lambda: rag_engine.search_reranked(user_query, top_k=3, role=role)
        )
        kept = evidence_blocks(search_results)
        labels = []
        for index, item in enumerate(kept, start=1):
            meta = item.get("metadata") or {}
            place = meta.get("section") or meta.get("chapter") or ""
            labels.append(f"[{index}] 第{meta.get('page')}页 {place}".strip())

        def emit(problems: list[str]) -> None:
            print(format_trace(
                user_query,
                role,
                trace_info["allowed"],
                trace_info["vector_count"],
                trace_info["rerank"],
                labels,
                problems,
            ))

        if not kept:
            emit([])
            yield make_sse(NO_EVIDENCE)
            yield "data: [DONE]\n\n"
            return

        system_content = (
            "请只根据下面带编号的资料回答，并在结论句末用 [编号] 标明来自哪一块。"
            "不要编资料里没有的例子，不要使用资料里没有的表格名或结论。\n"
            f"{format_context(kept)}"
        )

        messages = [{"role": "system", "content": system_content}] + safe_messages
        response = await run_in_threadpool(
            lambda: dashscope.Generation.call(
                model=settings.MODEL_NAME,
                messages=messages,
                result_format="message",
            )
        )
        answer = response.output.choices[0].message.content or ""
        problems = citation_problems(answer, kept)
        emit(problems)
        if problems:
            yield make_sse(BAD_CITATION)
        else:
            yield make_sse(answer)
        yield "data: [DONE]\n\n"
    except Exception as e:
        print(f"❌ 生成中断异常: {e}")
        yield make_sse(f"系统异常，请稍后重试。", is_status=True)
        return