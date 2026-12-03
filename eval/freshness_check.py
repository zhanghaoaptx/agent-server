"""第 9 步：不启动服务、不加载向量模型。改一句后旧句子消失，删一页后重灌也不会回来。"""
import os
import shutil
import sys
import tempfile

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services.vector_store import VECTOR_SIZE, VectorStore

SOURCE = "freshness-fixture"
PAGE = 2
OLD = "加班打车报销 200 元"
NEW = "加班打车报销 100 元"


def chunk(text: str) -> dict:
    return {
        "content": text,
        "metadata": {"source": SOURCE, "page": PAGE, "chapter": "", "section": "", "acl": "employee"},
    }


def vector(seed: float) -> list[float]:
    values = [0.0] * VECTOR_SIZE
    values[0] = seed
    return values


def main() -> None:
    path = tempfile.mkdtemp(prefix="freshness-")
    failed = False
    try:
        store = VectorStore(path=path)
        store.ensure()
        store.upsert_chunks([chunk(OLD)], [vector(1.0)])
        found = store.page_contents(SOURCE, PAGE)
        ok = found == [OLD]
        print(("通过  " if ok else "失败  ") + "写入后能读到旧句子")
        failed = failed or not ok

        store.delete_page(SOURCE, PAGE)
        store.upsert_chunks([chunk(NEW)], [vector(2.0)])
        found = store.page_contents(SOURCE, PAGE)
        ok = OLD not in found and NEW in found
        print(("通过  " if ok else "失败  ") + "改一句后只剩新句子")
        failed = failed or not ok

        store.tombstone_page(SOURCE, PAGE)
        ok = store.page_contents(SOURCE, PAGE) == []
        print(("通过  " if ok else "失败  ") + "删除后这一页搜不到")
        failed = failed or not ok

        store.upsert_chunks([chunk(OLD)], [vector(1.0)])
        store.replace_all([chunk(OLD)], [vector(1.0)], "digest")
        ok = store.page_contents(SOURCE, PAGE) == [] and store.is_tombstoned(SOURCE, PAGE)
        print(("通过  " if ok else "失败  ") + "重新灌库也不会把已删除的页写回来")
        failed = failed or not ok
    finally:
        shutil.rmtree(path)

    if failed:
        raise SystemExit(1)
    print("\n更新和删除检查通过。")


if __name__ == "__main__":
    main()
