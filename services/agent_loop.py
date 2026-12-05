"""模型决定下一步，这里负责执行，最多四轮。

模型看不到数据库，也改不了角色。它只能返回工具名和参数。
"""
import asyncio
import json
import re
from dataclasses import dataclass, field

import dashscope

from core.config import settings
from services.citations import BAD_CITATION, NO_EVIDENCE, citation_problems, evidence_blocks, format_context, has_citation
from tools.registry import TOOLS_MAP, TOOLS_SCHEMA

MAX_STEPS = 4
STEP_LIMIT = "这个问题的步骤超过了 4 步，已停止。请把问题拆短一些。"
EMPTY_QUESTION = "请输入问题。"

SYSTEM = """你是临川智联的员工手册办事助手。你自己没有手册原文，也没有任何人的假期余额。

1. 只要问题涉及制度、流程、审批、地址、电话、文件编号、税号、金额、天数口径或版本是否有效，第一步必须调用 search_handbook。没拿到工具结果之前，禁止回答事实，也禁止说「手册里没有」「不在范围内」「无法提供」。
2. 工具返回资料后，回答必须在结论句末用 [编号] 引用。资料不足时才可以说手册里没有足够依据。
3. 某个工号还剩多少假：只调用 get_leave_balance。天数必须与工具原文一致，不要改去查手册。
4. 用户已经给出工号、假种和天数时，立刻调用 submit_leave，不要先用文字问是否确认。待确认文案以工具返回为准。只有用户最新一句明确表示确认，才用相同参数再调用，并把 confirmed 设为 true。不知道工号时先问，不要猜，也不要查手册。
5. 只有问候、感谢，才直接短答、不调用工具。
"""

_GREETING = re.compile(r"^\s*(你好|您好|嗨|hi|hello|谢谢|感谢)[!！。.…\s]*$", re.IGNORECASE)
_PERSONAL_LEAVE = re.compile(r"工号|还剩|余额|请假|帮我请|帮工号|E\d{3,}", re.IGNORECASE)
_EMPLOYEE_ID = re.compile(r"E\d{3,}", re.IGNORECASE)
_LEAVE_DAYS = re.compile(r"(\d+(?:\.\d+)?)\s*天")
_LEAVE_TYPE = re.compile(r"年假|事假")
_CONFIRMATION = {"确认", "确定", "好的", "可以"}

STATUS = {
    "search_handbook": "正在查员工手册...",
    "get_leave_balance": "正在查假期余额...",
    "submit_leave": "正在处理请假申请...",
}


@dataclass
class ToolCall:
    """模型提出的一次调用。arguments 已经从 JSON 字符串变成字典。"""
    id: str
    name: str
    arguments: dict


@dataclass
class AssistantTurn:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)

    def as_message(self) -> dict:
        """写回对话。工具参数重新变成字符串，这是接口要求的格式。"""
        message = {"role": "assistant", "content": self.content or ""}
        if self.tool_calls:
            message["tool_calls"] = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.name,
                        "arguments": json.dumps(call.arguments, ensure_ascii=False),
                    },
                }
                for call in self.tool_calls
            ]
        return message


@dataclass
class ToolResult:
    content: str
    hits: list[dict] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    empty_handbook: bool = False


@dataclass
class LoopState:
    messages: list
    question: str
    role: str
    steps: list[dict] = field(default_factory=list)
    hits: list[dict] = field(default_factory=list)
    handbook_empty: bool = False

    def record(self, call: ToolCall, result: ToolResult) -> None:
        if call.name == "search_handbook":
            self.hits = result.hits
            self.handbook_empty = result.empty_handbook
        self.steps.append({
            "name": call.name,
            "arguments": call.arguments,
            "result": result.content,
            "labels": result.labels,
        })


@dataclass
class AgentResult:
    answer: str
    steps: list[dict]
    decision: str
    question: str
    role: str


def conversation(history: list[dict]) -> list[dict]:
    """只保留用户和助手的正文。客户端传来的 system 消息不采用。"""
    kept = []
    for item in history or []:
        role = item.get("role")
        content = item.get("content")
        if role in {"user", "assistant"} and isinstance(content, str) and content.strip():
            kept.append({"role": role, "content": content})
    return kept[-6:]


def begin_state(history: list[dict], role: str) -> LoopState:
    convo = conversation(history)
    question = ""
    for item in reversed(convo):
        if item["role"] == "user":
            question = item["content"]
            break
    return LoopState(
        messages=[{"role": "system", "content": SYSTEM}, *convo],
        question=question,
        role=role,
    )


def parse_arguments(raw) -> dict:
    """模型有时给字典，有时给 JSON 字符串。两种都收成字典。"""
    if isinstance(raw, dict):
        return raw
    if not raw or not isinstance(raw, str):
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if not isinstance(data, dict):
        return {}
    return data


def parse_assistant(message: dict) -> AssistantTurn:
    content = message.get("content") or ""
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") if isinstance(part, dict) else str(part)
            for part in content
        )
    calls = []
    for index, raw in enumerate(message.get("tool_calls") or []):
        function = raw.get("function") or {}
        calls.append(ToolCall(
            id=str(raw.get("id") or f"call-{index}"),
            name=function.get("name") or "",
            arguments=parse_arguments(function.get("arguments")),
        ))
    return AssistantTurn(content=content, tool_calls=calls)


def _as_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "是"}
    return False


def _handbook_labels(hits: list[dict]) -> list[str]:
    labels = []
    for index, item in enumerate(hits, start=1):
        meta = item.get("metadata") or {}
        place = meta.get("section") or meta.get("chapter") or ""
        labels.append(f"[{index}] 第{meta.get('page')}页 {place}".strip())
    return labels


def execute_tool(name: str, arguments: dict, role: str) -> ToolResult:
    """执行一个工具。查手册在本进程做，这样不用每次重新加载向量模型。"""
    arguments = arguments or {}
    if name == "search_handbook":
        query = str(arguments.get("query") or "").strip()
        if not query:
            return ToolResult("缺少 query。请传入要检索的问题。")
        try:
            from services.rag import rag_engine
            results, _info = rag_engine.search_reranked(query, top_k=3, role=role)
        except Exception as exc:
            return ToolResult(f"查手册失败：{exc}")
        kept = evidence_blocks(results)
        if not kept:
            return ToolResult(NO_EVIDENCE, empty_handbook=True)
        return ToolResult(format_context(kept), hits=kept, labels=_handbook_labels(kept))

    function = TOOLS_MAP.get(name)
    if function is None:
        return ToolResult(f"没有工具 {name}。")
    try:
        if name == "get_leave_balance":
            text = function(str(arguments.get("employee_id") or ""))
        elif name == "submit_leave":
            text = function(
                str(arguments.get("employee_id") or ""),
                str(arguments.get("leave_type") or ""),
                arguments.get("days"),
                confirmed=_as_bool(arguments.get("confirmed", False)),
            )
        else:
            text = function(**arguments)
    except Exception as exc:
        return ToolResult(f"工具执行失败：{exc}")
    return ToolResult(text)


def should_force_submit(question: str, steps: list[dict]) -> dict | None:
    """工号、天数、假种都已经写在问题里，模型却没提交申请时，补一次待确认调用。"""
    if any(step["name"] == "submit_leave" for step in steps):
        return None
    if "请" not in question:
        return None
    employee_id = _EMPLOYEE_ID.search(question)
    days = _LEAVE_DAYS.search(question)
    leave_type = _LEAVE_TYPE.search(question)
    if not employee_id or not days or not leave_type:
        return None
    return {
        "employee_id": employee_id.group(0).upper(),
        "leave_type": leave_type.group(0),
        "days": float(days.group(1)),
    }


def should_force_handbook(question: str, used_tools: bool) -> bool:
    """模型没调工具就想回答制度题时，用用户原话补一次手册检索。

    问候、确认请假、查询个人余额不补。这三类要么不该查手册，要么该走另一个工具。
    """
    if used_tools:
        return False
    text = question.strip()
    if _GREETING.match(text) or text in _CONFIRMATION:
        return False
    if _PERSONAL_LEAVE.search(text):
        return False
    return True


def finalize(state: LoopState, content: str) -> tuple[str, str]:
    """手册题对不上引用就整段拒绝。余额和请假的文字不套用这道检查。"""
    used = {step["name"] for step in state.steps}
    leave_used = bool(used & {"get_leave_balance", "submit_leave"})
    if state.handbook_empty and "search_handbook" in used and not leave_used:
        return NO_EVIDENCE, "拒答"
    if state.hits and (citation_problems(content, state.hits) or not has_citation(content)):
        return BAD_CITATION, "拒答"
    return content or "没有生成回答。", "回答"


def tool_message(call: ToolCall, result: ToolResult) -> dict:
    return {
        "role": "tool",
        "tool_call_id": call.id,
        "name": call.name,
        "content": result.content,
    }


def dashscope_complete(messages: list, tools: list) -> AssistantTurn:
    dashscope.api_key = settings.DASHSCOPE_API_KEY
    response = dashscope.Generation.call(
        model=settings.MODEL_NAME,
        messages=messages,
        tools=tools,
        result_format="message",
    )
    if getattr(response, "status_code", None) != 200:
        code = getattr(response, "code", "")
        message = getattr(response, "message", "")
        raise RuntimeError(f"模型调用失败：{code} {message}")
    choices = response.output.choices
    if not choices:
        raise RuntimeError("模型没有返回内容")
    return parse_assistant(choices[0].message)


async def run_agent(
    history: list,
    role: str = "employee",
    complete=dashscope_complete,
    execute=execute_tool,
    on_status=None,
) -> AgentResult:
    """把循环跑完。on_status 用来在每个工具开始前通知页面。"""
    def report(text: str) -> None:
        if on_status is not None:
            on_status(text)

    state = begin_state(history, role)
    if not state.question:
        return AgentResult(EMPTY_QUESTION, [], "回答", state.question, role)

    for _ in range(MAX_STEPS):
        report("正在思考...")
        turn = await asyncio.to_thread(complete, state.messages, TOOLS_SCHEMA)
        if not turn.tool_calls:
            pending = should_force_submit(state.question, state.steps)
            if pending is not None:
                call = ToolCall("fallback-submit", "submit_leave", pending)
                report(STATUS["submit_leave"])
                result = await asyncio.to_thread(execute, call.name, call.arguments, role)
                state.messages.append(turn.as_message())
                state.record(call, result)
                state.messages.append(tool_message(call, result))
                continue
            if should_force_handbook(state.question, bool(state.steps)):
                call = ToolCall("fallback-search", "search_handbook", {"query": state.question})
                report(STATUS["search_handbook"])
                result = await asyncio.to_thread(execute, call.name, call.arguments, role)
                state.messages.append(turn.as_message())
                state.record(call, result)
                state.messages.append(tool_message(call, result))
                continue
            answer, decision = finalize(state, turn.content)
            return AgentResult(answer, state.steps, decision, state.question, role)
        state.messages.append(turn.as_message())
        for call in turn.tool_calls:
            report(STATUS.get(call.name, "正在调用工具..."))
            result = await asyncio.to_thread(execute, call.name, call.arguments, role)
            state.record(call, result)
            state.messages.append(tool_message(call, result))

    return AgentResult(STEP_LIMIT, state.steps, "停止", state.question, role)
