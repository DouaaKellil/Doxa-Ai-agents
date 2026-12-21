from functools import lru_cache
import re
import unicodedata

from qdrant_client import QdrantClient
from qdrant_client.models import FieldCondition, Filter, MatchAny, MatchValue
from sentence_transformers import SentenceTransformer

from ai_agent.embedder import MODEL_NAME
from ai_agent.qdrant_store import COLLECTION_NAME


@lru_cache(maxsize=1)
def get_model() -> SentenceTransformer:
    return SentenceTransformer(MODEL_NAME)


@lru_cache(maxsize=1)
def get_client(storage_path: str) -> QdrantClient:
    return QdrantClient(path=storage_path)


def search_cv(
    query: str,
    limit: int = 7,
    storage_path: str = "qdrant_storage",
    candidate_ids: list[str] | None = None,
    job_id: str | None = None,
    doc_type: str | None = None,
) -> list[dict]:
    """Return the best matching chunks (one entry per chunk)."""
    if not query.strip():
        raise ValueError("Search query cannot be empty.")
    if limit <= 0:
        raise ValueError("Limit must be greater than zero.")
    if candidate_ids == []:
        return []

    query_vector = get_model().encode(
        query, convert_to_numpy=True, normalize_embeddings=True
    ).tolist()

    conditions = []
    if candidate_ids is not None:
        conditions.append(FieldCondition(key="candidate_id", match=MatchAny(any=candidate_ids)))
    if job_id is not None:
        conditions.append(FieldCondition(key="job_id", match=MatchValue(value=job_id)))
    if doc_type is not None:
        conditions.append(FieldCondition(key="doc_type", match=MatchValue(value=doc_type)))

    results = get_client(storage_path).query_points(
        collection_name=COLLECTION_NAME,
        query=query_vector,
        limit=limit,
        with_payload=True,
        query_filter=Filter(must=conditions) if conditions else None,
    ).points

    return [
        {
            "candidate_id": r.payload["candidate_id"],
            "chunk_id": r.payload["chunk_id"],
            "source": r.payload["source"],
            "text": r.payload["text"],
            "section": r.payload.get("section"),
            "job_id": r.payload.get("job_id"),
            "doc_type": r.payload.get("doc_type"),
            "score": r.score,
        }
        for r in results
    ]


def search_candidates(
    query: str,
    max_candidates: int = 5,
    chunks_per_candidate: int = 2,
    storage_path: str = "qdrant_storage",
    candidate_ids: list[str] | None = None,
    job_id: str | None = None,
    doc_type: str | None = None,
) -> list[dict]:
    """Return one entry per candidate, with their best matching passages."""
    # Fetch many chunks, then group them by candidate
    if candidate_ids == []:
        return []
    chunks = search_cv(query, limit=1000, storage_path=storage_path,
                       candidate_ids=candidate_ids, job_id=job_id, doc_type=doc_type)

    grouped: dict[str, dict] = {}
    for chunk in chunks:  # chunks are already sorted by score
        cid = chunk["candidate_id"]
        if cid not in grouped:
            grouped[cid] = {
                "candidate_id": cid,
                "source": chunk["source"],
                "best_score": chunk["score"],
                "passages": [],
            }
        if len(grouped[cid]["passages"]) < chunks_per_candidate:
            grouped[cid]["passages"].append(
                {"chunk_id": chunk["chunk_id"], "score": chunk["score"], "text": chunk["text"],
                 "section": chunk.get("section")}
            )

    # Add a small keyword signal so explicit CV terms are not lost among close
    # semantic matches. This also catches skills such as Power BI written in a list.
    terms = _query_terms(query)
    client = get_client(storage_path)
    conditions = []
    if candidate_ids is not None:
        conditions.append(FieldCondition(key="candidate_id", match=MatchAny(any=candidate_ids)))
    if job_id is not None:
        conditions.append(FieldCondition(key="job_id", match=MatchValue(value=job_id)))
    if doc_type is not None:
        conditions.append(FieldCondition(key="doc_type", match=MatchValue(value=doc_type)))
    points, _ = client.scroll(
        collection_name=COLLECTION_NAME,
        scroll_filter=Filter(must=conditions) if conditions else None,
        limit=10000,
        with_payload=True,
        with_vectors=False,
    )
    for point in points:
        payload = point.payload or {}
        candidate_id = payload.get("candidate_id")
        text = payload.get("text", "")
        text_words = set(_normalize_for_search(text).split())
        matched = sum(term in text_words for term in terms)
        if not candidate_id or not terms or not matched:
            continue
        keyword_score = matched / len(terms)
        if candidate_id not in grouped:
            grouped[candidate_id] = {
                "candidate_id": candidate_id,
                "source": payload.get("source", ""),
                "best_score": 0.0,
                "passages": [],
            }
        candidate = grouped[candidate_id]
        candidate["keyword_score"] = max(candidate.get("keyword_score", 0.0), keyword_score)
        if not any(p["chunk_id"] == payload.get("chunk_id") for p in candidate["passages"]):
            candidate["passages"].append({
            "chunk_id": payload.get("chunk_id", ""), "score": keyword_score,
                "text": text, "section": payload.get("section"),
            })
    for candidate in grouped.values():
        keyword_score = candidate.get("keyword_score", 0.0)
        candidate["best_score"] = max(
            0.75 * candidate["best_score"] + 0.25 * keyword_score,
            0.80 * keyword_score,
        )
        candidate["passages"] = sorted(candidate["passages"], key=lambda p: p["score"], reverse=True)[:chunks_per_candidate]
    ranked = sorted(grouped.values(), key=lambda c: c["best_score"], reverse=True)
    return ranked[:max_candidates]


def _normalize_for_search(text: str) -> str:
    text = unicodedata.normalize("NFD", text.casefold())
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", text)


def _query_terms(query: str) -> list[str]:
    stop_words = {
        "the", "and", "with", "for", "from", "are", "who", "has", "have",
        "les", "des", "une", "avec", "dans", "pour", "qui", "aux", "experience",
        "candidates", "candidate", "candidats", "candidat",
    }
    words = _normalize_for_search(query).split()
    # Two-letter domain terms such as "BI" carry useful meaning in CVs.
    return [word for word in words if len(word) > 1 and word not in stop_words]
