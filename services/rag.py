# services/rag.py
import hashlib
import os

import numpy as np
from dotenv import load_dotenv

# huggingface_hub 在导入时读取 HF_ENDPOINT，必须先于 FlagEmbedding 设置。
load_dotenv()
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")

from huggingface_hub import snapshot_download
from FlagEmbedding import BGEM3FlagModel
from dashscope import TextReRank

from core.config import settings
from pipelines.chunker import chunk_page
from services.vector_store import VECTOR_SIZE, VectorStore

# 向量先取出这么多块，再交给交叉编码器重排。考卷上这个宽度能把正确块都捞进来。
RERANK_CANDIDATES = 30
RERANK_MODEL = TextReRank.Models.gte_rerank_v2

# 未知角色不在这张表里，按无权处理，不能默认看成员工。
ROLE_ACL = {
    "employee": ["employee"],
    "hr": ["employee", "hr"],
    "guest": [],
}
HR_FIXTURE = (
    "权限测试文档，不属于员工手册。"
    "薪酬带宽明细只允许人力资源部检索，普通员工的任何检索结果都不得出现本段。"
)


def ensure_safetensors(model_dir: str) -> None:
    """这台机器的 PyTorch 停在 2.2.2，Transformers 拒绝用 torch.load 读 .bin。"""
    st_path = os.path.join(model_dir, "model.safetensors")
    bin_path = os.path.join(model_dir, "pytorch_model.bin")
    if os.path.exists(st_path) or not os.path.exists(bin_path):
        return

    import torch
    from safetensors.torch import save_file

    print("正在把 pytorch_model.bin 转成 safetensors，只需这一次...")
    state = torch.load(bin_path, map_location="cpu", weights_only=True)
    seen = set()
    clean = {}
    for key, tensor in state.items():
        ptr = tensor.untyped_storage().data_ptr()
        if ptr in seen:
            tensor = tensor.detach().clone()
        else:
            seen.add(ptr)
        clean[key] = tensor
    save_file(clean, st_path)


print("正在加载 BGE-M3 中文向量模型 (首次加载需下载，请稍候)...")
# 镜像对仓库里的 imgs/.DS_Store 返回 403，跳过它。其余权重已在本地缓存。
model_dir = snapshot_download(
    repo_id="BAAI/bge-m3",
    ignore_patterns=["**/.DS_Store", "imgs/.DS_Store"],
)
ensure_safetensors(model_dir)
# 传入本地目录后，FlagEmbedding 不会再整仓重下。
model = BGEM3FlagModel(model_dir, use_fp16=True)

class LocalRAG:
    def __init__(self):
        self.store = VectorStore()

    def embed_texts(self, contents: list[str]):
        """同一批正文的向量可以先落在临时文件里。检索读的是向量库，不是这个文件。"""
        digest = hashlib.sha256("\n".join(contents).encode()).hexdigest()
        cache = "/tmp/agent_server_chunk_vectors.npy"
        key_path = cache + ".key"
        if os.path.exists(cache) and os.path.exists(key_path) and open(key_path, encoding="utf-8").read() == digest:
            print("使用已缓存的切块向量写入向量库")
            vectors = np.load(cache)
        else:
            print("正在把切块编码成向量，这一次会比较慢...")
            vectors = np.asarray(model.encode(contents, return_dense=True)["dense_vecs"])
            np.save(cache, vectors)
            open(key_path, "w", encoding="utf-8").write(digest)
        if vectors.ndim != 2 or vectors.shape[1] != VECTOR_SIZE:
            raise RuntimeError(f"向量维度是 {getattr(vectors, 'shape', None)}，向量库按 {VECTOR_SIZE} 建的")
        return vectors

    def add_page(self, text: str, metadata: dict):
        """按章节切块。同一页再入库会替换这一页的旧块。"""
        fresh = chunk_page(text, metadata)
        if not fresh:
            return
        self.store.ensure()
        source = fresh[0]["metadata"]["source"]
        page = fresh[0]["metadata"]["page"]
        if self.store.is_tombstoned(source, page):
            print(f"第 {page} 页已删除，跳过写入")
            return
        self.store.delete_page(source, page)
        vectors = model.encode([chunk["content"] for chunk in fresh], return_dense=True)["dense_vecs"]
        self.store.upsert_chunks(fresh, vectors)
        self.store.clear_digest()

    def retire_page(self, source, page) -> None:
        """从库里去掉这一页，并记下删除。重新灌入手册时不会把它写回来。"""
        self.store.ensure()
        self.store.tombstone_page(source, page)
        self.store.clear_digest()

    def add_document(self, text: str, chunk_size: int = 250):
        """旧的按字数切块，只留给还在用示例文本的脚本。"""
        paragraphs = [p.strip() for p in text.split("\n") if p.strip()]
        chunks = []
        current_chunk = ""
        for para in paragraphs:
            if len(current_chunk) + len(para) <= chunk_size:
                current_chunk += para + "\n"
            else:
                if current_chunk:
                    chunks.append(self._plain_chunk(current_chunk.strip(), len(chunks)))
                current_chunk = para + "\n"
        if current_chunk:
            chunks.append(self._plain_chunk(current_chunk.strip(), len(chunks)))
        if not chunks:
            return
        self.store.ensure()
        vectors = model.encode([chunk["content"] for chunk in chunks], return_dense=True)["dense_vecs"]
        self.store.upsert_chunks(chunks, vectors)
        self.store.clear_digest()

    @staticmethod
    def _plain_chunk(chunk_text: str, ordinal: int) -> dict:
        return {
            "content": chunk_text,
            "metadata": {"source": "plain-script", "page": ordinal, "chapter": "", "section": ""},
        }

    def ensure_access_rules(self) -> None:
        """手册块默认员工可见，并保证有一块只有人力资源部能检索到的测试文档。"""
        filled = self.store.backfill_acl("employee")
        if filled:
            print(f"已给 {filled} 块补上权限 employee")
        if self.store.has_source("acl-fixture"):
            print("仅人力资源部可见的测试块已在库中")
            return
        vector = model.encode([HR_FIXTURE], return_dense=True)["dense_vecs"][0]
        self.store.upsert_chunks(
            [{
                "content": HR_FIXTURE,
                "metadata": {
                    "source": "acl-fixture",
                    "page": 0,
                    "chapter": "",
                    "section": "",
                    "acl": "hr",
                },
            }],
            [vector],
        )
        print("已写入仅人力资源部可见的测试块")

    def _vector_hits(self, query: str, limit: int, role: str = "employee") -> list[tuple[float, dict]]:
        allowed = ROLE_ACL.get(role, [])
        if not allowed:
            return []
        query_vector = model.encode([query], return_dense=True)["dense_vecs"][0]
        return self.store.search(query_vector, limit, allowed)

    @staticmethod
    def _pack(hits: list[tuple[float, dict]]) -> list[dict]:
        return [
            {"content": doc["content"], "score": float(score), "metadata": doc["metadata"]}
            for score, doc in hits
        ]

    def search(self, query: str, top_k: int = 3, role: str = "employee"):
        """只按向量排序。评测和旧脚本继续用这条。"""
        return self._pack(self._vector_hits(query, top_k, role))

    def search_reranked(self, query: str, top_k: int = 3, candidates: int = RERANK_CANDIDATES, role: str = "employee"):
        """向量先取一批，交叉编码器再把最相关的几块排到前面。无权块不会进入这批候选。

        同时返回这一段的记录：允许的权限、向量候选数、重排有没有做成。
        """
        allowed = ROLE_ACL.get(role, [])
        info = {"allowed": allowed, "vector_count": 0, "rerank": "未调用"}
        if not allowed:
            return [], info
        hits = self._vector_hits(query, candidates, role)
        info["vector_count"] = len(hits)
        if not hits:
            return [], info
        if not settings.DASHSCOPE_API_KEY:
            info["rerank"] = f"没有密钥，退回向量前 {top_k} 块"
            return self._pack(hits[:top_k]), info
        try:
            response = TextReRank.call(
                model=RERANK_MODEL,
                query=query,
                documents=[doc["content"] for _, doc in hits],
                top_n=top_k,
                return_documents=False,
                api_key=settings.DASHSCOPE_API_KEY,
            )
            if response.status_code != 200:
                raise RuntimeError(f"{response.code} {response.message}")
            ordered = []
            for item in response.output.results:
                _, doc = hits[item.index]
                ordered.append((float(item.relevance_score), doc))
            info["rerank"] = f"完成，留下 {len(ordered)} 块"
            return self._pack(ordered), info
        except Exception as exc:
            info["rerank"] = f"失败，退回向量前 {top_k} 块（{exc}）"
            return self._pack(hits[:top_k]), info

rag_engine = LocalRAG()