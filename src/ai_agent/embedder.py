from sentence_transformers import SentenceTransformer
from functools import lru_cache


MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
EMBEDDING_DIMENSION = 384


@lru_cache(maxsize=1)
def get_embedding_model() -> SentenceTransformer:
    """Load the local embedding model once for the whole ingestion run."""
    return SentenceTransformer(MODEL_NAME)


def embed_chunks(
    chunks: list[dict],
    batch_size: int = 32,
) -> list[dict]:
    """
    Generate local embeddings for document chunks.

    Each returned chunk contains its original data,
    an embedding vector, and the embedding model name.
    """

    if not chunks:
        return []

    if batch_size <= 0:
        raise ValueError("batch_size must be greater than zero.")

    model = get_embedding_model()

    embedded_chunks = []

    for start in range(0, len(chunks), batch_size):
        batch = chunks[start:start + batch_size]

        texts = [chunk["text"] for chunk in batch]

        vectors = model.encode(
            texts,
            batch_size=batch_size,
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )

        for chunk, vector in zip(batch, vectors):
            embedded_chunk = chunk.copy()

            embedded_chunk["embedding"] = vector.tolist()
            embedded_chunk["embedding_model"] = MODEL_NAME
            embedded_chunk["embedding_dimension"] = EMBEDDING_DIMENSION

            embedded_chunks.append(embedded_chunk)

    return embedded_chunks
