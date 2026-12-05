"""给模型看的工具说明书，以及名字到函数的对照表。

search_handbook 不放进 TOOLS_MAP。它必须使用本次请求的角色做权限过滤，
角色由服务端传入，不能让模型自己填。
"""
from .leave_store import get_leave_balance, submit_leave

TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "search_handbook",
            "description": "检索员工手册。用于考勤、补卡、假期规则、差旅、报销等制度问题。不要用它查某个工号还剩多少天。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "要在手册里查的完整问题"}
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_leave_balance",
            "description": "按工号查询剩余年假和事假。个人余额只能从这个工具来，不能从手册或模型记忆里编。",
            "parameters": {
                "type": "object",
                "properties": {
                    "employee_id": {"type": "string", "description": "工号，例如 E1023"}
                },
                "required": ["employee_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "submit_leave",
            "description": "提交请假。第一次调用只创建待确认申请，不扣余额。用户明确确认后，用相同参数再调用一次，并把 confirmed 设为 true。",
            "parameters": {
                "type": "object",
                "properties": {
                    "employee_id": {"type": "string", "description": "工号，例如 E1023"},
                    "leave_type": {"type": "string", "description": "年假或事假"},
                    "days": {"type": "number", "description": "请假天数"},
                    "confirmed": {
                        "type": "boolean",
                        "description": "只有用户已经回复确认时才传 true",
                    },
                },
                "required": ["employee_id", "leave_type", "days"],
            },
        },
    },
]

TOOLS_MAP = {
    "get_leave_balance": get_leave_balance,
    "submit_leave": submit_leave,
}
