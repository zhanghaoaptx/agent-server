# services/agent.py
import json
import dashscope
from starlette.concurrency import run_in_threadpool
from core.config import settings
from services.rag import rag_engine
from services.mcp_client import get_mcp_tools_schema, call_mcp_tool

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
        search_results = await run_in_threadpool(
            lambda: rag_engine.search_reranked(user_query, top_k=3, role=role)
        )
        if search_results:
            print(f"🔍 角色 {role} 重排后留下 {len(search_results)} 条，最高分: {search_results[0]['score']:.4f}")
            for idx, res in enumerate(search_results):
                print(f"  - 块{idx+1} [{res['score']:.4f}] acl={res['metadata'].get('acl')}: {res['content'][:30]}...")
        else:
            print(f"🔍 角色 {role} 召回 0 条")
        use_rag = False
        system_content = "你是一个乐于助人的AI助手。"
        if search_results and search_results[0]["score"] > 0.01:
            context_text = "\n\n".join([res['content'] for res in search_results])
            system_content = f"请严格根据以下参考资料回答：\n{context_text}"
            use_rag = True

        messages = [{"role": "system", "content": system_content}] + safe_messages

        # 2. 获取工具
        req_kwargs = {"model": settings.MODEL_NAME, "messages": messages, "result_format": "message"}
        if not use_rag:
            yield make_sse("正在加载外部工具...", is_status=True)
            tools_schema = await get_mcp_tools_schema()
            if tools_schema:
                req_kwargs["tools"] = tools_schema

        # 3. 第一次请求大模型（因为 dashscope 是同步库，用线程池避免阻塞事件循环）
        response = await run_in_threadpool(lambda: dashscope.Generation.call(**req_kwargs))
        message = response.output.choices[0].message

        # 4. 工具调用闭环
        if message.get("tool_calls"):
            messages.append(message)
            for tool_call in message["tool_calls"]:
                func_name = tool_call["function"]["name"]
                func_args = json.loads(tool_call["function"]["arguments"])
                yield make_sse(f"正在通过 MCP 调用 {func_name}...", is_status=True)
                
                # 执行 MCP 工具（自带超时兜底）
                tool_content = await call_mcp_tool(func_name, func_args)
                messages.append({"role": "tool", "tool_call_id": tool_call["id"], "content": tool_content})

            # 第二次请求大模型，流式输出最终回答
            def get_stream():
                return dashscope.Generation.call(model=settings.MODEL_NAME, messages=messages, result_format="message", stream=True, incremental_output=True)
            
            stream = await run_in_threadpool(get_stream)
            for chunk in stream:
                if chunk.status_code == 200:
                    try:
                        yield make_sse(chunk.output.choices[0].message.content)
                    except: pass
        else:
            yield make_sse(message.content)

        yield "data: [DONE]\n\n"
    except Exception as e:
        print(f"❌ 生成中断异常: {e}")
        yield make_sse(f"系统异常，请稍后重试。", is_status=True)
        return