"""第 4 步：同一套切块上，分别量向量和 BM25 的 Recall@5、MRR。"""
import hashlib
import json
import math
import os
import sys
from collections import Counter

import jieba
import numpy as np

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pipelines.chunker import chunk_page
from services.rag import model


def tokenize(text: str) -> list[str]:
    return [tok for tok in jieba.lcut(text) if tok.strip()]


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.docs = docs
        self.n = len(docs)
        self.avgdl = sum(len(doc) for doc in docs) / self.n
        df = Counter()
        for doc in docs:
            df.update(set(doc))
        self.idf = {
            term: math.log(1 + (self.n - freq + 0.5) / (freq + 0.5))
            for term, freq in df.items()
        }

    def scores(self, query: str) -> np.ndarray:
        terms = tokenize(query)
        out = np.zeros(self.n)
        for index, doc in enumerate(self.docs):
            if not doc:
                continue
            freq = Counter(doc)
            score = 0.0
            for term in terms:
                if term not in freq:
                    continue
                f = freq[term]
                denom = f + self.k1 * (1 - self.b + self.b * len(doc) / self.avgdl)
                score += self.idf.get(term, 0.0) * f * (self.k1 + 1) / denom
            out[index] = score
        return out


def recall_at_k(ranks: list[int], k: int) -> float:
    hits = sum(1 for rank in ranks if 0 < rank <= k)
    return hits / len(ranks)


def mrr(ranks: list[int]) -> float:
    return sum((1 / rank) if rank else 0 for rank in ranks) / len(ranks)


def rrf_order(dense_order: list[int], sparse_order: list[int], k: int = 60) -> list[int]:
    """两路只使用名次。一块在某路排第 r 名，就加上 1 / (k + r)。"""
    scores = {}
    for rank, index in enumerate(dense_order, start=1):
        scores[index] = scores.get(index, 0.0) + 1 / (k + rank)
    for rank, index in enumerate(sparse_order, start=1):
        scores[index] = scores.get(index, 0.0) + 1 / (k + rank)
    return sorted(scores, key=scores.get, reverse=True)


def first_rank(contents: list[str], order: list[int], must_hit: str) -> int:
    for rank, index in enumerate(order, start=1):
        if must_hit in contents[index]:
            return rank
    return 0


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    docs = json.load(open(os.path.join(root, "data/parsed_manual.json"), encoding="utf-8"))
    items = [
        item for item in json.load(open(os.path.join(root, "eval/golden_set.json"), encoding="utf-8"))["items"]
        if item["must_hit"]
    ]
    chunks = [chunk for doc in docs for chunk in chunk_page(doc["content"], doc["metadata"])]
    contents = [chunk["content"] for chunk in chunks]

    print(f"块数 {len(chunks)}，计分题 {len(items)}", flush=True)
    digest = hashlib.sha256("\n".join(contents).encode()).hexdigest()
    cache = os.path.join("/tmp", "agent_server_chunk_vectors.npy")
    key_path = cache + ".key"
    if os.path.exists(cache) and os.path.exists(key_path) and open(key_path, encoding="utf-8").read() == digest:
        print("使用已缓存的切块向量", flush=True)
        vectors = np.load(cache)
    else:
        print("正在编码全部切块...", flush=True)
        vectors = np.asarray(model.encode(contents, return_dense=True)["dense_vecs"])
        np.save(cache, vectors)
        open(key_path, "w", encoding="utf-8").write(digest)
    vectors = vectors / np.linalg.norm(vectors, axis=1, keepdims=True)

    bm25 = BM25([tokenize(text) for text in contents])
    vector_ranks = []
    bm25_ranks = []
    rrf_ranks = []
    vector_miss = []
    bm25_miss = []
    rrf_miss = []
    print("正在编码问题...", flush=True)
    queries = np.asarray(model.encode([item["question"] for item in items], return_dense=True)["dense_vecs"])
    queries = queries / np.linalg.norm(queries, axis=1, keepdims=True)

    for item, query in zip(items, queries):
        dense_order = np.argsort(-(vectors @ query)).tolist()
        sparse_order = np.argsort(-bm25.scores(item["question"])).tolist()
        fused_order = rrf_order(dense_order, sparse_order)
        dense_rank = first_rank(contents, dense_order, item["must_hit"])
        sparse_rank = first_rank(contents, sparse_order, item["must_hit"])
        fused_rank = first_rank(contents, fused_order, item["must_hit"])
        vector_ranks.append(dense_rank)
        bm25_ranks.append(sparse_rank)
        rrf_ranks.append(fused_rank)
        if dense_rank == 0 or dense_rank > 5:
            vector_miss.append(f"{item['id']}(第{dense_rank or '无'}名)")
        if sparse_rank == 0 or sparse_rank > 5:
            bm25_miss.append(f"{item['id']}(第{sparse_rank or '无'}名)")
        if fused_rank == 0 or fused_rank > 5:
            rrf_miss.append(f"{item['id']}(第{fused_rank or '无'}名)")

    print(f"向量  Recall@5 {recall_at_k(vector_ranks, 5):.3f}  MRR {mrr(vector_ranks):.3f}")
    print(f"BM25  Recall@5 {recall_at_k(bm25_ranks, 5):.3f}  MRR {mrr(bm25_ranks):.3f}")
    print(f"RRF   Recall@5 {recall_at_k(rrf_ranks, 5):.3f}  MRR {mrr(rrf_ranks):.3f}")
    print("向量前 5 没有命中：", "、".join(vector_miss) if vector_miss else "无")
    print("BM25 前 5 没有命中：", "、".join(bm25_miss) if bm25_miss else "无")
    print("RRF 前 5 没有命中：", "、".join(rrf_miss) if rrf_miss else "无")
    print("名次不是第一，或两路名次不同的题：")
    for item, dense_rank, sparse_rank, fused_rank in zip(items, vector_ranks, bm25_ranks, rrf_ranks):
        if dense_rank != 1 or sparse_rank != 1 or fused_rank != 1:
            print(
                f"  {item['id']} 向量第{dense_rank or '无'}名"
                f"  BM25第{sparse_rank or '无'}名"
                f"  RRF第{fused_rank or '无'}名  {item['type']}"
            )


if __name__ == "__main__":
    main()
