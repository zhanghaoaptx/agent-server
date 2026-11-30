# services/mcp_client.py
import sys

import anyio
from fastmcp import Client
from fastmcp.client.transports import StdioTransport

# 用当前虚拟环境的解释器，避免子进程找不到 python。
transport = StdioTransport(command=sys.executable, args=["mcp_server.py"])

async def get_mcp_tools_schema() -> list:
    """获取 MCP 工具并转换为大模型需要的 Schema，带容错兜底"""
    try:
        async with Client(transport) as client:
            tools = await client.list_tools()
            schema = []
            for t in tools:
                schema.append({
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        # FastMCP 已经自动生成了 inputSchema
                        "parameters": t.inputSchema 
                    }
                })
            return schema
    except Exception as e:
        print(f"❌ 获取 MCP 工具失败，降级为无工具模式: {e}")
        return []

async def call_mcp_tool(name: str, arguments: dict, timeout: float = 30.0) -> str:
    """执行 MCP 工具，带企业级超时兜底"""
    try:
        # 强超时控制，防止外部 API 卡死拖垮整个 FastAPI 服务
        with anyio.fail_after(timeout):
            async with Client(transport) as client:
                result = await client.call_tool(name, arguments=arguments)
                return result.content[0].text
    except TimeoutError:
        return f"工具执行超时（>{timeout}秒），请稍后重试。"
    except Exception as e:
        return f"工具执行异常：{str(e)}"