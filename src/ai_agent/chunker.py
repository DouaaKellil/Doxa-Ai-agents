
from pathlib import Path

from langchain_text_splitters import RecursiveCharacterTextSplitter


def clean_text(text: str) -> str:
    """Normalize whitespace in extracted PDF text."""

    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(line.strip() for line in text.splitlines())

    return text.strip()


def chunk_text(
    text: str,
    source: str,
    candidate_id: str,
    chunk_size: int = 1000,
    chunk_overlap: int = 150,
) -> list[dict]:
    """
    Split extracted CV text into overlapping chunks.

    Each chunk contains its ID, candidate ID, source filename and text.
    """

    if not text.strip():
        return []

    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than zero.")

    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError(
            "chunk_overlap must be non-negative and smaller than chunk_size."
        )

    cleaned_text = clean_text(text)

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
        length_function=len,
    )

    text_pieces = splitter.split_text(cleaned_text)

    chunks = []

    for index, piece in enumerate(text_pieces, start=1):
        chunks.append({
            "chunk_id": f"{candidate_id}-chunk-{index}",
            "candidate_id": candidate_id,
            "source": Path(source).name,
            "text": piece,
        })

    return chunks
