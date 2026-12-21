
import pymupdf
from pathlib import Path


def load_pdf(file_path: str | Path) -> str:
    text = ""

    with pymupdf.open(file_path) as document:
        for page in document:
            text += page.get_text() + "\n"

    return text
