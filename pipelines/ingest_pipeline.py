# pipelines/ingest_pipeline.py
import hashlib
import json
import os

from pipelines.chunker import chunk_page
from services.rag import rag_engine


def ingest_from_json(json_path: str):
    if not os.path.exists(json_path):
        raise FileNotFoundError(f"找不到缓存文件: {json_path}")

    digest = hashlib.sha256(open(json_path, "rb").read()).hexdigest()
    rag_engine.store.ensure()

    if rag_engine.store.current_digest() == digest and rag_engine.store.count() > 0:
        print(f"向量库已有这份手册的 {rag_engine.store.count()} 块，跳过灌入")
    else:
        _write_manual(json_path, digest)
    rag_engine.ensure_access_rules()


def _write_manual(json_path: str, digest: str) -> None:

    print(f"📦 正在读取本地解析数据: {json_path}")
    with open(json_path, "r", encoding="utf-8") as f:
        docs = json.load(f)

    chunks = [chunk for doc in docs for chunk in chunk_page(doc["content"], doc["metadata"])]
    
    # 向量库的删除操作在哪儿
    kept = [
        chunk for chunk in chunks
        if not rag_engine.store.is_tombstoned(chunk["metadata"]["source"], chunk["metadata"]["page"])
    ]
    skipped = len(chunks) - len(kept)
    if skipped:
        print(f"有 {skipped} 块属于已删除的页，不会写回向量库")
    chunks = kept
    print(f"🚀 准备将 {len(docs)} 页、{len(chunks)} 块写入向量库...")
    vectors = rag_engine.embed_texts([chunk["content"] for chunk in chunks])
    rag_engine.store.replace_all(chunks, vectors, digest)
    print(f"🎉 向量库写入完成，当前 {rag_engine.store.count()} 块。")


if __name__ == "__main__":
    ingest_from_json("data/parsed_manual.json")
