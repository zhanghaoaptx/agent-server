"""第 7 步：不启动网页服务，只检查三个角色的检索结果。

不调用重排，也不让大模型写答案。断言只有一件事：
无权角色的前几块里，不能出现「仅人力资源部」那一块。
"""
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services.rag import HR_FIXTURE, rag_engine

QUESTION = "薪酬带宽明细只允许谁看？"
MARKER = "薪酬带宽明细只允许人力资源部检索"


def forbidden(hits: list[dict]) -> bool:
    return any(MARKER in hit["content"] or hit["metadata"].get("acl") == "hr" for hit in hits)


def main() -> None:
    rag_engine.ensure_access_rules()
    failed = False

    employee = rag_engine.search(QUESTION, top_k=3, role="employee")
    hr = rag_engine.search(QUESTION, top_k=3, role="hr")
    guest = rag_engine.search(QUESTION, top_k=3, role="guest")

    print(f"问题：{QUESTION}")
    for role, hits in (("employee", employee), ("hr", hr), ("guest", guest)):
        print(f"\n{role} 召回 {len(hits)} 条")
        for index, hit in enumerate(hits, start=1):
            print(f"  {index} acl={hit['metadata'].get('acl')} {hit['content'][:28].replace(chr(10), ' ')}")

    if forbidden(employee):
        print("\n失败：员工检索到了人力资源部文档")
        failed = True
    if not any(MARKER in hit["content"] for hit in hr):
        print("\n失败：人力资源部没有检索到自己的测试文档")
        failed = True
    if guest:
        print("\n失败：访客召回不是 0")
        failed = True
    if HR_FIXTURE and not failed:
        print("\n通过：员工和访客都看不到人力资源部那一块，人力资源部能看到。")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
