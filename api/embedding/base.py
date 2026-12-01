from abc import ABC, abstractmethod


class EmbeddingModel(ABC):
    """Turns text into vectors. The pipeline only depends on this class.

    Use the same model and dimension for ingest and for queries, otherwise
    the vectors aren't comparable.
    """

    @property
    @abstractmethod
    def dimension(self) -> int:
        """Length of every vector this model returns. The database sizes its vector column from it."""

    @abstractmethod
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed document chunks for storage. Returns one vector per text, in the same order."""

    @abstractmethod
    def embed_query(self, text: str) -> list[float]:
        """Embed a user question for lookup.

        Separate from `embed_documents` because some models (e.g. qwen3-embedding)
        expect an instruction prefix on queries only. Subclasses handle that.
        """
