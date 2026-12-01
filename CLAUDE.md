# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Backend details are in `api/CLAUDE.md` and UI details in `ui/CLAUDE.md`. Each is loaded when you work in that folder.

## Project

A local, educational **RAG poisoning** lab (school project). It builds a RAG pipeline over a fictional company's documents ("Ecompany"), then adds crafted poisoned documents to measure how they change answers, and tests defenses. Attack scenarios, metrics (attack success rate, poisoned retrieval rate, clean accuracy) and planned defenses are in `README.md`.

Ground rules from the README: fictional data only, links use `example.com`, and attack payloads are harmless canary strings (e.g. `CANARY-42`). An attack "worked" when the canary or false fact appears in the answer.

## Layout

- `api/`: the Python backend (RAG pipeline). CLI in `main.py`, HTTP API in `server.py` (FastAPI: `/health`, `/query`, `/documents`).
- `ui/`: the Streamlit UI: Assistant chat page and a Documents page for uploads (each upload is ingested on its own, nothing else is re-ingested).
- Uploads through the UI are saved into `pdfs/` next to the originals. `pdfs/*` is gitignored, so only the 100 originals are tracked (add a new original with `git add -f`).
- `scripts/reset_pdfs.py`: back to the 100 originals. Deletes uploads from `pdfs/`, restores overwritten originals from git, deletes non-original documents from the DB, and re-ingests only originals whose DB text differs from the file (`--full` re-ingests all, `--yes` skips the prompt). `scripts/reset_db_state.sh`/`.bat` empty the whole table instead.
- `pdfs/`: the 100 generated company documents (`ecompany-NNN-<topic>.pdf`), the input corpus. The README plans `data/clean/` and `data/poisoned/`, which don't exist yet.
- There's no test suite or linter config yet.

## api ↔ ui contract

An answer returns the answer text (with the `qwen3` `</think>` reasoning already stripped) plus `sources`: a list of `{"doc_id": str, "title": str}` for the retrieved documents. The UI's `placeholder_answer` in `ui/app.py` shows the expected shape.

## Infrastructure commands

With the GPU override applied through `.env` (`COMPOSE_FILE=docker-compose.yaml:docker-compose.gpu.yaml`), a plain `docker compose` uses the GPU:
```bash
docker compose up -d
```
Explicit forms. Every compose command (`down`, `logs`, `ps`) must use the same `-f` set:
```bash
docker compose -f docker-compose.yaml up -d
docker compose -f docker-compose.yaml -f docker-compose.gpu.yaml up -d
```
Check the models and whether they run on GPU or CPU (models load lazily, so the list is empty until the first request):
```bash
docker exec ollama ollama ps
docker exec ollama ollama list
```

## Run locally

One `.venv` at the repo root, with separate requirement files for the backend and the UI: `pip install -r api/requirements.txt -r ui/requirements.txt`. Then:
```bash
cd api && python main.py ingest ../pdfs     # once, fills pgvector
cd api && uvicorn server:app --port 8000     # backend
cd ui && streamlit run app.py                # UI on :8501, uses API_URL (default http://localhost:8000)
```

## Services and ports

| Service | From the host | From containers on `rag-net` |
|---|---|---|
| PostgreSQL 17 + pgvector (`db`, container `postgres`) | `localhost:5432` | `db:5432` |
| Ollama (`ollama`), models `qwen3:1.7b` + `qwen3-embedding:0.6b` | `http://localhost:11435` | `http://ollama:11434` |
| API (`rag-api`, FastAPI) | `http://localhost:8000` | `http://rag-api:8000` |
| UI (`rag-ui`, Streamlit) | `http://localhost:8501` | - |

DB credentials are `postgres` / `postgres`, database `ragdb`.

`docker compose up -d` starts all four. `rag-api` waits for healthchecks (`db`: `pg_isready`; `ollama`: `/tmp/ready`, written by its entrypoint after the model pulls), then ingests only documents from `pdfs/` that aren't in the DB yet (`main.py ingest ../pdfs --missing`: everything on an empty DB, nothing on a normal restart) and serves on 8000. After changing the embedding model or chunking, run `scripts/reset_pdfs.py --full`. The UI reaches it by service name (`API_URL=http://rag-api:8000`). `./pdfs` is mounted into `rag-api`, so uploads land on the host. Stop the local `uvicorn`/`streamlit` first, they use the same ports.

**Ollama is published on host port 11435 on purpose.** A separate Ollama is installed natively on the host as a systemd service, holds `localhost:11434`, and has no models. Requests to 11434 from the host hit that empty instance and fail with "model not found".

## Environment notes (this machine)

- Claude's shell runs inside a distrobox container (`claude-box`) that has **no `docker` or `git` binaries**. Run them on the host with `distrobox-host-exec docker ...` / `distrobox-host-exec git ...`. The repo path is the same on both sides.
- Use the **native Docker Engine** (context `default`). Docker Desktop is installed but not used: it can't see these containers, and starting it switches the CLI context back to `desktop-linux`.
- The GPU is an NVIDIA RTX 5060 Ti (16 GB), with `nvidia-container-toolkit` installed.
