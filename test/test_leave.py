"""不启动模型，只验证请假账本：待确认不扣余额，确认后只落一张单。"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))
os.environ["LEAVE_LEDGER_PATH"] = str(Path(tempfile.mkdtemp()) / "leave_ledger.json")

from tools.leave_store import get_leave_balance, submit_leave


def main() -> None:
    assert "5" in get_leave_balance("e1023")
    assert "没有工号" in get_leave_balance("E999")

    first = submit_leave("E1023", "年假", 3)
    assert "待确认" in first
    assert "LV-1001" in first
    assert "5" in get_leave_balance("E1023")

    again = submit_leave("E1023", "年假", 3, confirmed=False)
    assert "LV-1001" in again
    assert again.count("LV-") == 1

    committed = submit_leave("E1023", "年假", 3, confirmed=True)
    assert "已确认 LV-1001" in committed
    assert "剩余 2" in committed or "剩余 2.0" in committed

    repeated = submit_leave("E1023", "年假", 3, confirmed=True)
    assert "已经落单" in repeated
    balance = get_leave_balance("E1023")
    assert "年假 2" in balance

    second = submit_leave("E1023", "年假", 1)
    assert "待确认" in second
    assert "LV-1002" in second
    assert "已确认 LV-1002" in submit_leave("E1023", "年假", 1, confirmed=True)
    assert "年假 1" in get_leave_balance("E1023")

    refused = submit_leave("E1024", "年假", 3)
    assert "只剩 2" in refused
    assert "年假 2" in get_leave_balance("E1024")
    print("请假账本通过")


if __name__ == "__main__":
    main()
