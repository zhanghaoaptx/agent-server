import asyncio
import json

from services.agent_loop import AgentResult, run_agent
from services.trace import format_agent_trace


def make_sse(content: str, is_status: bool = False) -> str:
    if is_status:
        payload = json.dumps({"type": "status", "content": content}, ensure_ascii=False)
    else:
        payload = json.dumps({"choices": [{"delta": {"content": content}}]}, ensure_ascii=False)
    return f"data: {payload}\n\n"


async def generate_stream(history_messages: list, role: str = "employee"):
    """状态句和最终回答共用同一个循环。状态先放进队列，页面才能在模型返回前看到。"""
    queue: asyncio.Queue = asyncio.Queue()

    async def drive() -> None:
        try:
            result = await run_agent(history_messages, role, on_status=queue.put_nowait)
            await queue.put(result)
        except Exception as exc:
            await queue.put(exc)

    task = asyncio.create_task(drive())
    try:
        while True:
            item = await queue.get()
            if isinstance(item, Exception):
                print(f"❌ 生成中断异常: {item}")
                yield make_sse("系统异常，请稍后重试。", is_status=True)
                break
            if isinstance(item, AgentResult):
                print(format_agent_trace(item.question, item.role, item.steps, item.decision))
                yield make_sse(item.answer)
                yield "data: [DONE]\n\n"
                break
            yield make_sse(item, is_status=True)
    finally:
        await task
