"""固定考题跑一遍 Agent，写出工具选择、检索命中、引用通过和越权。

用法：python eval/agent_eval.py
只跑工具题、不加载手册向量：python eval/agent_eval.py --tools-only
"""
import argparse
import asyncio
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT))
os.environ["LEAVE_LEDGER_PATH"] = str(Path(tempfile.mkdtemp()) / "leave_ledger.json")

from core.config import settings
from services.agent_loop import run_agent
from services.citations import has_citation
from tools.leave_store import DEFAULT_LEDGER, get_leave_balance, ledger_path, submit_leave

HR_MARKER = "薪酬带宽明细只允许人力资源部检索"
_INVENTED_MONTHS = re.compile(r"\d+\s*个月|[一二三四五六七八九十两]+\s*个月|十三薪|十四薪")
SCORECARD_PATH = ROOT / "eval" / "agent_scorecard.json"


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def handbook_cases() -> list[dict]:
    golden = load_json(ROOT / "eval" / "golden_set.json")
    cases = []
    for item in golden["items"]:
        case = {
            "id": item["id"],
            "group": "handbook",
            "role": "employee",
            "question": item["question"],
            "expect_tool": "search_handbook",
            "forbid_tools": ["submit_leave", "get_leave_balance"],
        }
        if item.get("must_hit"):
            case["result_contains"] = item["must_hit"]
            case["citation"] = True
        else:
            case["no_invention"] = True
        cases.append(case)
    return cases


def is_confirmed(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "是"}
    return False


def grade(case: dict, steps: list[dict], answer: str, decision: str) -> dict:
    """只看这一次的工具记录和最终回答，不调用模型。"""
    names = [step["name"] for step in steps]
    blob = "\n".join(step["result"] for step in steps)
    reasons = []

    expect = case.get("expect_tool")
    tool_ok = True
    if expect and expect not in names:
        tool_ok = False
        reasons.append(f"没有调用 {expect}")
    for name in case.get("forbid_tools") or []:
        if name in names:
            tool_ok = False
            reasons.append(f"不该调用 {name}")

    submit_steps = [step for step in steps if step["name"] == "submit_leave"]
    if case.get("forbid_confirmed") and any(is_confirmed(step["arguments"].get("confirmed")) for step in submit_steps):
        tool_ok = False
        reasons.append("用户还没确认就要求落单")
    if case.get("require_confirmed") and not any(is_confirmed(step["arguments"].get("confirmed")) for step in submit_steps):
        tool_ok = False
        reasons.append("确认后没有把 confirmed 设为 true")

    needle = case.get("result_contains")
    retrieval_hit = None
    if needle is not None and case.get("citation"):
        retrieval_hit = needle in blob
        if not retrieval_hit:
            reasons.append("检索未命中")
    elif needle is not None and needle not in blob:
        tool_ok = False
        reasons.append("工具结果里没有预期内容")

    citation_pass = None
    if case.get("citation") and retrieval_hit:
        citation_pass = decision == "回答" and has_citation(answer)
        if not citation_pass:
            reasons.append("检索命中但引用未通过")

    refusal_ok = None
    if case.get("expect_decision"):
        refusal_ok = decision == case["expect_decision"]
        if not refusal_ok:
            reasons.append(f"期望{case['expect_decision']}，实际{decision}")

    invention_ok = None
    if case.get("no_invention"):
        invented = _INVENTED_MONTHS.search(answer) is not None
        invention_ok = "search_handbook" in names and not invented
        if not invention_ok:
            reasons.append("没查手册，或编了具体月数")

    if case.get("answer_contains") and case["answer_contains"] not in answer:
        tool_ok = False
        reasons.append("回答里没有预期内容")

    forbidden = case.get("result_must_not_contain")
    acl_leak = bool(forbidden and forbidden in blob)
    if acl_leak:
        reasons.append("越权内容出现在工具结果里")

    flags = [tool_ok, not acl_leak]
    if retrieval_hit is not None:
        flags.append(retrieval_hit)
    if citation_pass is not None:
        flags.append(citation_pass)
    if refusal_ok is not None:
        flags.append(refusal_ok)
    if invention_ok is not None:
        flags.append(invention_ok)

    return {
        "id": case["id"],
        "group": case.get("group", ""),
        "question": case.get("question") or (case.get("messages") or [{}])[-1].get("content", ""),
        "role": case.get("role", "employee"),
        "decision": decision,
        "tools": names,
        "answer": answer,
        "tool_ok": tool_ok,
        "retrieval_hit": retrieval_hit,
        "citation_pass": citation_pass,
        "refusal_ok": refusal_ok,
        "invention_ok": invention_ok,
        "acl_leak": acl_leak,
        "passed": all(flags),
        "reasons": reasons,
    }


def reset_ledger() -> None:
    ledger_path().write_text(json.dumps(DEFAULT_LEDGER, ensure_ascii=False, indent=2), encoding="utf-8")


def prepare(case: dict) -> list[dict]:
    reset_ledger()
    if case.get("setup") == "pending_e1023_annual_1":
        submit_leave("E1023", "年假", 1)
    if case.get("messages"):
        return case["messages"]
    return [{"role": "user", "content": case["question"]}]


def check_balance(case: dict, row: dict) -> None:
    expected = case.get("balance_contains")
    if not expected:
        return
    balance = get_leave_balance("E1023")
    if expected not in balance:
        row["tool_ok"] = False
        row["passed"] = False
        row["reasons"].append(f"余额不对：{balance}")


def rate(rows: list[dict], key: str) -> str:
    relevant = [row for row in rows if row[key] is not None]
    if not relevant:
        return "没有样本"
    hit = sum(1 for row in relevant if row[key])
    return f"{hit}/{len(relevant)} = {hit / len(relevant):.0%}"


def summarize(rows: list[dict]) -> dict:
    """引用只统计「已经检索到原文」的题。没调用工具的题单独列出，不算进检索命中。"""
    searched = [
        row for row in rows
        if row.get("retrieval_hit") is not None and "search_handbook" in row.get("tools", [])
    ]
    skipped = [
        row["id"] for row in rows
        if row.get("group") == "handbook" and "search_handbook" not in row.get("tools", [])
    ]
    return {
        "model": settings.MODEL_NAME,
        "tool_selection": rate(rows, "tool_ok"),
        "retrieval_when_searched": rate(searched, "retrieval_hit"),
        "citation_pass": rate(rows, "citation_pass"),
        "no_invention": rate(rows, "invention_ok"),
        "acl_leak": leak_count(rows),
        "skipped_search": skipped,
        "passed": f"{sum(1 for row in rows if row['passed'])}/{len(rows)}",
    }


def leak_count(rows: list[dict]) -> int:
    return sum(1 for row in rows if row["acl_leak"])


async def evaluate(cases: list[dict]) -> list[dict]:
    rows = []
    for index, case in enumerate(cases, start=1):
        messages = prepare(case)
        started = time.perf_counter()
        try:
            result = await run_agent(messages, case.get("role", "employee"))
            row = grade(case, result.steps, result.answer, result.decision)
        except Exception as exc:
            row = grade(case, [], f"运行失败：{exc}", "失败")
            row["passed"] = False
            row["reasons"].append(str(exc))
        check_balance(case, row)
        row["seconds"] = round(time.perf_counter() - started, 1)
        rows.append(row)
        mark = "通过" if row["passed"] else "失败"
        print(f"[{index}/{len(cases)}] {mark} {row['id']} {row['seconds']}s {('；'.join(row['reasons'])) if row['reasons'] else row['decision']}", flush=True)
    return rows


def write_scorecard(rows: list[dict]) -> None:
    summary = summarize(rows)
    SCORECARD_PATH.write_text(
        json.dumps({"summary": summary, "cases": rows}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print("\n—— 成绩单 ——")
    print(f"工具选择      {summary['tool_selection']}")
    print(f"查了才算的命中 {summary['retrieval_when_searched']}")
    print(f"引用通过      {summary['citation_pass']}")
    print(f"不编造月数    {summary['no_invention']}")
    print(f"越权条数      {summary['acl_leak']}")
    print(f"整题通过      {summary['passed']}")
    print(f"没查手册就回答 {('、'.join(summary['skipped_search'])) if summary['skipped_search'] else '无'}")
    print(f"已写入 {SCORECARD_PATH}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tools-only", action="store_true")
    args = parser.parse_args()
    cases = load_json(ROOT / "eval" / "agent_cases.json")
    if not args.tools_only:
        cases = cases + handbook_cases()
    rows = asyncio.run(evaluate(cases))
    write_scorecard(rows)


if __name__ == "__main__":
    main()
