"""对外暴露的业务工具。天气和股价不再放在这里，面试演示只用手册和请假。"""
from fastmcp import FastMCP

from tools.leave_store import get_leave_balance, submit_leave

mcp = FastMCP("Enterprise-Tools")
mcp.tool()(get_leave_balance)
mcp.tool()(submit_leave)

if __name__ == "__main__":
    mcp.run(transport="stdio")
