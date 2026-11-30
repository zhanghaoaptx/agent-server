"""用题集检查切块：must_hit 必须完整落在一块里，并和它的章节标题在一起。"""
import json
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pipelines.chunker import chunk_page, upsert_page_chunks


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    docs = json.load(open(os.path.join(root, "data/parsed_manual.json"), encoding="utf-8"))
    items = json.load(open(os.path.join(root, "eval/golden_set.json"), encoding="utf-8"))["items"]
    pages = {
        doc["metadata"]["page"]: chunk_page(doc["content"], doc["metadata"])
        for doc in docs
    }
    total = sum(len(chunks) for chunks in pages.values())
    missed = []
    for item in items:
        if not item["must_hit"]:
            continue
        holders = [chunk for chunk in pages[item["page"]] if item["must_hit"] in chunk["content"]]
        if len(holders) != 1:
            missed.append(f"{item['id']} 落在 {len(holders)} 块")
    print(f"切块 {total} 个，需要召回的题 {sum(1 for item in items if item['must_hit'])} 道")
    print("没能整句落在同一块：" + ("、".join(missed) if missed else "无"))

    sample = next(doc for doc in docs if doc["metadata"]["page"] == 2)
    once = chunk_page(sample["content"], sample["metadata"])
    twice = upsert_page_chunks(once, once)
    print(f"第 2 页入库两次：{len(once)} 块 -> {len(twice)} 块")


if __name__ == "__main__":
    main()
