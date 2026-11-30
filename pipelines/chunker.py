import re

# 目录行用一长串点把标题和页码连起来，那不是正文里的章节。
_TOC = re.compile(r"(?:\.\s*){4,}")

"""去首尾空白 + 去 Markdown 标题前缀 #"""
def _clean(line: str) -> str:
    return re.sub(r"^#{1,4}\s+", "", line.strip())

"""判断一行是否为页眉/页脚/空行等非正文装饰行。"""
def _is_banner(line: str) -> bool:
    text = line.strip()
    if not text:
        return True
    if text.startswith("内部资料") or text.startswith("临川智联科技有限公司"):
        return True
    return bool(re.match(r"^第\s*\d+\s*页$", text))


def _kind(line: str):
    text = _clean(line)
    if _TOC.search(text):
        return None
    if re.match(r"^第[一二三四五六七八九十]+章", text):
        return "chapter"
    if re.match(r"^表\d+-\d+", text):
        return "table"
    if re.match(r"^\d+\.\d+(\s|$)", text):
        return "section"
    return None


def chunk_page(text: str, metadata: dict) -> list:
    """按章节和表格切。表格整张保留，标题和它下面的正文留在同一块。"""
    chapter = ""
    section = ""
    chunks = []
    buf = []
    buf_label = ""

    def flush():
        nonlocal buf
        body = "\n".join(buf).strip()
        buf = []
        if not body:
            return
        label = buf_label or chapter or "封面"
        prefix = []
        if chapter and chapter not in body:
            prefix.append(chapter)
        if label and label != chapter and label not in body:
            prefix.append(label)
        content = "\n".join(prefix + [body]) if prefix else body
        chunks.append({
            "content": content,
            "metadata": {
                "source": metadata.get("source"),
                "page": metadata.get("page"),
                "chapter": chapter,
                "section": label,
            },
        })

    lines = text.splitlines()
    index = 0
    while index < len(lines):
        raw = lines[index]
        if _is_banner(raw):
            index += 1
            continue
        kind = _kind(raw)
        if kind == "chapter":
            flush()
            chapter = _clean(raw)
            section = ""
            buf_label = chapter
            index += 1
            continue
        if kind == "section":
            flush()
            section = _clean(raw)
            buf_label = section
            buf = [section]
            index += 1
            continue
        if kind == "table" or raw.strip().startswith("|"):
            flush()
            caption = ""
            if kind == "table":
                caption = _clean(raw)
                index += 1
            rows = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                rows.append(lines[index].strip())
                index += 1
            label = caption or section or chapter or "表格"
            buf = ([caption] if caption else []) + rows
            buf_label = label
            flush()
            buf_label = section or chapter
            continue
        buf.append(raw.strip())
        index += 1
    flush()
    return chunks


def upsert_page_chunks(existing: list, new_chunks: list) -> list:
    """同一页再入库时替换旧块，不把块数翻倍。"""
    if not new_chunks:
        return existing
    source = new_chunks[0]["metadata"]["source"]
    page = new_chunks[0]["metadata"]["page"]
    kept = [
        chunk for chunk in existing
        if not (chunk["metadata"]["source"] == source and chunk["metadata"]["page"] == page)
    ]
    return kept + new_chunks
