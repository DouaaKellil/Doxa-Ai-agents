
import pymupdf
from pathlib import Path
import unicodedata
import re


def load_pdf(file_path: str | Path) -> str:
    text = ""

    with pymupdf.open(file_path) as document:
        for page in document:
            text += page.get_text() + "\n"

    # NFC joins decomposed accents into their normal French spelling.
    # Some fonts extract an acute between a consonant and its vowel, e.g.
    # ``D ́eveloppeuse``. Move it onto the vowel before NFC normalization.
    text = re.sub(
        r"([A-Za-z])\s+\u0301([aeiou])",
        lambda match: match.group(1) + unicodedata.normalize("NFC", match.group(2) + "\u0301"),
        text,
        flags=re.IGNORECASE,
    )
    return unicodedata.normalize("NFC", text)
