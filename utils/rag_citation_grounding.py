"""RAG knowledge-base retrieval and citation-grounding helpers for prep content."""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Dict, Iterable, List


@dataclass(frozen=True)
class PrepChunk:
    chunk_id: str
    source: str
    text: str


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) > 2}


def retrieve_top_chunks(
    query: str,
    chunks: Iterable[PrepChunk],
    top_k: int = 3,
) -> List[Dict[str, object]]:
    q_tokens = _tokens(query)
    if not q_tokens:
        return []
    scored: List[tuple[float, PrepChunk]] = []
    for chunk in chunks:
        c_tokens = _tokens(chunk.text)
        if not c_tokens:
            continue
        overlap = len(q_tokens & c_tokens) / len(q_tokens)
        if overlap > 0:
            scored.append((overlap, chunk))
    scored.sort(key=lambda item: (-item[0], item[1].chunk_id))
    return [
        {
            "chunk_id": chunk.chunk_id,
            "source": chunk.source,
            "score": round(score, 4),
            "snippet": chunk.text[:240],
        }
        for score, chunk in scored[: max(0, top_k)]
    ]


def build_grounded_answer(query: str, chunks: Iterable[PrepChunk], top_k: int = 3) -> Dict[str, object]:
    hits = retrieve_top_chunks(query, chunks, top_k=top_k)
    citations = [{"index": i + 1, "chunk_id": h["chunk_id"], "source": h["source"]} for i, h in enumerate(hits)]
    grounded = bool(hits)
    summary = (
        " ".join(f"[{i + 1}] {h['snippet']}" for i, h in enumerate(hits))
        if grounded
        else "No supporting prep content found for this query."
    )
    return {"query": query, "grounded": grounded, "answer": summary, "citations": citations}
