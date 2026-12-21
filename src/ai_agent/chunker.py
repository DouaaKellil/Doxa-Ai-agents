
from pathlib import Path
import re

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
    chunk_size: int = 700,
    chunk_overlap: int = 100,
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

    section_pattern = re.compile(
        r"(?im)^\s*(Profil|Profile|Expériences?(?: professionnelles?)?|Experiences?|Professional Experience|"
        r"Projets?(?: universitaires?)?|Projects?(?: university)?|Compétences|Technical Skills|Skills?|Formation|Education)\s*:?\s*$"
    )
    matches = list(section_pattern.finditer(cleaned_text))
    sections: list[tuple[str | None, str]] = []
    if matches:
        if matches[0].start() > 0:
            sections.append((None, cleaned_text[:matches[0].start()].strip()))
        for index, match in enumerate(matches):
            end = matches[index + 1].start() if index + 1 < len(matches) else len(cleaned_text)
            heading = match.group(1).casefold()
            section = (
                "Profil" if heading in {"profil", "profile"}
                else "Expérience" if "experience" in heading or "expérience" in heading
                else "Projets" if heading.startswith(("projet", "project"))
                else "Compétences" if "skill" in heading or "compétence" in heading
                else "Formation" if heading in {"formation", "education"}
                else match.group(1)
            )
            sections.append((section, cleaned_text[match.start():end].strip()))
    else:
        sections = [(None, cleaned_text)]

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
        length_function=len,
    )

    chunks = []
    index = 1
    for section, section_text in sections:
        if not section_text:
            continue
        for piece in splitter.split_text(section_text):
            chunks.append({
                "chunk_id": f"{candidate_id}-chunk-{index}",
                "candidate_id": candidate_id,
                "source": Path(source).name,
                "text": piece,
                "section": section,
            })
            index += 1

    return chunks
