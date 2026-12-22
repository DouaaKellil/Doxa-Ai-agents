"""Adapter around the existing CV retriever.

This module only maps the assistant's search contract to src.ai_agent.retriever.
It does not change the RAG code or rebuild the index.
"""
from pathlib import Path
import sys


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_STORAGE_PATH = str(REPO_ROOT / "qdrant_storage")


def _ensure_repo_on_path():
    root = str(REPO_ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)


def search_cv_documents(query, candidate_ids, storage_path=None, limit=20):
    """Return flat passages for the allowed candidate ids only."""
    if candidate_ids == []:
        return []

    _ensure_repo_on_path()
    from ai_agent.retriever import search_cv

    chunks = search_cv(
        query,
        limit=limit,
        storage_path=storage_path or DEFAULT_STORAGE_PATH,
        candidate_ids=list(candidate_ids),
        doc_type="resume",
    )
    results = []
    for chunk in chunks:
        results.append({
            "candidate_id": chunk.get("candidate_id"),
            "text": chunk.get("text", ""),
            "page": chunk.get("page"),
            "source": chunk.get("source"),
            "chunk_id": chunk.get("chunk_id"),
            "section": chunk.get("section"),
            "suggestion": chunk.get("source") or chunk.get("section") or "",
        })
    return results
