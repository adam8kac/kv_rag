# Build from the repo root, because pdfs/ is outside api/:
#   docker build -f api/Dockerfile -t rag-api .
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONUNBUFFERED=1
# Same layout as the repo, so "../pdfs" resolves to /app/pdfs (mount ./pdfs or a volume there).
WORKDIR /app/api

COPY api/requirements.txt api/constraints.txt ./
RUN pip install --no-cache-dir -r requirements.txt -c constraints.txt

COPY api/ ./
# The original documents. A new volume on /app/pdfs is filled from here before the api starts.
COPY pdfs/ /app/pdfs-seed/

# Run without root. Only /app/pdfs is writable (uploads), the code stays owned by root.
RUN useradd --uid 10001 --create-home app \
    && mkdir -p /app/pdfs \
    && chown 10001:10001 /app/pdfs
USER 10001:10001

EXPOSE 8000
# At start, ingest only documents that aren't in the database yet (all of them on an empty DB,
# none on a normal restart), so existing documents aren't re-embedded every time.
# After changing the embedding model or chunking, re-ingest everything: scripts/reset_pdfs.py --full.
# `exec` makes uvicorn the main process, which keeps the container running.
CMD ["sh", "-c", "python main.py ingest ../pdfs --missing && exec uvicorn server:app --host 0.0.0.0 --port 8000"]
