import os
import sys

from qdrant_client import QdrantClient

from ai_agent.qdrant_store import COLLECTION_NAME
from ai_agent.rag import answer_question
from ai_agent.retriever import get_client


def main() -> None:
    storage_path = os.environ.get("QDRANT_PATH", "qdrant_storage")
    client = QdrantClient(path=storage_path)
    try:
        if not client.collection_exists(collection_name=COLLECTION_NAME):
            print(f"Index not found at '{storage_path}'. Run: uv run python -m ai_agent.ingest")
            return
        point_count = client.count(collection_name=COLLECTION_NAME, exact=True).count
    finally:
        client.close()

    print(f"Index ready: {point_count} points in '{storage_path}'")
    if point_count == 0:
        print("Index is empty. Run: uv run python -m ai_agent.ingest")
        return

    # You can pass your question as an argument:
    # uv run python main.py "your question here"
    query = " ".join(sys.argv[1:]).strip() or "Which candidates have Python programming experience?"
    print("\nQuestion:", query)

    answer = answer_question(query, storage_path=storage_path, doc_type="resume")

    print("\nPASSAGES USED (same as cited sources):")
    if not answer["passages"]:
        print("No passages found.")
    else:
        for index, passage in enumerate(answer["passages"], start=1):
            print("\n" + "=" * 60)
            print(f"Passage {index}")
            print("Candidate:", passage["candidate_id"])
            print("Chunk:", passage["chunk_id"])
            print("Source:", passage["source"])
            print("Score:", round(passage["score"], 4) if passage.get("score") is not None else "n/a")
            print("Text:\n", passage["text"])

    print("\nGROUNDED ANSWER")
    print(answer["answer"])
    print("Sources:", answer["sources"])

    get_client(storage_path).close()
    get_client.cache_clear()


if __name__ == "__main__":
    main()
