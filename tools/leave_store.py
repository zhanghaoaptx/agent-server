"""假期余额和请假单。数据在一个 JSON 文件里，方便面试时打开给面试官看。

写操作分两步：submit_leave 只生成待确认申请，confirm 为 true 的下一次调用才扣余额。
同一张待确认申请重复确认，不会再插第二条。
"""
import json
import os
import threading
from pathlib import Path

_LOCK = threading.Lock()

DEFAULT_LEDGER = {
    "employees": {
        "E1023": {"name": "周宁", "balances": {"年假": 5, "事假": 10}},
        "E1024": {"name": "李岚", "balances": {"年假": 2, "事假": 10}},
    },
    "pending": {},
    "requests": [],
}


def ledger_path() -> Path:
    """账本文件位置。测试时设置 LEAVE_LEDGER_PATH，避免改到演示数据。"""
    override = os.environ.get("LEAVE_LEDGER_PATH")
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[1] / "data" / "leave_ledger.json"


def _read() -> dict:
    path = ledger_path()
    if not path.exists():
        return json.loads(json.dumps(DEFAULT_LEDGER))
    return json.loads(path.read_text(encoding="utf-8"))


def _write(ledger: dict) -> None:
    path = ledger_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")


def _normalize_days(days: float) -> float | None:
    try:
        number = round(float(days), 1)
    except (TypeError, ValueError):
        return None
    if number <= 0 or number > 30:
        return None
    return number


def get_leave_balance(employee_id: str) -> str:
    """按工号查询剩余假期。数字只来自账本，不来自模型。"""
    employee_id = employee_id.strip().upper()
    with _LOCK:
        employee = _read()["employees"].get(employee_id)
    if employee is None:
        return f"没有工号 {employee_id}。已知工号是 E1023（周宁）和 E1024（李岚）。"
    parts = [f"{name} {amount} 天" for name, amount in employee["balances"].items()]
    return f"{employee['name']}（{employee_id}）剩余：" + "，".join(parts) + "。"


def submit_leave(employee_id: str, leave_type: str, days: float, confirmed: bool = False) -> str:
    """提交请假。第一次只创建待确认申请；用户明确确认后再次调用，confirmed 传 true 才扣余额。"""
    employee_id = employee_id.strip().upper()
    leave_type = leave_type.strip()
    amount = _normalize_days(days)
    if amount is None:
        return "请假天数无效。请给 0 到 30 之间的天数，例如 3 或 0.5。"

    with _LOCK:
        ledger = _read()
        employee = ledger["employees"].get(employee_id)
        if employee is None:
            return f"没有工号 {employee_id}，未创建申请。"
        balance = employee["balances"].get(leave_type)
        if balance is None:
            known = "、".join(employee["balances"])
            return f"{employee['name']}没有「{leave_type}」。可以请的种类：{known}。"
        pending = ledger["pending"].get(employee_id)
        same = (
            pending is not None
            and pending["leave_type"] == leave_type
            and pending["days"] == amount
        )
        if confirmed and same:
            return _commit(ledger, employee_id, pending)
        if confirmed and pending is None and _same_request(_latest(ledger, employee_id), leave_type, amount):
            latest = _latest(ledger, employee_id)
            left = employee["balances"][leave_type]
            return (
                f"申请号 {latest['request_id']} 已经落单，没有重复扣减。"
                f"当前{leave_type}余额 {left} 天。"
            )
        if confirmed:
            return "没有与这次参数一致的待确认申请。请先调用 submit_leave，且不要把 confirmed 设为 true。"
        if amount > balance:
            return (
                f"{employee['name']}的{leave_type}只剩 {balance} 天，"
                f"无法请 {amount} 天。未创建申请，余额未变。"
            )
        if not same:
            pending = {
                "request_id": _next_id(ledger),
                "employee_id": employee_id,
                "name": employee["name"],
                "leave_type": leave_type,
                "days": amount,
            }
            ledger["pending"][employee_id] = pending
            _write(ledger)

    return (
        f"待确认：为 {pending['name']}（{employee_id}）请 {amount} 天{leave_type}，"
        f"申请号 {pending['request_id']}。余额尚未扣减。"
        f"请让用户回复确认；确认后再次调用 submit_leave，并把 confirmed 设为 true。"
    )


def _latest(ledger: dict, employee_id: str) -> dict | None:
    matches = [item for item in ledger["requests"] if item["employee_id"] == employee_id]
    if not matches:
        return None
    return matches[-1]


def _same_request(request: dict | None, leave_type: str, amount: float) -> bool:
    return (
        request is not None
        and request["leave_type"] == leave_type
        and request["days"] == amount
    )


def _next_id(ledger: dict) -> str:
    used = [item["request_id"] for item in ledger["requests"]]
    used.extend(item["request_id"] for item in ledger["pending"].values())
    highest = 1000
    for request_id in used:
        number = int(request_id.removeprefix("LV-"))
        if number > highest:
            highest = number
    return f"LV-{highest + 1}"


def _commit(ledger: dict, employee_id: str, pending: dict) -> str:
    """把待确认申请落成正式单。同一申请号已经存在时，直接返回那一张。"""
    existing = next(
        (item for item in ledger["requests"] if item["request_id"] == pending["request_id"]),
        None,
    )
    if existing is not None:
        return (
            f"申请号 {existing['request_id']} 已经落单，没有重复扣减。"
            f"当前{existing['leave_type']}余额 {ledger['employees'][employee_id]['balances'][existing['leave_type']]} 天。"
        )

    employee = ledger["employees"][employee_id]
    employee["balances"][pending["leave_type"]] = round(
        employee["balances"][pending["leave_type"]] - pending["days"], 1
    )
    ledger["requests"].append(dict(pending))
    ledger["pending"].pop(employee_id, None)
    _write(ledger)
    left = employee["balances"][pending["leave_type"]]
    return (
        f"已确认 {pending['request_id']}：{pending['name']}请 {pending['days']} 天{pending['leave_type']}。"
        f"剩余 {left} 天。"
    )
