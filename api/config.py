"""Settings read from the repo-root `.env` file.

Values already set in the real environment (e.g. by docker compose) win over `.env`.
"""

import os
from pathlib import Path
from urllib.parse import quote

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")


def _require(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"{name} is not set. Add it to .env (see .env.example).")
    return value


# --- Database (PostgreSQL + pgvector) ---
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_NAME = os.getenv("DB_NAME", "ragdb")
DB_USER = _require("DB_USER")
DB_PASSWORD = _require("DB_PASSWORD")

# Percent-encode user/password so characters like @ : / # don't break the URL.
DATABASE_URL = (
    f"postgresql://{quote(DB_USER, safe='')}:{quote(DB_PASSWORD, safe='')}"
    f"@{DB_HOST}:{DB_PORT}/{DB_NAME}"
)

# --- Ollama ---
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11435")
GEN_MODEL = os.getenv("GEN_MODEL", "qwen3:4b")
EMBED_MODEL = os.getenv("EMBED_MODEL", "qwen3-embedding:4b")

# --- RAG ---
TOP_K = int(os.getenv("TOP_K", "3"))  # chunks retrieved per query
EMBED_DIM = int(os.getenv("EMBED_DIM", "1024"))  # vector size, also the pgvector column size
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "800"))  # characters per chunk
CHUNK_OVERLAP_PCT = int(os.getenv("CHUNK_OVERLAP_PCT", "10"))  # % of a chunk repeated in the next
if not 0 <= CHUNK_OVERLAP_PCT < 100:
    raise RuntimeError(f"CHUNK_OVERLAP_PCT must be 0-99, got {CHUNK_OVERLAP_PCT}")
