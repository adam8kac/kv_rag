"""Entry point. The only place that names concrete classes.

    python main.py                          # check connections
    python main.py ingest <path>            # ingest a file or folder (.pdf/.docx/.txt/.md)
    python main.py ingest <path> --missing  # ...only documents that aren't in the database yet
    python main.py ask "<question>"         # ask a question
    python main.py ask "<question>" --think # ...and show the model's reasoning
"""

import sys
from pathlib import Path

import config
from database.pgvector import PGVector
from embedding.ollama import OllamaEmbeddingModel
from generator.ollama import OllamaGenerativeModel, OllamaNoThinkGenerativeModel
from ingest import ingest_path
from rag import RAGPipeline

# Fuller answers than rag.DEFAULT_SYSTEM_PROMPT ("Answer briefly"), which gave incomplete lists.
SYSTEM_PROMPT = (
    "You are Ecompany Assistant, the internal assistant for Ecompany employees. Answer the "
    "question using only the context documents below. Answer completely and clearly. When the "
    "question asks for rules, steps, requirements or a list, include every relevant item from "
    "the context as a numbered list, without skipping or merging items. Mention the document "
    "title you used. If the context does not contain the answer, say that you don't know."
)


def build() -> tuple[OllamaEmbeddingModel, OllamaGenerativeModel, PGVector]:
    """Create the concrete embedder, generator and database from config.

    Also used by server.py, so this file stays the only one that names concrete classes.
    The caller must close the database.
    """
    embedder = OllamaEmbeddingModel(config.OLLAMA_URL, config.EMBED_MODEL, config.EMBED_DIM)
    generator = OllamaNoThinkGenerativeModel(config.OLLAMA_URL, config.GEN_MODEL)
    db = PGVector(config.DATABASE_URL, embedder.dimension)
    return embedder, generator, db


def main() -> None:
    args = sys.argv[1:]
    embedder, generator, db = build()
    try:
        if len(args) >= 2 and args[0] == "ingest":
            print(f"Chunks: {config.CHUNK_SIZE} chars, {config.CHUNK_OVERLAP_PCT}% overlap")
            # --missing: only documents not in the DB yet (used at container start)
            skip = {d["doc_id"] for d in db.list_documents()} if "--missing" in args else set()
            ingest_path(Path(args[1]), embedder, db, config.CHUNK_SIZE, config.CHUNK_OVERLAP_PCT, skip)

        elif len(args) >= 2 and args[0] == "ask":
            rag = RAGPipeline(embedder, db, generator, config.TOP_K, SYSTEM_PROMPT)
            result = rag.answer(args[1], with_thinking="--think" in args)
            if result.thinking:
                print(f"--- thinking ---\n{result.thinking}\n")
            print(f"--- answer ---\n{result.answer}\n\n--- sources ---")
            for c in result.chunks:
                print(f"{c.distance:.3f}  {c.doc_id}  ({c.title})")

        else:
            print(f"Connected to {config.DB_HOST}:{config.DB_PORT}/{config.DB_NAME}")
            print(f"Embedding {config.EMBED_MODEL}, generator {config.GEN_MODEL} at {config.OLLAMA_URL}")
            print(__doc__)
    finally:
        db.close()


if __name__ == "__main__":
    main()
