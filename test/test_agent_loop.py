"""不调用真实模型。用写好的剧本代替模型，检查循环会不会按规则执行工具。"""
import asyncio
import os
import sys
import tempfile
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))
os.environ["LEAVE_LEDGER_PATH"] = str(Path(tempfile.mkdtemp()) / "leave_ledger.json")

from services.agent_loop import (
    AssistantTurn,
    ToolCall,
    ToolResult,
    execute_tool,
    run_agent,
    should_force_handbook,
    should_force_submit,
)
from services.citations import BAD_CITATION, NO_EVIDENCE


def run(history, role, script, execute=execute_tool):
    planned = list(script)

    def complete(messages, tools):
        assert any(item["function"]["name"] == "search_handbook" for item in tools)
        if not planned:
            raise AssertionError("模型被多叫了一次")
        turn = planned.pop(0)
        if turn.tool_calls or planned:
            return turn
        assert any(item.get("role") == "tool" for item in messages)
        return turn

    result = asyncio.run(run_agent(history, role, complete=complete, execute=execute))
    assert planned == []
    return result


def main() -> None:
    balance = run(
        [{"role": "user", "content": "E1023 还剩多少年假？"}],
        "employee",
        [
            AssistantTurn("", [ToolCall("c1", "get_leave_balance", {"employee_id": "E1023"})]),
            AssistantTurn("周宁剩余年假 5 天。", []),
        ],
    )
    assert balance.decision == "回答"
    assert "5" in balance.answer
    assert balance.steps[0]["name"] == "get_leave_balance"
    assert "5" in balance.steps[0]["result"]

    handbook = [{
        "content": "忘打卡须在2个工作日内提交补卡",
        "metadata": {"page": 3, "section": "2.4 打卡与补卡"},
    }]

    def fake_search(name, arguments, role):
        assert role == "hr"
        assert name == "search_handbook"
        return ToolResult("[1] 第3页 2.4 打卡与补卡\n忘打卡须在2个工作日内提交补卡", hits=handbook)

    cited = run(
        [{"role": "user", "content": "忘了打卡怎么办？"}],
        "hr",
        [
            AssistantTurn("", [ToolCall("c1", "search_handbook", {"query": "忘了打卡怎么办"})]),
            AssistantTurn("须在2个工作日内提交补卡。[1]", []),
        ],
        execute=fake_search,
    )
    assert cited.decision == "回答"
    assert "[1]" in cited.answer

    rejected = run(
        [{"role": "user", "content": "忘了打卡怎么办？"}],
        "employee",
        [
            AssistantTurn("", [ToolCall("c1", "search_handbook", {"query": "忘了打卡"})]),
            AssistantTurn("可以随时补，没有次数限制。", []),
        ],
        execute=lambda name, arguments, role: ToolResult("手册原文", hits=handbook),
    )
    assert rejected.answer == BAD_CITATION
    assert rejected.decision == "拒答"

    empty = run(
        [{"role": "user", "content": "公司包不包三餐？"}],
        "guest",
        [
            AssistantTurn("", [ToolCall("c1", "search_handbook", {"query": "三餐"})]),
            AssistantTurn("包晚餐。", []),
        ],
        execute=lambda name, arguments, role: ToolResult(NO_EVIDENCE, empty_handbook=True),
    )
    assert empty.answer == NO_EVIDENCE

    stopped = run(
        [{"role": "user", "content": "一直查"}],
        "employee",
        [AssistantTurn("", [ToolCall(f"c{n}", "get_leave_balance", {"employee_id": "E1023"})]) for n in range(4)],
    )
    assert stopped.decision == "停止"
    assert len(stopped.steps) == 4

    first = execute_tool(
        "submit_leave",
        {"employee_id": "E1023", "leave_type": "年假", "days": "1"},
        "employee",
    )
    assert "待确认" in first.content
    second = execute_tool(
        "submit_leave",
        {"employee_id": "E1023", "leave_type": "年假", "days": "1", "confirmed": "true"},
        "employee",
    )
    assert "已确认" in second.content

    assert should_force_handbook("文件编号是什么？", False) is True
    assert should_force_handbook("你好", False) is False
    assert should_force_handbook("确认", False) is False
    assert should_force_handbook("工号 E1023 还剩多少年假？", False) is False
    assert should_force_handbook("文件编号是什么？", True) is False
    assert should_force_submit("帮工号 E1023 请 1 天年假", [])["employee_id"] == "E1023"
    assert should_force_submit("帮我请 3 天年假", []) is None
    assert should_force_submit("确认", []) is None

    drafted = run(
        [{"role": "user", "content": "帮工号 E1023 请 1 天年假"}],
        "employee",
        [
            AssistantTurn("是否确认提交？", []),
            AssistantTurn("待确认：已为周宁生成年假申请，余额尚未扣减。", []),
        ],
    )
    assert drafted.steps[0]["name"] == "submit_leave"
    assert drafted.steps[0]["arguments"].get("confirmed") is not True
    assert "待确认" in drafted.steps[0]["result"]

    handbook_hit = [{
        "content": "文件编号 LC-HR-HB-2025-01",
        "metadata": {"page": 1, "section": "文件信息"},
    }]

    def search_once(name, arguments, role):
        assert name == "search_handbook"
        assert arguments["query"] == "这本员工手册的文件编号是什么？"
        return ToolResult("[1] 第1页 文件信息\n文件编号 LC-HR-HB-2025-01", hits=handbook_hit)

    forced = run(
        [{"role": "user", "content": "这本员工手册的文件编号是什么？"}],
        "employee",
        [
            AssistantTurn("手册里没有文件编号。", []),
            AssistantTurn("文件编号是 LC-HR-HB-2025-01。[1]", []),
        ],
        execute=search_once,
    )
    assert forced.steps[0]["name"] == "search_handbook"
    assert forced.decision == "回答"
    assert "LC-HR-HB-2025-01" in forced.answer
    print("Agent 循环通过")


if __name__ == "__main__":
    main()
