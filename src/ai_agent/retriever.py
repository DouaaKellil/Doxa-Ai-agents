
from sentence_transformers import SentenceTransformer
from qdrant_client import QdrantClient

from ai_agent.embedder import MODEL_NAME
from ai_agent.qdrant_store import COLLECTION_NAME


def search_cv(
    query: str,
    limit: int = 3,
    storage_path: str = "qdrant_storage",
) -> list[dict]:

    if not query.strip():
        raise ValueError("Search query cannot be empty.")

    if limit <= 0:
        raise ValueError("Limit must be greater than zero.")

    # 1. Load the embedding model
    model = SentenceTransformer(MODEL_NAME)

    # 2. Convert the question into a vector
    query_vector = model.encode(
        query,
        convert_to_numpy=True,
        normalize_embeddings=True,
    ).tolist()

    # 3. Connect to Qdrant
    client = QdrantClient(path=storage_path)

    try:
        # 4. Search for similar CV chunks
        results = client.query_points(
            collection_name=COLLECTION_NAME,
            query=query_vector,
            limit=limit,
            with_payload=True,
        ).points

        # 5. Extract useful information
        retrieved_chunks = []

        for result in results:
            retrieved_chunks.append({
                "candidate_id": result.payload["candidate_id"],
                "chunk_id": result.payload["chunk_id"],
                "source": result.payload["source"],
                "text": result.payload["text"],
                "score": result.score,
            })

        return retrieved_chunks

    finally:
        client.close()
