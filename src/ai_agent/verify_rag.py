"""Print retrieval results for the requested beginner checks."""

import os
from collections import Counter

from qdrant_client import QdrantClient

from ai_agent.qdrant_store import COLLECTION_NAME
from ai_agent.rag import answer_question
from ai_agent.retriever import get_client, search_candidates, search_cv


QUERIES = [
    "Candidates with Python programming experience",
    "Experience with Power BI",
    "Candidats avec une expAcrience en comptabilitAc",
    "Profil ressources humaines",
    "Java developer",
]
EXPECTED = {
    QUERIES[0]: {"CV-0001", "CV-0003"},
    QUERIES[1]: {"CV-0002"},
    QUERIES[2]: {"CV-0004"},
    QUERIES[3]: {"CV-0005"},
}
TEST_CANDIDATES = [f"CV-000{i}" for i in range(1, 6)]


def main() -> None:
    storage_path = os.environ.get("QDRANT_PATH", "qdrant_storage")
    client = QdrantClient(path=storage_path)
    try:
        count = client.count(collection_name=COLLECTION_NAME, exact=True).count
        records, _ = client.scroll(
            collection_name=COLLECTION_NAME,
            limit=10000,
            with_payload=["candidate_id"],
        )
        indexed = Counter(point.payload["candidate_id"] for point in records)
    finally:
        client.close()

    print(f"Indexed point count: {count}")
    print(f"Indexed candidate count: {len(indexed)}")
    for candidate_id in (f"CV-000{i}" for i in range(1, 6)):
        print(f"{candidate_id}: {indexed.get(candidate_id, 0)} chunks")

    for query in QUERIES:
        print(f"\nQuery (five requested CVs): {query}")
        vector_chunks = search_cv(query, limit=1000, storage_path=storage_path, candidate_ids=TEST_CANDIDATES)
        vector_scores: dict[str, float] = {}
        for chunk in vector_chunks:
            cid = chunk["candidate_id"]
            vector_scores[cid] = max(vector_scores.get(cid, 0.0), chunk["score"])
        vector_order = sorted(vector_scores, key=vector_scores.get, reverse=True)
        targets = EXPECTED.get(query, set())
        print(
            "  Vector-only target rank(s):",
            [
                f"{candidate_id}={vector_order.index(candidate_id) + 1}"
                for candidate_id in sorted(targets)
                if candidate_id in vector_order
            ]
            or "none",
        )
        hybrid_results = search_candidates(
            query,
            max_candidates=5,
            storage_path=storage_path,
            candidate_ids=TEST_CANDIDATES,
        )
        print("  Keyword + vector order:")
        for result in hybrid_results:
            print(f"  {result['candidate_id']} ({result['best_score']:.3f})")

    query = "banking sector projects AND real Power BI experience"
    print(f"\nGlobal ranking: {query}")
    for result in search_candidates(query, max_candidates=5, storage_path=storage_path):
        print(f"  {result['candidate_id']} ({result['best_score']:.3f})")

    print("\nJava developer answer:")
    print(answer_question("Java developer", storage_path=storage_path, candidate_ids=TEST_CANDIDATES)["answer"])

    get_client(storage_path).close()
    get_client.cache_clear()


if __name__ == "__main__":
    main()
