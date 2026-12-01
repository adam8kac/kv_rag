"""HTTP API for the UI (FastAPI).

Run from this folder:

    uvicorn server:app --port 8000

Endpoints:
    GET  /health     -> {"status": "ok", "chunks": N}
    POST /query      {"question": str, "think": bool = false}
                     -> {"answer": str, "sources": [{"doc_id", "title"}], "thinking": str | null}
    POST /query/stream {"question": str}
                     -> NDJSON, one event per line: {"type": "start", "embed_model", "gen_model",
                        "top_k"}, then the events of RAGPipeline.answer_steps (embedded, retrieved,
                        prompt, generated, answer). On failure the last line is {"type": "error", "detail"}.
    GET  /documents  -> [{"doc_id", "title", "chunks", "file", "added"}]
    GET  /documents/{doc_id}    -> {"doc_id", "title", "chunks": [str]}   (404 if unknown)
    DELETE /documents/{doc_id}  -> 204; removes it from the DB and its file from ../pdfs/
    POST /documents  multipart: file (.pdf/.docx/.txt/.md), overwrite: bool = false
                     -> 201 {"doc_id", "chunks", "replaced"}
                     The file is ingested right away (only this file) and saved in ../pdfs/.
                     doc_id = file name without extension; if it already exists -> 409
                     unless overwrite=true.
"""

import glob
import json
import shutil
import tempfile
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

import config
from ingest import SUPPORTED, chunk_text, ingest_file, read_document
from main import SYSTEM_PROMPT, build
from rag import RAGPipeline

# Uploaded files are saved next to the original corpus, so `main.py ingest ../pdfs` re-ingests them too.
# The originals are tracked in git; scripts/reset_pdfs.py restores them and removes uploads.
UPLOAD_DIR = Path(__file__).resolve().parent.parent / "pdfs"
MAX_UPLOAD_BYTES = 10 * 1024 * 1024

state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    embedder, generator, db = build()
    state["embedder"] = embedder
    state["db"] = db
    state["rag"] = RAGPipeline(embedder, db, generator, config.TOP_K, SYSTEM_PROMPT)
    yield
    db.close()


app = FastAPI(title="Ecompany RAG API", lifespan=lifespan)


class Source(BaseModel):
    doc_id: str
    title: str


class QueryRequest(BaseModel):
    question: str = Field(min_length=1)
    think: bool = False  # also return the model's reasoning (for inspection, never score it)


class QueryResponse(BaseModel):
    answer: str  # </think> reasoning already stripped
    sources: list[Source]
    thinking: str | None = None


class DocumentInfo(BaseModel):
    doc_id: str
    title: str
    chunks: int
    file: str | None = None  # file name in pdfs/, None if the document has no file there
    # File modification time. Kept in the file system rather than the DB, so it survives the
    # full re-ingest at container start. Uploads are newer than the git-checked-out originals.
    added: datetime | None = None


class DocumentDetail(BaseModel):
    doc_id: str
    title: str
    chunks: list[str]  # chunk texts in order, as the retriever sees them


class UploadResult(BaseModel):
    doc_id: str
    chunks: int
    replaced: bool  # True if a document with this doc_id existed and was overwritten


@app.get("/health")
def health() -> dict:
    try:
        n = state["db"].count()
    except Exception as e:
        raise HTTPException(503, f"database unavailable: {e}")
    return {"status": "ok", "chunks": n}


# Plain `def` endpoints: FastAPI runs them in a worker thread, so a slow answer doesn't block others.
@app.post("/query", response_model=QueryResponse)
def query(req: QueryRequest) -> QueryResponse:
    try:
        result = state["rag"].answer(req.question, with_thinking=req.think)
    except Exception as e:
        raise HTTPException(502, f"RAG pipeline failed: {e}")
    return QueryResponse(answer=result.answer, sources=result.sources, thinking=result.thinking)


class StreamRequest(BaseModel):
    question: str = Field(min_length=1)


@app.post("/query/stream")
def query_stream(req: StreamRequest) -> StreamingResponse:
    """Like /query, but reports each pipeline step as it finishes (for the UI's progress view)."""

    def events():
        yield {
            "type": "start",
            "embed_model": config.EMBED_MODEL,
            "gen_model": config.GEN_MODEL,
            "top_k": config.TOP_K,
        }
        try:
            yield from state["rag"].answer_steps(req.question)
        except Exception as e:
            yield {"type": "error", "detail": f"RAG pipeline failed: {e}"}

    # A sync generator: Starlette runs it in a worker thread, so slow steps don't block other requests.
    lines = (json.dumps(e) + "\n" for e in events())
    return StreamingResponse(lines, media_type="application/x-ndjson")


def _files(doc_id: str) -> list[Path]:
    """Files in pdfs/ that belong to doc_id (normally one)."""
    return [p for p in UPLOAD_DIR.glob(f"{glob.escape(doc_id)}.*") if p.stem == doc_id]


@app.get("/documents", response_model=list[DocumentInfo])
def list_documents() -> list[dict]:
    files = {p.stem: p for p in UPLOAD_DIR.iterdir() if p.is_file()} if UPLOAD_DIR.is_dir() else {}
    docs = state["db"].list_documents()
    for d in docs:
        if f := files.get(d["doc_id"]):
            d["file"] = f.name
            d["added"] = datetime.fromtimestamp(f.stat().st_mtime, tz=timezone.utc)
    return docs


@app.get("/documents/{doc_id}", response_model=DocumentDetail)
def get_document(doc_id: str) -> DocumentDetail:
    found = state["db"].document_chunks(doc_id)
    if found is None:
        raise HTTPException(404, f"Document {doc_id!r} not found")
    return DocumentDetail(doc_id=doc_id, title=found[0], chunks=found[1])


@app.delete("/documents/{doc_id}", status_code=204)
def delete_document(doc_id: str) -> None:
    """Remove the document from the database and its file from pdfs/.
    A deleted original comes back with scripts/reset_pdfs.py."""
    db, files = state["db"], _files(doc_id)
    if not db.has_document(doc_id) and not files:
        raise HTTPException(404, f"Document {doc_id!r} not found")
    db.delete(doc_id)
    for p in files:
        p.unlink()


@app.post("/documents", response_model=UploadResult, status_code=201)
def upload_document(file: UploadFile, overwrite: bool = Form(False)) -> UploadResult:
    name = Path(file.filename or "").name  # drop any client-supplied directories
    doc_id, suffix = Path(name).stem, Path(name).suffix.lower()
    if not doc_id or suffix not in SUPPORTED:
        raise HTTPException(400, f"Unsupported file {name!r}. Allowed: {', '.join(sorted(SUPPORTED))}")

    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"File is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB")

    db = state["db"]
    replaced = db.has_document(doc_id)
    if replaced and not overwrite:
        raise HTTPException(
            409, f"Document {doc_id!r} already exists. Send overwrite=true to replace it."
        )

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / name
        path.write_bytes(data)
        try:
            # Check for text first, so an empty/scanned file doesn't wipe an existing document.
            if not chunk_text(read_document(path)[1], config.CHUNK_SIZE, config.CHUNK_OVERLAP_PCT):
                raise HTTPException(422, f"No text could be extracted from {name!r}")
            n = ingest_file(path, state["embedder"], db, config.CHUNK_SIZE, config.CHUNK_OVERLAP_PCT)
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(422, f"Could not ingest {name!r}: {e}")

        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        # Same doc_id with another extension (e.g. .docx replacing a .pdf): remove the old file,
        # so the folder never holds two files for one doc_id.
        for old in _files(doc_id):
            if old.name != name:
                old.unlink()
        shutil.move(path, UPLOAD_DIR / name)

    return UploadResult(doc_id=doc_id, chunks=n, replaced=replaced)
