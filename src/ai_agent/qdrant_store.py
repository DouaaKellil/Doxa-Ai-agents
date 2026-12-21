
from uuid import uuid5, NAMESPACE_URL

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    PointStruct,
    VectorParams,
)


COLLECTION_NAME = "cv_collection"
VECTOR_SIZE = 384


def reset_collection(storage_path: str = "qdrant_storage") -> None:
    """Create an empty collection before a fresh ingestion run."""
    client = QdrantClient(path=storage_path)
    try:
        if client.collection_exists(collection_name=COLLECTION_NAME):
            client.delete_collection(collection_name=COLLECTION_NAME)
        client.create_collection(
            collection_name=COLLECTION_NAME,
            vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE),
        )
    finally:
        client.close()


def store_chunks(
    embedded_chunks: list[dict],
    storage_path: str = "qdrant_storage",
) -> int:
    client = QdrantClient(path=storage_path)

    try:
        # 1. Check whether the collection already exists
        collection_exists = client.collection_exists(
            collection_name=COLLECTION_NAME
        )

        # 2. Create the collection if necessary
        if not collection_exists:
            client.create_collection(
                collection_name=COLLECTION_NAME,
                vectors_config=VectorParams(
                    size=VECTOR_SIZE,
                    distance=Distance.COSINE,
                ),
            )

        # 3. Prepare points
        points = []

        for chunk in embedded_chunks:

            vector = chunk["embedding"]

            if len(vector) != VECTOR_SIZE:
                raise ValueError(
                    f"Invalid vector dimension for {chunk['chunk_id']}: "
                    f"expected {VECTOR_SIZE}, got {len(vector)}"
                )

            point_id = str(
                uuid5(NAMESPACE_URL, f"{chunk['candidate_id']}:{chunk['chunk_id']}")
            )

            points.append(
                PointStruct(
                    id=point_id,
                    vector=vector,
                    payload={
                        "chunk_id": chunk["chunk_id"],
                        "candidate_id": chunk["candidate_id"],
                        "source": chunk["source"],
                        "text": chunk["text"],
                        "doc_type": "resume",
                        "job_id": chunk.get("job_id"),
                        "section": chunk.get("section"),
                        "embedding_model": chunk["embedding_model"],
                    },
                )
            )

        # 4. Insert or update points
        client.upsert(
            collection_name=COLLECTION_NAME,
            points=points,
        )

        # 5. Count stored points
        result = client.count(
            collection_name=COLLECTION_NAME,
            exact=True,
        )

        return result.count

    finally:
        client.close()
