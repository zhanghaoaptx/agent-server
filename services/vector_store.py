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
    MatchAny,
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


def _tombstone_id(source, page) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"tombstone|{source}|{page}"))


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
        """换页内容时清掉旧块。这不是删除文档，重建索引时仍会写回来。"""
        with self._lock:
            self._delete_page(source, page)

    def _delete_page(self, source, page) -> None:
        self.client.delete(
            collection_name=CHUNKS,
            points_selector=Filter(
                must=[
                    FieldCondition(key="source", match=MatchValue(value=source)),
                    FieldCondition(key="page", match=MatchValue(value=page)),
                ]
            ),
        )

    def is_tombstoned(self, source, page) -> bool:
        with self._lock:
            return self._is_tombstoned(source, page)

    def _is_tombstoned(self, source, page) -> bool:
        found = self.client.retrieve(
            collection_name=META,
            ids=[_tombstone_id(source, page)],
            with_payload=True,
        )
        return bool(found) and (found[0].payload or {}).get("kind") == "tombstone"

    def tombstone_page(self, source, page) -> None:
        """删除会留下记录。之后整库重灌也不会把这一页写回来。"""
        with self._lock:
            self._delete_page(source, page)
            self.client.upsert(
                collection_name=META,
                points=[
                    PointStruct(
                        id=_tombstone_id(source, page),
                        vector=[0.0],
                        payload={"kind": "tombstone", "source": source, "page": page},
                    )
                ],
            )

    def page_contents(self, source, page) -> list[str]:
        with self._lock:
            points, _ = self.client.scroll(
                collection_name=CHUNKS,
                scroll_filter=Filter(
                    must=[
                        FieldCondition(key="source", match=MatchValue(value=source)),
                        FieldCondition(key="page", match=MatchValue(value=page)),
                    ]
                ),
                limit=50,
                with_payload=True,
                with_vectors=False,
            )
            return [point.payload.get("content") or "" for point in points]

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
            if self._is_tombstoned(source, page):
                continue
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
                        "acl": meta.get("acl") or "employee",
                    },
                )
            )
        if points:
            self.client.upsert(collection_name=CHUNKS, points=points)

    def backfill_acl(self, default: str = "employee") -> int:
        """老数据没有权限字段时补上。已有权限的块不动。"""
        with self._lock:
            updated = 0
            offset = None
            while True:
                points, offset = self.client.scroll(
                    collection_name=CHUNKS,
                    limit=64,
                    offset=offset,
                    with_payload=True,
                    with_vectors=False,
                )
                missing = [point.id for point in points if not (point.payload or {}).get("acl")]
                if missing:
                    self.client.set_payload(
                        collection_name=CHUNKS,
                        payload={"acl": default},
                        points=missing,
                    )
                    updated += len(missing)
                if offset is None:
                    break
            return updated

    def has_source(self, source: str) -> bool:
        with self._lock:
            points, _ = self.client.scroll(
                collection_name=CHUNKS,
                scroll_filter=Filter(
                    must=[FieldCondition(key="source", match=MatchValue(value=source))]
                ),
                limit=1,
                with_payload=False,
                with_vectors=False,
            )
            return bool(points)

    def search(self, vector, limit: int, acl_values: list[str] | None = None) -> list[tuple[float, dict]]:
        """acl_values 在库内过滤。不先取出再丢掉，否则前几名会被无权块占满。"""
        allowed = ["employee"] if acl_values is None else acl_values
        if not allowed:
            return []
        with self._lock:
            if self.client.count(collection_name=CHUNKS, exact=True).count == 0:
                return []
            values = vector.tolist() if hasattr(vector, "tolist") else list(vector)
            found = self.client.query_points(
                collection_name=CHUNKS,
                query=values,
                query_filter=Filter(
                    must=[FieldCondition(key="acl", match=MatchAny(any=allowed))]
                ),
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
                                "acl": payload.get("acl") or "",
                            },
                        },
                    )
                )
            return hits
