from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class Chunk:
    """One piece of a document, as stored in and returned from the database."""

    doc_id: str
    title: str
    content: str
    distance: float | None = None  # filled in by lookup_embedding(), lower = closer


class Database(ABC):
    """Vector store for document chunks. The pipeline only depends on this class."""

    @abstractmethod
    def save(self, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        """Store chunks with their embeddings. `chunks[i]` belongs to `vectors[i]`."""

    @abstractmethod
    def lookup_embedding(self, vector: list[float], k: int) -> list[Chunk]:
        """Return the `k` chunks closest to `vector`, closest first, with `distance` set."""

    @abstractmethod
    def delete(self, doc_id: str) -> None:
        """Remove every chunk that belongs to the document `doc_id`."""
