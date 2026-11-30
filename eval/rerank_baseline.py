"""第 6 步：向量先取前 30 块，再用交叉编码器重排，量 Recall@5、MRR 和耗时。

本地交叉编码器大约 1GB，这台机器下载太慢。这里用通义的 gte-rerank-v2，
它和 bge-reranker 一样：问题和一块原文放在一起打分，而不是两条向量比方向。
"""
import hashlib
import json
import os
import sys
import time

import dashscope
import numpy as np
from dashscope import TextReRank

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.config import settings
from eval.retrieval_baseline import first_rank, mrr, recall_at_k
from pipelines.chunker import chunk_page
from services.rag import model

CANDIDATES = 30
RERANK_MODEL = TextReRank.Models.gte_rerank_v2
dashscope.api_key = settings.DASHSCOPE_API_KEY


def load_chunk_vectors(contents: list[str]) -> np.ndarray:
    digest = hashlib.sha256("\n".join(contents).encode()).hexdigest()
    cache = "/tmp/agent_server_chunk_vectors.npy"
    key_path = cache + ".key"
    if os.path.exists(cache) and os.path.exists(key_path) and open(key_path, encoding="utf-8").read() == digest:
        print("使用已缓存的切块向量", flush=True)
        vectors = np.load(cache)
    else:
        print("正在编码全部切块...", flush=True)
        vectors = np.asarray(model.encode(contents, return_dense=True)["dense_vecs"])
        np.save(cache, vectors)
        open(key_path, "w", encoding="utf-8").write(digest)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def rerank_indexes(query: str, passages: list[str]) -> list[int]:
    response = TextReRank.call(
        model=RERANK_MODEL,
        query=query,
        documents=passages,
        top_n=len(passages),
        return_documents=False,
    )
    if response.status_code != 200:
        raise RuntimeError(f"重排失败: {response.code} {response.message}")
    return [item.index for item in response.output.results]


def main():
    if not settings.DASHSCOPE_API_KEY:
        raise SystemExit("缺少 DASHSCOPE_API_KEY，无法调用重排模型")

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    docs = json.load(open(os.path.join(root, "data/parsed_manual.json"), encoding="utf-8"))
    items = [
        item for item in json.load(open(os.path.join(root, "eval/golden_set.json"), encoding="utf-8"))["items"]
        if item["must_hit"]
    ]
    chunks = [chunk for doc in docs for chunk in chunk_page(doc["content"], doc["metadata"])]
    contents = [chunk["content"] for chunk in chunks]
    print(f"块数 {len(chunks)}，计分题 {len(items)}，每题重排前 {CANDIDATES} 块", flush=True)

    vectors = load_chunk_vectors(contents)
    print("正在编码问题...", flush=True)
    queries = np.asarray(model.encode([item["question"] for item in items], return_dense=True)["dense_vecs"])
    queries = queries / np.linalg.norm(queries, axis=1, keepdims=True)

    vector_ranks = []
    rerank_ranks = []
    rerank_seconds = 0.0

    for item, query in zip(items, queries):
        dense_order = np.argsort(-(vectors @ query)).tolist()
        vector_ranks.append(first_rank(contents, dense_order, item["must_hit"]))
        picked = dense_order[:CANDIDATES]
        started = time.perf_counter()
        local_order = rerank_indexes(item["question"], [contents[index] for index in picked])
        rerank_seconds += time.perf_counter() - started
        reranked = [picked[index] for index in local_order]
        fused = reranked + [index for index in dense_order if index not in set(reranked)]
        rerank_ranks.append(first_rank(contents, fused, item["must_hit"]))
        print(f"  {item['id']} 完成", flush=True)

    print(f"向量  Recall@5 {recall_at_k(vector_ranks, 5):.3f}  MRR {mrr(vector_ranks):.3f}")
    print(f"重排  Recall@5 {recall_at_k(rerank_ranks, 5):.3f}  MRR {mrr(rerank_ranks):.3f}")
    print(f"重排总耗时 {rerank_seconds:.1f} 秒，平均每题 {rerank_seconds / len(items) * 1000:.0f} 毫秒")
    print("名次有变化的题：")
    for item, before, after in zip(items, vector_ranks, rerank_ranks):
        if before != after:
            print(f"  {item['id']} 向量第{before}名 -> 重排第{after}名  {item['type']}")


if __name__ == "__main__":
    main()
