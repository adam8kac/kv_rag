# ui

Streamlit frontend for RAG_poisoning ("Ecompany Assistant"). It talks only to the backend in `api/` over HTTP, never directly to Ollama or PostgreSQL.

## Install

From the repo root, in the shared `.venv`:

```bash
pip install -r ui/requirements.txt    # streamlit, requests
```

The backend has its own list in `api/requirements.txt`.

## Run

Start the backend first (`cd api && uvicorn server:app --port 8000`), then run the UI from this folder, because Streamlit reads `.streamlit/config.toml` from the working directory:

```bash
streamlit run app.py
```

The UI opens on `http://localhost:8501`. It calls the backend at `API_URL` (default `http://localhost:8000`).

## Pages

| File           | Page      | What it does                                                        |
| -------------- | --------- | ------------------------------------------------------------------- |
| `app.py`       | (router)  | `st.navigation` and page config                                     |
| `chat.py`      | Assistant | Chat with the RAG pipeline (`POST /query`), shows retrieved sources |
| `documents.py` | Documents | Upload a document (`POST /documents`) and list documents (`GET /documents`) |
| `common.py`    | (shared)  | Settings, images, `error_detail()`                                  |

## Planned

- Answers from the clean and poisoned knowledge base side by side.
- Toggle defenses on/off and see how the answers change.
- Evaluation page with attack success rate, poisoned retrieval rate and clean accuracy.
