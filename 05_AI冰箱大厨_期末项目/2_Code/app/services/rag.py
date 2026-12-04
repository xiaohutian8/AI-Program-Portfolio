"""C3 有出处的保存问答（RAG）。

检索：TF-IDF（字符 2–3 gram，中文也能用），不需要 API Key；以后可以换成课程 ai-rag 的 FAISS + OpenAI Embeddings。
拒答规则（两道，都由代码判断）：
  1. 问题里没有出现资料库认识的食材 / 过敏原词 → 超出范围，直接“不确定”
     （实测：字符匹配会给“首尔天气”“比特币”这类无关问题 0.35 的高分，光靠阈值挡不住）
  2. 最高相似度低于 REFUSE_THRESHOLD → “不确定”
生成：有 Key 时让 LLM 只根据检索片段组织答案；没 Key 时直接返回最相关的片段原文。
"""
import os
import re
from functools import lru_cache
from pathlib import Path

from app.services import catalog, llm

DOCS = Path(__file__).resolve().parents[2] / "docs"
REFUSE_THRESHOLD = float(os.getenv("RAG_REFUSE_THRESHOLD", "0.08"))
# 资料库覆盖的话题词：食材名 + 过敏原 + 各节标题里的词
TOPIC_EXTRA = {"肉", "鸡", "鱼", "蛋", "奶", "菜", "剩饭", "剩菜", "过敏", "冷藏", "冷冻", "解冻", "保存"}


@lru_cache
def topic_words() -> set[str]:
    words = set(catalog.ingredients()) | TOPIC_EXTRA
    words |= {a for info in catalog.ingredients().values() for a in info["allergens"]}
    for md in DOCS.glob("*.md"):
        words |= {line.lstrip("# ").strip() for line in md.read_text(encoding="utf-8").splitlines()
                  if line.startswith("## ")}
    return words


def in_scope(question: str) -> bool:
    return any(w in question for w in topic_words())


@lru_cache
def _index():
    from sklearn.feature_extraction.text import TfidfVectorizer

    chunks = []  # (source, text)
    for md in sorted(DOCS.glob("*.md")):
        section = md.stem
        for block in re.split(r"\n\s*\n", md.read_text(encoding="utf-8")):
            block = block.strip()
            if not block:
                continue
            if block.startswith("#"):
                section = f"{md.stem} · {block.lstrip('# ').splitlines()[0]}"
                continue
            chunks.append((section, block))
    vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 3))
    # 把小节标题也拼进去一起索引，“豆腐开封后怎么保存”才能命中“豆腐”这一节
    matrix = vec.fit_transform([f"{s.split('·')[-1]} {t}" for s, t in chunks])
    return vec, matrix, chunks


def retrieve(question: str, k: int = 3) -> list[tuple[float, str, str]]:
    vec, matrix, chunks = _index()
    scores = (matrix @ vec.transform([question]).T).toarray().ravel()
    top = scores.argsort()[::-1][:k]
    return [(float(scores[i]), chunks[i][0], chunks[i][1]) for i in top]


def answer(question: str) -> dict:
    hits = retrieve(question)
    top_score = hits[0][0] if hits else 0.0
    if not in_scope(question) or top_score < REFUSE_THRESHOLD:
        return {"answer": "不确定：资料库里没有找到可靠依据，请查阅官方保存指南。",
                "sources": [], "refused": True, "top_score": round(top_score, 3)}
    context = "\n\n".join(f"[{i + 1}] ({s}) {t}" for i, (_, s, t) in enumerate(hits))
    text = llm.chat(
        "你是食材保存助手。只能根据给出的资料回答，用简体中文，2-3 句。"
        "资料里没有的信息不要补充；若资料不足以回答，只回答“不确定”。在句末标注引用编号如 [1]。",
        f"资料：\n{context}\n\n问题：{question}",
        max_tokens=200,
    )
    if text is None:
        text = hits[0][2]
    refused = text.strip().startswith("不确定")
    return {"answer": text, "sources": [s for _, s, _ in hits], "refused": refused,
            "top_score": round(top_score, 3)}
