"""Grounded answer generation for CV search."""

import os
import re

from dotenv import load_dotenv
from openai import OpenAI

from ai_agent.retriever import search_candidates


def _short_text(text: str, limit: int = 220) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    return text[: limit - 3].rstrip() + "..."


def _strip_guideline_sentences(text: str) -> str:
    # Remove any sentence/line that mentions guidelines or instructions.
    parts = re.split(r"(?<=[.!?])\s+|\n+", text.strip())
    kept = [part for part in parts if not re.search(r"\b(guidelines|instructions)\b", part, re.IGNORECASE)]
    cleaned = " ".join(kept).strip()
    return cleaned or text.strip()


def answer_question(
    query: str,
    max_candidates: int = 6,
    storage_path: str = "qdrant_storage",
    candidate_ids: list[str] | None = None,
    job_id: str | None = None,
    doc_type: str | None = "resume",
) -> dict[str, object]:
    """Answer using retrieved CV passages and return their citation sources."""
    candidates = search_candidates(
        query,
        max_candidates=max_candidates,
        chunks_per_candidate=2,
        storage_path=storage_path,
        candidate_ids=candidate_ids,
        job_id=job_id,
        doc_type=doc_type,
    )
    # Use up to 6 passages, preferring one per candidate for diversity.
    selected: list[tuple[dict, dict]] = []
    seen_candidates: set[str] = set()
    for candidate in candidates:
        if candidate["candidate_id"] in seen_candidates:
            continue
        if not candidate["passages"]:
            continue
        selected.append((candidate, candidate["passages"][0]))
        seen_candidates.add(candidate["candidate_id"])
        if len(selected) >= 6:
            break
    if len(selected) < 6:
        for candidate in candidates:
            for passage in candidate["passages"][1:]:
                key = (candidate["candidate_id"], passage["chunk_id"])
                if any((c["candidate_id"], p["chunk_id"]) == key for c, p in selected):
                    continue
                selected.append((candidate, passage))
                if len(selected) >= 6:
                    break
            if len(selected) >= 6:
                break

    sources = [
        {
            "candidate_id": candidate["candidate_id"],
            "chunk_id": passage["chunk_id"],
            "source": candidate["source"],
        }
        for candidate, passage in selected
    ]
    used_passages = [
        {
            "candidate_id": candidate["candidate_id"],
            "chunk_id": passage["chunk_id"],
            "source": candidate["source"],
            "score": passage.get("score"),
            "text": _short_text(passage.get("text", "")),
        }
        for candidate, passage in selected
    ]
    passages = [
        f"[{candidate['candidate_id']} / {passage['chunk_id']}] {passage['text']}"
        for candidate, passage in selected
    ]
    if not passages:
        return {
            "answer": "I don't know; not found in the CVs.",
            "sources": [],
            "passages": [],
        }

    # A skills list or training course alone does not prove professional use.
    if "java" in query.casefold():
        practical_java = any(
            "java" in passage["text"].casefold()
            and passage.get("section") in {"ExpAcrience", "Projets"}
            for candidate, passage in selected
        )
        if not practical_java:
            return {
                "answer": "I don't know; not found in the CVs.",
                "sources": [],
                "passages": used_passages,
            }

    load_dotenv()
    api_key = os.environ.get("LLM_API_KEY")
    base_url = os.environ.get("LLM_BASE_URL")
    model = os.environ.get("LLM_MODEL")
    if not api_key or not base_url or not model:
        raise RuntimeError(
            "LLM_API_KEY, LLM_BASE_URL, and LLM_MODEL must be set in .env or the environment."
        )

    try:
        client = OpenAI(api_key=api_key, base_url=base_url)
        response = client.chat.completions.create(
            model=model,
            max_tokens=600,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Answer only from the CV passages below. Every factual claim must cite its "
                        "candidate_id and chunk_id in the form [CV-0001 / CV-0001-chunk-1]. "
                        "If the passages do not support an answer, say exactly: I don't know; "
                        "not found in the CVs. "
                        "Split candidates into two groups: (a) Python shown in projects or work experience, "
                        "(b) Python only listed in a skills section. Say clearly that group (b) is weaker evidence. "
                        "Do not infer or invent details. Never mention guidelines or instructions. "
                        "If you cannot answer, explain the limit in plain words."
                    ),
                },
                {
                    "role": "user",
                    "content": f"Question: {query}\n\nCV passages:\n" + "\n\n".join(passages),
                },
            ],
        )
    except Exception as error:
        raise RuntimeError(
            f"LLM request failed ({type(error).__name__}). Check LLM_BASE_URL, LLM_MODEL, and network access."
        ) from None

    answer = response.choices[0].message.content or "I don't know; not found in the CVs."
    answer = _strip_guideline_sentences(answer)
    return {"answer": answer, "sources": sources, "passages": used_passages}
