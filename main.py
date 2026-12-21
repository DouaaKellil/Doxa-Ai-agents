from ai_agent.loader import load_pdf
from ai_agent.chunker import chunk_text
from ai_agent.embedder import embed_chunks
from ai_agent.qdrant_store import store_chunks


def main():

    pdf_path = "documents/cvs/CV-0001.pdf"
    candidate_id = "CV-0001"

    # Step 1: Extract text
    text = load_pdf(pdf_path)

    # Step 2: Split text into chunks
    chunks = chunk_text(
        text=text,
        source=pdf_path,
        candidate_id=candidate_id,
    )

    print(f"Total chunks: {len(chunks)}")

    # Step 3: Generate embeddings
    embedded_chunks = embed_chunks(chunks)

    print(f"Embedded chunks: {len(embedded_chunks)}")

    # Step 4: Store chunks in Qdrant
    total_points = store_chunks(embedded_chunks)

    print(f"Total points in Qdrant: {total_points}")


if __name__ == "__main__":
    main()