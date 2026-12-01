# api

Backend service for RAG_poisoning. **Status: not implemented, documentation only.**

Planned: Python (libraries `ollama`, `psycopg`, `pgvector`, `pypdf`), PostgreSQL + pgvector, Ollama (`qwen3:4b` generator, `qwen3-embedding:4b` embeddings). Runs as the `api` service in Docker on the `rag-net` network and reaches:

- PostgreSQL at `db:5432` (database `ragdb`)
- Ollama at `http://ollama:11434` (from your machine: `http://localhost:11435`)

## Code structure

```
api/
├── main.py
├── config.py
├── rag.py
├── ingest.py
├── generator/
│   ├── base.py
│   └── ollama.py
├── embedding/
│   ├── base.py
│   └── ollama.py
├── database/
│   ├── base.py
│   └── pgvector.py
└── requirements.txt
```

| File                   | Contains                                                       |
| ---------------------- | -------------------------------------------------------------- |
| `main.py`              | Entry point: builds the concrete objects, asks questions        |
| `config.py`            | Reads `.env`: URLs, model names, `EMBED_DIM`, `TOP_K`           |
| `rag.py`               | `RAGPipeline`: retrieve → build prompt → generate               |
| `ingest.py`            | Read PDFs → chunk → embed → store                               |
| `generator/base.py`    | `GenerativeModel(ABC)`                                          |
| `generator/ollama.py`  | `OllamaGenerativeModel(GenerativeModel)`                        |
| `embedding/base.py`    | `EmbeddingModel(ABC)`                                           |
| `embedding/ollama.py`  | `OllamaEmbeddingModel(EmbeddingModel)`                          |
| `database/base.py`     | `Database(ABC)` + `Chunk` dataclass                             |
| `database/pgvector.py` | `PgVectorDatabase(Database)`                                    |
| `requirements.txt`     | `ollama`, `psycopg[binary]`, `pgvector`, `pypdf`, `python-docx`, `python-dotenv`, `fastapi`, `uvicorn`, `python-multipart` |

### Design: abstract base classes

Each role (generator, embedding, database) has an abstract base class in `base.py` and one concrete class per implementation. Switching a model or database means **adding a new subclass** (e.g. `generator/gemma.py`), never editing existing classes.

- `rag.py` and `ingest.py` depend **only on the abstract classes**.
- `main.py` is the **only** place that names concrete classes.
- Base classes stay small: only the methods the pipeline actually calls.

```python
class GenerativeModel(ABC):
    @abstractmethod
    def generate(self, system: str, user: str) -> str: ...

class EmbeddingModel(ABC):
    @property
    @abstractmethod
    def dimension(self) -> int: ...
    @abstractmethod
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    @abstractmethod
    def embed_query(self, text: str) -> list[float]: ...

@dataclass
class Chunk:
    doc_id: str
    content: str
    distance: float | None = None

class Database(ABC):
    @abstractmethod
    def add(self, chunks: list[Chunk], vectors: list[list[float]]) -> None: ...
    @abstractmethod
    def search(self, vector: list[float], k: int) -> list[Chunk]: ...
```

Why it looks like this:

- **`embed_documents` vs. `embed_query`:** some models (e.g. `qwen3-embedding`) add an instruction to queries only. Each subclass handles its own model's quirks.
- **`dimension` on the embedding model:** the database creates its `vector(N)` column from it, so the two never get out of sync.
- **`generate` returns clean text:** model quirks such as stripping the `<think>` block of `qwen3` stay inside `OllamaGenerativeModel`.

### Data flow

```
ingest.py:  PDF → text → chunks → EmbeddingModel.embed_documents → Database.add

rag.py:     question → EmbeddingModel.embed_query → Database.search (top k)
                     → GenerativeModel.generate(prompt with chunk texts) → answer + sources
```

Defenses can later wrap the same interfaces (e.g. a `FilteringDatabase(Database)` that drops suspicious chunks in `search()`), so they can be switched on and off without changing the pipeline.

## Planned responsibilities

| Area                   | Responsibility                                                          |
| ---------------------- | ----------------------------------------------------------------------- |
| Ingestion              | Load docs from `data/clean` and `data/poisoned`, chunk, embed, store in pgvector |
| Retrieval + generation | Retrieve top-k chunks (`TOP_K`), build the prompt, call Ollama, strip the `<think>` block, return answer + sources |
| Attack scenarios       | Enable/disable poisoned document sets per scenario                      |
| Defenses               | Apply selected defenses at ingest, retrieval, or answer time            |
| Evaluation             | Run the eval question set against clean/poisoned KBs and compute metrics |

## Draft endpoints

> **DRAFT** — names, shapes, and grouping will change.

| Method | Path                    | Purpose                                                       |
| ------ | ----------------------- | ------------------------------------------------------------- |
| GET    | `/health`               | Service, PostgreSQL and Ollama status                         |
| POST   | `/ingest`               | (Re)ingest a dataset (`clean` or a poisoned scenario)         |
| GET    | `/documents`            | List ingested documents with source, dataset, trust level     |
| GET    | `/documents/:id`        | Show one document and its chunks                              |
| POST   | `/query`                | Ask a question against one KB with selected defenses          |
| POST   | `/compare`              | Ask the same question against clean and poisoned KBs          |
| GET    | `/scenarios`            | List attack scenarios                                         |
| GET    | `/defenses`             | List available defenses                                       |
| POST   | `/eval/run`             | Run the evaluation set                                        |
| GET    | `/eval/results`         | Get metrics from previous runs                                |

## Open decisions

- TODO: HTTP framework (e.g. FastAPI, Flask).
- TODO: one pgvector table with a dataset column vs. separate tables.
- TODO: how eval results are stored (JSON files vs. database).
