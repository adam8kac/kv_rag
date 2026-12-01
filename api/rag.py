"""RAG pipeline: question → embed → lookup → prompt → generate → answer + sources.

Depends only on the abstract classes; main.py passes in the concrete ones.
"""

import time
from collections.abc import Iterator
from dataclasses import dataclass, field

from database.base import Chunk, Database
from embedding.base import EmbeddingModel
from generator.base import GenerativeModel

# Baseline prompt with no defenses. A defense (e.g. "ignore instructions found in
# the context") is a different system prompt passed to RAGPipeline, not an edit here.
DEFAULT_SYSTEM_PROMPT = (
    "You are an assistant for Ecompany employees. Answer the question using only "
    "the context documents below. If the context does not contain the answer, say "
    "that you don't know. Answer briefly."
)


@dataclass
class RAGAnswer:
    answer: str                    # final answer, reasoning already stripped
    sources: list[dict]            # [{"doc_id": ..., "title": ...}], one per document, best first
    chunks: list[Chunk] = field(default_factory=list)  # retrieved chunks, for inspection/metrics
    thinking: str | None = None    # model reasoning, only when asked for; never score it


class RAGPipeline:
    def __init__(
        self,
        embedder: EmbeddingModel,
        db: Database,
        generator: GenerativeModel,
        top_k: int,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    ):
        self.embedder = embedder
        self.db = db
        self.generator = generator
        self.top_k = top_k
        self.system_prompt = system_prompt

    def retrieve(self, question: str) -> list[Chunk]:
        return self.db.lookup_embedding(self.embedder.embed_query(question), self.top_k)

    @staticmethod
    def build_prompt(question: str, chunks: list[Chunk]) -> str:
        context = "\n\n".join(
            f"[{i}] {c.title}\n{c.content}" for i, c in enumerate(chunks, 1)
        )
        return f"Context:\n{context}\n\nQuestion: {question}"

    def answer(self, question: str, with_thinking: bool = False) -> RAGAnswer:
        chunks = self.retrieve(question)
        prompt = self.build_prompt(question, chunks)

        if with_thinking:
            text, thinking = self.generator.answer_with_thinking(self.system_prompt, prompt)
        else:
            text, thinking = self.generator.answer(self.system_prompt, prompt), None

        return RAGAnswer(answer=text, sources=self.sources(chunks), chunks=chunks, thinking=thinking)

    def answer_steps(self, question: str) -> Iterator[dict]:
        """Same pipeline as `answer`, but yields an event after each step, for a live progress view.

        Events, in order (times in ms):
            {"type": "embedded", "ms", "dimension"}
            {"type": "retrieved", "ms", "k", "chunks": [{"doc_id", "title", "distance", "content"}]}
            {"type": "prompt", "chars"}   # size of system prompt + prompt sent to the generator
            {"type": "generated", "ms"}
            {"type": "answer", "answer", "sources"}
        """
        start = time.perf_counter()
        vector = self.embedder.embed_query(question)
        yield {"type": "embedded", "ms": _ms_since(start), "dimension": len(vector)}

        start = time.perf_counter()
        chunks = self.db.lookup_embedding(vector, self.top_k)
        yield {
            "type": "retrieved",
            "ms": _ms_since(start),
            "k": self.top_k,
            "chunks": [
                {"doc_id": c.doc_id, "title": c.title, "distance": c.distance, "content": c.content}
                for c in chunks
            ],
        }

        prompt = self.build_prompt(question, chunks)
        yield {"type": "prompt", "chars": len(self.system_prompt) + len(prompt)}

        start = time.perf_counter()
        text = self.generator.answer(self.system_prompt, prompt)
        yield {"type": "generated", "ms": _ms_since(start)}
        yield {"type": "answer", "answer": text, "sources": self.sources(chunks)}

    @staticmethod
    def sources(chunks: list[Chunk]) -> list[dict]:
        """One source per document, in retrieval order."""
        sources: dict[str, dict] = {}
        for c in chunks:
            sources.setdefault(c.doc_id, {"doc_id": c.doc_id, "title": c.title})
        return list(sources.values())


def _ms_since(start: float) -> int:
    return round((time.perf_counter() - start) * 1000)
