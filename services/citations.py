"""把这次检索到的块编上号，并检查回答里的引用有没有超出这些块。"""
import re

NO_EVIDENCE = "手册里没有足够依据，无法回答。"
BAD_CITATION = "回答里的引用对不上这次检索到的资料，已拒绝。"

# 这些词如果出现在回答里、却不在检索到的原文里，就当成编出来的结论。
_EXTRA_CLAIMS = ("不结转", "不补偿", "不折现", "过期作废", "自动作废")
_CITE = re.compile(r"\[(\d+)\]|【(\d+)】")
_NAME = re.compile(r"表\d+-\d+|第[一二三四五六七八九十]+章")
# 三块手册表格大约这个量级。再长就丢掉后面的块，避免把无关内容塞进提示词。
CONTEXT_CHAR_BUDGET = 2000


def evidence_blocks(results: list[dict]) -> list[dict]:
    """按正文去重，并在字数预算内保留靠前的块。"""
    kept = []
    seen = set()
    used = 0
    for item in results:
        content = item["content"].strip()
        if not content or content in seen:
            continue
        if kept and used + len(content) > CONTEXT_CHAR_BUDGET:
            break
        seen.add(content)
        kept.append(item)
        used += len(content)
    return kept


def format_context(results: list[dict]) -> str:
    blocks = []
    for index, item in enumerate(evidence_blocks(results), start=1):
        meta = item.get("metadata") or {}
        place = meta.get("section") or meta.get("chapter") or ""
        page = meta.get("page")
        where = f"第{page}页 {place}".strip()
        blocks.append(f"[{index}] {where}\n{item['content']}")
    return "\n\n".join(blocks)


def has_citation(answer: str) -> bool:
    """回答里是否写了 [1] 这种编号。"""
    return _CITE.search(answer) is not None


def citation_problems(answer: str, results: list[dict]) -> list[str]:
    """返回对不上的引用。空列表表示引用都落在这次的块里。"""
    context = "\n".join(item["content"] for item in evidence_blocks(results))
    count = len(evidence_blocks(results))
    problems = []
    for left, right in _CITE.findall(answer):
        number = int(left or right)
        if number < 1 or number > count:
            label = f"[{number}]"
            if label not in problems:
                problems.append(label)
    for name in _NAME.findall(answer):
        if name not in context and name not in problems:
            problems.append(name)
    for phrase in _EXTRA_CLAIMS:
        if phrase in answer and phrase not in context and phrase not in problems:
            problems.append(phrase)
    return problems
