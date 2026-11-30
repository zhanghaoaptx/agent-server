"""正文和向量放在本机 Qdrant 里。问答进程重启后直接查库，不再把整本手册重算一遍。

这里用的是随 Python 客户端一起的本地库，数据在 data/qdrant_storage。
企业里通常再把 Qdrant 单独跑成一个服务，多台机器连同一份库。读写方式相同。
"""
import os
import threading
import uuid

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchValue,
    PointIdsList,
    PointStruct,
    VectorParams,
)

CHUNKS = "handbook_chunks"
META = "handbook_meta"
VECTOR_SIZE = 1024
META_ID = 1


def _point_id(source, page, ordinal: int) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{source}|{page}|{ordinal}"))


def _storage_path() -> str:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(root, "data", "qdrant_storage")


class VectorStore:
    def __init__(self, path: str | None = None):
        # 检索在工作线程里执行，写入在启动时。锁保证不会两头同时改这一份库。
        self._lock = threading.Lock()
        self.client = QdrantClient(path=path or _storage_path(), force_disable_check_same_thread=True)

    def ensure(self) -> None:
        with self._lock:
            self._ensure()

    def _ensure(self) -> None:
        if not self.client.collection_exists(CHUNKS):
            self.client.create_collection(
                collection_name=CHUNKS,
                vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE),
            )
        if not self.client.collection_exists(META):
            self.client.create_collection(
                collection_name=META,
                vectors_config=VectorParams(size=1, distance=Distance.COSINE),
            )

    def count(self) -> int:
        with self._lock:
            return self.client.count(collection_name=CHUNKS, exact=True).count

    def current_digest(self) -> str:
        with self._lock:
            return self._current_digest()

    def _current_digest(self) -> str:
        found = self.client.retrieve(collection_name=META, ids=[META_ID], with_payload=True)
        if not found or not found[0].payload:
            return ""
        return found[0].payload.get("digest") or ""

    def clear_digest(self) -> None:
        with self._lock:
            self.client.delete(
                collection_name=META,
                points_selector=PointIdsList(points=[META_ID]),
            )

    def replace_all(self, chunks: list, vectors, digest: str) -> None:
        """整库换成本次切块。摘要最后才写入，中途失败时下次启动会重做。"""
        with self._lock:
            self._replace_all(chunks, vectors, digest)

    def _replace_all(self, chunks: list, vectors, digest: str) -> None:
        if self.client.collection_exists(CHUNKS):
            self.client.delete_collection(collection_name=CHUNKS)
        self.client.create_collection(
            collection_name=CHUNKS,
            vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE),
        )
        self._upsert_chunks(chunks, vectors)
        self.client.upsert(
            collection_name=META,
            points=[
                PointStruct(
                    id=META_ID,
                    vector=[0.0],
                    payload={"digest": digest, "chunks": len(chunks)},
                )
            ],
        )

    def delete_page(self, source, page) -> None:
        with self._lock:
            self.client.delete(
                collection_name=CHUNKS,
                points_selector=Filter(
                    must=[
                        FieldCondition(key="source", match=MatchValue(value=source)),
                        FieldCondition(key="page", match=MatchValue(value=page)),
                    ]
                ),
            )

    def upsert_chunks(self, chunks: list, vectors) -> None:
        with self._lock:
            self._upsert_chunks(chunks, vectors)

    def _upsert_chunks(self, chunks: list, vectors) -> None:
        points = []
        page_ordinal = {}
        for chunk, vector in zip(chunks, vectors):
            meta = chunk["metadata"]
            source = meta.get("source")
            page = meta.get("page")
            key = (source, page)
            ordinal = page_ordinal.get(key, 0)
            page_ordinal[key] = ordinal + 1
            values = vector.tolist() if hasattr(vector, "tolist") else list(vector)
            points.append(
                PointStruct(
                    id=_point_id(source, page, ordinal),
                    vector=values,
                    payload={
                        "content": chunk["content"],
                        "source": source,
                        "page": page,
                        "chapter": meta.get("chapter") or "",
                        "section": meta.get("section") or "",
                    },
                )
            )
        if points:
            self.client.upsert(collection_name=CHUNKS, points=points)

    def search(self, vector, limit: int) -> list[tuple[float, dict]]:
        with self._lock:
            if self.client.count(collection_name=CHUNKS, exact=True).count == 0:
                return []
            values = vector.tolist() if hasattr(vector, "tolist") else list(vector)
            found = self.client.query_points(
                collection_name=CHUNKS,
                query=values,
                limit=limit,
                with_payload=True,
            )
            hits = []
            for point in found.points:
                payload = point.payload or {}
                hits.append(
                    (
                        float(point.score),
                        {
                            "content": payload.get("content") or "",
                            "metadata": {
                                "source": payload.get("source"),
                                "page": payload.get("page"),
                                "chapter": payload.get("chapter") or "",
                                "section": payload.get("section") or "",
                            },
                        },
                    )
                )
            return hits
