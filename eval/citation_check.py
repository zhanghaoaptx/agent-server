"""第 8 步：不启动服务、不调用大模型，只检查拒答和引用校验。"""
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services.citations import NO_EVIDENCE, citation_problems, evidence_blocks, format_context

TABLE = {
    "content": "表3-2 法定年休假与司龄假\n司龄假不跨年、不折现",
    "metadata": {"page": 4, "section": "表3-2", "chapter": ""},
}
OTHER = {
    "content": "表3-1 假期一览\n司龄假当年12月31日清零,不折现",
    "metadata": {"page": 3, "section": "表3-1", "chapter": ""},
}


def main() -> None:
    failed = False

    def check(name: str, ok: bool) -> None:
        nonlocal failed
        print(("通过  " if ok else "失败  ") + name)
        failed = failed or not ok

    check("没有检索结果时使用固定拒答", "没有足够依据" in NO_EVIDENCE)
    check("重复块只留一份", len(evidence_blocks([TABLE, dict(TABLE)])) == 1)
    context = format_context([TABLE])
    check("上下文带上本次编号", context.startswith("[1]"))

    check("引用 [1] 且表名在原文里", citation_problems("不能留到明年，见表3-2，不折现。[1]", [TABLE]) == [])
    check("编号超出本次检索", citation_problems("详见[2]。", [TABLE]) == ["[2]"])
    check("表名不在本次检索", citation_problems("见表3-1。", [TABLE]) == ["表3-1"])
    check("原文没有的结论词", citation_problems("不结转、不补偿。[1]", [TABLE]) == ["不结转", "不补偿"])
    check("两块都在时可以引用表3-1", citation_problems("见表3-1，不折现。[2]", [TABLE, OTHER]) == [])

    if failed:
        raise SystemExit(1)
    print("\n引用校验通过。")


if __name__ == "__main__":
    main()
