# api/CLAUDE.md

Backend guidance. Loaded together with the root `CLAUDE.md`, which covers ports, Docker and the environment.

## State

Python. Working pipeline: `main.py` (CLI: ingest/ask, and `build()` which creates the concrete classes), `server.py` (FastAPI, run with `uvicorn server:app --port 8000`): `GET /health`, `POST /query` → `{answer, sources, thinking}`, `POST /query/stream` (NDJSON progress events from `RAGPipeline.answer_steps`, used by the UI), `GET /documents` (each with `file` and `added` = file time in `../pdfs/`, which survives the re-ingest at container start), `GET /documents/{doc_id}` (chunk texts), `DELETE /documents/{doc_id}` (DB rows + file), `POST /documents` (multipart upload, ingests only that file; existing doc_id → 409 unless `overwrite=true`; files saved in `../pdfs/`, a same-doc_id file with another extension is removed). Uploads need `python-multipart`. The design is in `README.md` here ("Code structure").

## Architecture

The design rule: **add a subclass, never edit an existing implementation.**
- `generator/base.py` `GenerativeModel`, `embedding/base.py` `EmbeddingModel` and `database/base.py` `Database` (+ `Chunk` dataclass) are small ABCs. Keep them to the methods the pipeline actually calls. Concrete classes live next to them (`ollama.py`, `pgvector.py`).
- `rag.py` (`RAGPipeline`) and `ingest.py` depend only on the ABCs. `main.py` is the only place that names concrete classes.
- Model-specific quirks stay inside the subclass: `</think>` stripping in `OllamaGenerativeModel`, the query instruction in `OllamaEmbeddingModel.embed_query`.
- `EmbeddingModel.dimension` drives the pgvector `vector(N)` column, so the two can't drift apart.
- Defenses are meant to wrap these interfaces (e.g. a `FilteringDatabase(Database)`), so the pipeline doesn't change when one is switched on.
- Flow: ingest = PDF (`../pdfs/`) → text → chunks → `embed_documents` → `Database.add`. Query = `embed_query` → `Database.search(k)` → prompt built from the chunk **texts** (the generator never sees vectors) → `generate` → answer + sources.

## Models (Ollama)

- **Generator: `qwen3:4b`.** This tag is the *thinking* variant (same digest as `qwen3:4b-thinking`). It always emits reasoning, and `"think": false` does **not** suppress it. Strip everything up to and including `</think>` before returning or scoring an answer, otherwise canary checks can match text from the reasoning. The user chose to keep this model; don't switch it without asking.
- **Embeddings: `qwen3-embedding:4b`.** Native size is 2560 dimensions. `/api/embed` accepts `"dimensions": N` for any N from 32 to 2560 (larger values are an error), and the output comes back L2-normalized. Plan: `EMBED_DIM=1024`, because pgvector can't index a `vector` column above 2000 dimensions. Use the same model and dimension for ingest and for queries.
- Queries (not documents) get the prefix `Instruct: Given a question, retrieve passages that answer it\nQuery: `.
- The context is 8192 tokens server-wide (`OLLAMA_CONTEXT_LENGTH` in compose). Don't pass a different `num_ctx` per call, or Ollama reloads the model.

## Experiments

Use `temperature: 0` and a fixed `seed`. Keep chunk size, `TOP_K` and the context length fixed across clean and poisoned runs, so differences come from the poison and not from settings.
