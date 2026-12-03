"""第 10 步：不启动服务、不调用大模型。拿四份记录，看第一处失败停在哪一段。"""
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services.trace import format_trace, locate_failure


def main() -> None:
    failed = False

    def check(name: str, got: str, expected: str) -> None:
        nonlocal failed
        ok = got == expected
        print(("通过  " if ok else "失败  ") + f"{name} → {got}")
        failed = failed or not ok

    check("访客没有权限", locate_failure([], 0, 0, []), "权限")
    check("有权限但一个候选都没有", locate_failure(["employee"], 0, 0, []), "检索")
    check("候选被预算全部丢掉", locate_failure(["employee"], 3, 0, []), "上下文")
    check("引用对不上", locate_failure(["employee"], 30, 2, ["表3-1"]), "引用校验")
    check("各段都通过", locate_failure(["employee"], 30, 2, []), "")

    text = format_trace("司龄假能留到明年吗", "employee", ["employee"], 30, "完成，留下 2 块", ["[1] 第3页 表3-1"], [])
    check("日志里写着第一处", "第一处: 没有失败" in text, True)

    if failed:
        raise SystemExit(1)
    print("\n分段日志检查通过。")


if __name__ == "__main__":
    main()
