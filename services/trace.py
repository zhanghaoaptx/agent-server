"""一次问答的分段记录。出错时看「第一处」，不用把整段回答重读一遍。"""
import json


def locate_failure(allowed: list, vector_count: int, context_count: int, problems: list[str]) -> str:
    """返回第一个失败的阶段。空字符串表示各段都过了。"""
    if not allowed:
        return "权限"
    if vector_count == 0:
        return "检索"
    if context_count == 0:
        return "上下文"
    if problems:
        return "引用校验"
    return ""


def format_trace(
    question: str,
    role: str,
    allowed: list,
    vector_count: int,
    rerank: str,
    context_labels: list[str],
    problems: list[str],
) -> str:
    stop = locate_failure(allowed, vector_count, len(context_labels), problems)
    if not allowed or vector_count == 0 or not context_labels:
        citation = "未执行"
    elif problems:
        citation = "未通过 " + "、".join(problems)
    else:
        citation = "通过"
    lines = [
        "—— 问答分段 ——",
        f"问题: {question}",
        f"权限: 角色 {role}，允许 {('、'.join(allowed)) if allowed else '无'}",
        f"检索: 向量候选 {vector_count}",
        f"重排: {rerank}",
        f"上下文: {('；'.join(context_labels)) if context_labels else '无'}",
        f"引用校验: {citation}",
        f"第一处: {stop or '没有失败'}",
    ]
    return "\n".join(lines)


def format_agent_trace(question: str, role: str, steps: list[dict], decision: str) -> str:
    """一次请求里模型实际调了哪些工具。面试时拿这条讲失败停在哪。"""
    lines = [
        "—— Agent 轨迹 ——",
        f"问题: {question}",
        f"角色: {role}",
    ]
    if not steps:
        lines.append("工具: 无")
    for index, step in enumerate(steps, start=1):
        arguments = json.dumps(step["arguments"], ensure_ascii=False)
        preview = " ".join(step["result"].split())[:80]
        lines.append(f"{index}. {step['name']} {arguments} → {preview}")
    lines.append(f"结果: {decision}")
    return "\n".join(lines)
