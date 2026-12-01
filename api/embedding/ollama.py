import ollama

from embedding.base import EmbeddingModel

# qwen3-embedding expects this instruction on queries only, never on documents.
QUERY_PREFIX = "Instruct: Given a question, retrieve passages that answer it\nQuery: "


class OllamaEmbeddingModel(EmbeddingModel):
    """Embeddings from an Ollama server via its `/api/embed` endpoint.

    `dimension` is sent to Ollama as `dimensions`, so every vector comes back
    with exactly that length (qwen3-embedding:4b accepts 32-2560).
    """

    def __init__(self, url: str, model: str, dimension: int, batch_size: int = 32):
        self.client = ollama.Client(host=url)
        self.model = model
        self._dimension = dimension
        self.batch_size = batch_size

    @property
    def dimension(self) -> int:
        return self._dimension

    def _embed(self, texts: list[str]) -> list[list[float]]:
        response = self.client.embed(model=self.model, input=texts, dimensions=self._dimension)
        vectors = [list(v) for v in response.embeddings]
        if len(vectors) != len(texts) or any(len(v) != self._dimension for v in vectors):
            raise RuntimeError(
                f"Ollama returned {len(vectors)} vectors for {len(texts)} texts "
                f"(expected length {self._dimension})"
            )
        return vectors

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            vectors.extend(self._embed(texts[i : i + self.batch_size]))
        return vectors

    def embed_query(self, text: str) -> list[float]:
        return self._embed([QUERY_PREFIX + text])[0]
