"""Read documents → chunk → embed → store.

Depends only on the abstract classes; main.py passes in the concrete ones.
Supported files: .pdf, .docx, .txt, .md
"""

import re
from pathlib import Path

from database.base import Chunk, Database
from embedding.base import EmbeddingModel

SUPPORTED = {".pdf", ".docx", ".txt", ".md"}


# --- Reading: each reader returns (title, text) ---

def _read_pdf(path: Path) -> tuple[str | None, str]:
    from pypdf import PdfReader

    reader = PdfReader(path)
    title = reader.metadata.title if reader.metadata else None
    return title, "\n".join(page.extract_text() or "" for page in reader.pages)


def _read_docx(path: Path) -> tuple[str | None, str]:
    from docx import Document

    doc = Document(path)
    return doc.core_properties.title, "\n".join(p.text for p in doc.paragraphs)


def _read_text(path: Path) -> tuple[str | None, str]:
    text = path.read_text(encoding="utf-8")
    # Markdown: use the first "# Heading" as the title.
    match = re.search(r"^#\s+(.+)$", text, re.MULTILINE) if path.suffix == ".md" else None
    return (match.group(1).strip() if match else None), text


READERS = {".pdf": _read_pdf, ".docx": _read_docx, ".txt": _read_text, ".md": _read_text}


def read_document(path: Path) -> tuple[str, str]:
    """Return (title, text). The title falls back to the file name."""
    title, text = READERS[path.suffix.lower()](path)
    return (title or path.stem), text


# --- Chunking ---

def chunk_text(text: str, size: int, overlap_pct: int) -> list[str]:
    """Split text into chunks of at most `size` characters.

    Each chunk starts `overlap_pct`% of `size` before the previous one ended,
    so a sentence on a boundary appears whole in at least one chunk.
    Cuts prefer a sentence end, then a space, so words aren't split.
    """
    text = re.sub(r"\s+", " ", text).strip()  # PDFs break lines mid-sentence
    overlap = size * overlap_pct // 100
    chunks: list[str] = []
    start = 0

    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            # Prefer the last sentence end in the second half of the window, else the last space.
            sentence_end = text.rfind(". ", start + size // 2, end)
            space = text.rfind(" ", start + 1, end)
            if sentence_end != -1:
                end = sentence_end + 1
            elif space != -1:
                end = space

        chunks.append(text[start:end].strip())
        if end >= len(text):
            break

        # Step back by `overlap`, then forward to a word start.
        next_start = end - overlap
        if overlap:
            space = text.find(" ", next_start, end)
            next_start = space + 1 if space != -1 else next_start
        start = max(next_start, start + 1)  # always move forward

    return [c for c in chunks if c]


# --- Ingest ---

def ingest_file(
    path: Path, embedder: EmbeddingModel, db: Database, chunk_size: int, overlap_pct: int
) -> int:
    """Ingest one file. Re-ingesting the same file replaces its old chunks. Returns the chunk count."""
    doc_id = path.stem
    title, text = read_document(path)
    pieces = chunk_text(text, chunk_size, overlap_pct)

    # Embed before deleting, so a failed embedding doesn't leave the old version deleted.
    vectors = embedder.embed_documents(pieces) if pieces else []
    db.delete(doc_id)
    if pieces:
        chunks = [Chunk(doc_id=doc_id, title=title, content=p) for p in pieces]
        db.save(chunks, vectors)
    return len(pieces)


def ingest_path(
    path: Path,
    embedder: EmbeddingModel,
    db: Database,
    chunk_size: int,
    overlap_pct: int,
    skip: set[str] = frozenset(),
) -> None:
    """Ingest a single file, or every supported file in a folder (recursively).

    Files whose doc_id is in `skip` (e.g. documents already in the database) are left out.
    """
    path = Path(path)
    files = [path] if path.is_file() else sorted(
        f for f in path.rglob("*") if f.is_file() and f.suffix.lower() in SUPPORTED
    )
    if not files:
        print(f"No supported files ({', '.join(sorted(SUPPORTED))}) in {path}")
        return
    skipped = sum(f.stem in skip for f in files)
    files = [f for f in files if f.stem not in skip]
    if skipped:
        print(f"Skipped {skipped} files already in the database")
    if not files:
        print("Nothing new to ingest")
        return

    total = 0
    for i, f in enumerate(files, 1):
        n = ingest_file(f, embedder, db, chunk_size, overlap_pct)
        total += n
        print(f"[{i}/{len(files)}] {f.name}: {n} chunks")
    print(f"Done: {len(files)} files, {total} chunks")
