"""进程内工具表。Agent 循环下一步会按名字从 TOOLS_MAP 里取函数来执行。"""
from .leave_store import get_leave_balance, submit_leave

TOOLS_SCHEMA = [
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
