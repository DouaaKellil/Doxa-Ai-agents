"""Read, split, embed, and index CV PDFs in documents/CVs."""

import argparse
import os
from collections import Counter
from pathlib import Path

from ai_agent.chunker import chunk_text
from ai_agent.embedder import embed_chunks
from ai_agent.loader import load_pdf
from ai_agent.qdrant_store import reset_collection, store_chunks


CV_FOLDER = Path("documents") / "CVs"
DEFAULT_STORAGE_PATH = "qdrant_storage"
DEFAULT_TEST_STORAGE_PATH = "qdrant_test"


def ingest(
    cv_folder: Path = CV_FOLDER,
    storage_path: str = DEFAULT_STORAGE_PATH,
    only: list[str] | None = None,
) -> int:
    """Rebuild the index from CV-*.pdf files and return the point count."""
    files = sorted(cv_folder.glob("CV-*.pdf"))
    if only:
        selected = {item.strip() for item in only if item.strip()}
        files = [path for path in files if path.stem in selected]
        missing = sorted(selected - {path.stem for path in files})
        if missing:
            raise FileNotFoundError(f"Requested CVs not found in {cv_folder.resolve()}: {', '.join(missing)}")
    if not files:
        raise FileNotFoundError(f"No CV-*.pdf files found in {cv_folder.resolve()}")

    # Recreate first so a failed or repeated run cannot leave stale points.
    reset_collection(storage_path)
    all_chunks: list[dict] = []
    cv_counts: Counter[str] = Counter()

    for path in files:
        candidate_id = path.stem
        try:
            chunks = chunk_text(load_pdf(path), path.name, candidate_id)
            all_chunks.extend(chunks)
            cv_counts[candidate_id] = len(chunks)
        except Exception as error:
            print(f"FAILED {path}: {type(error).__name__}: {error}")

    embedded = embed_chunks(all_chunks)
    point_count = store_chunks(embedded, storage_path=storage_path)
    print(f"Indexed {len(cv_counts)} CVs; {point_count} chunks in '{storage_path}'.")
    for candidate_id in sorted(cv_counts):
        print(f"  {candidate_id}: {cv_counts[candidate_id]} chunks")
    return point_count


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a local Qdrant index from CV PDFs.")
    parser.add_argument(
        "--only",
        help="Comma-separated CV IDs to index, e.g. CV-0001,CV-0002. Writes to qdrant_test/ by default.",
    )
    parser.add_argument(
        "--storage-path",
        help="Qdrant local storage folder. Defaults to qdrant_storage, or qdrant_test when --only is used.",
    )
    args = parser.parse_args()

    only = [item.strip() for item in args.only.split(",")] if args.only else None
    storage_path = args.storage_path or os.environ.get("QDRANT_PATH")
    if not storage_path:
        storage_path = DEFAULT_TEST_STORAGE_PATH if only else DEFAULT_STORAGE_PATH

    ingest(storage_path=storage_path, only=only)


if __name__ == "__main__":
    main()
