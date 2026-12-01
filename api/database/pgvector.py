import psycopg
from pgvector import Vector
from pgvector.psycopg import register_vector
from psycopg import sql
from psycopg_pool import ConnectionPool

from database.base import Chunk, Database


class PGVector(Database):
    """Chunks stored in PostgreSQL with the pgvector extension.

    Embeddings from qwen3-embedding come back L2-normalized, so cosine distance
    (`<=>`) is used: 0 = same direction, 2 = opposite.
    """

    def __init__(self, url: str, dimension: int, table: str = "chunks"):
        self.dimension = dimension
        self.table = sql.Identifier(table)

        # The extension must exist before the pool registers the vector type on its connections.
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            self._create_table(conn, table)

        # `check` tests a connection before use and replaces a dead one, so the api
        # recovers by itself when PostgreSQL restarts.
        self.pool = ConnectionPool(
            url,
            min_size=1,
            max_size=4,
            timeout=10,  # seconds to wait for a working connection before failing the request
            kwargs={"autocommit": True},
            configure=register_vector,
            check=ConnectionPool.check_connection,
            open=True,
        )

    def _fetchall(self, query: sql.Composed, params=None) -> list[tuple]:
        with self.pool.connection() as conn:
            return conn.execute(query, params).fetchall()

    def _create_table(self, conn: psycopg.Connection, table: str) -> None:
        conn.execute(
            sql.SQL(
                """
                CREATE TABLE IF NOT EXISTS {table} (
                    id        bigserial PRIMARY KEY,
                    doc_id    text NOT NULL,
                    title     text NOT NULL,
                    content   text NOT NULL,
                    embedding vector({dim}) NOT NULL
                )
                """
            ).format(table=self.table, dim=sql.Literal(self.dimension))
        )
        conn.execute(
            sql.SQL("CREATE INDEX IF NOT EXISTS {name} ON {table} (doc_id)").format(
                name=sql.Identifier(f"{table}_doc_id_idx"), table=self.table
            )
        )
        conn.execute(
            sql.SQL(
                "CREATE INDEX IF NOT EXISTS {name} ON {table} "
                "USING hnsw (embedding vector_cosine_ops)"
            ).format(name=sql.Identifier(f"{table}_embedding_idx"), table=self.table)
        )

        # An existing table may have been made with another EMBED_DIM.
        existing = conn.execute(
            "SELECT format_type(atttypid, atttypmod) FROM pg_attribute "
            "WHERE attrelid = %s::regclass AND attname = 'embedding'",
            (table,),
        ).fetchone()[0]
        if existing != f"vector({self.dimension})":
            raise RuntimeError(
                f"Table {table!r} has embedding {existing}, but EMBED_DIM is "
                f"{self.dimension}. Drop the table and re-ingest, or use another table."
            )

    def save(self, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        if len(chunks) != len(vectors):
            raise ValueError(f"{len(chunks)} chunks but {len(vectors)} vectors")
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.executemany(
                sql.SQL(
                    "INSERT INTO {table} (doc_id, title, content, embedding) "
                    "VALUES (%s, %s, %s, %s)"
                ).format(table=self.table),
                [(c.doc_id, c.title, c.content, Vector(v)) for c, v in zip(chunks, vectors)],
            )

    def lookup_embedding(self, vector: list[float], k: int) -> list[Chunk]:
        rows = self._fetchall(
            sql.SQL(
                "SELECT doc_id, title, content, embedding <=> %(v)s AS distance "
                "FROM {table} ORDER BY embedding <=> %(v)s LIMIT %(k)s"
            ).format(table=self.table),
            {"v": Vector(vector), "k": k},
        )
        return [Chunk(doc_id=d, title=t, content=c, distance=dist) for d, t, c, dist in rows]

    def delete(self, doc_id: str) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                sql.SQL("DELETE FROM {table} WHERE doc_id = %s").format(table=self.table),
                (doc_id,),
            )

    def list_documents(self) -> list[dict]:
        """One row per document: {"doc_id", "title", "chunks"}, sorted by doc_id."""
        rows = self._fetchall(
            sql.SQL(
                "SELECT doc_id, min(title), count(*) FROM {table} GROUP BY doc_id ORDER BY doc_id"
            ).format(table=self.table)
        )
        return [{"doc_id": d, "title": t, "chunks": n} for d, t, n in rows]

    def document_contents(self) -> dict[str, tuple[str, list[str]]]:
        """{doc_id: (title, chunk texts in insert order)}. Used to check the DB against the files."""
        rows = self._fetchall(
            sql.SQL("SELECT doc_id, title, content FROM {table} ORDER BY doc_id, id").format(
                table=self.table
            )
        )
        docs: dict[str, tuple[str, list[str]]] = {}
        for doc_id, title, content in rows:
            docs.setdefault(doc_id, (title, []))[1].append(content)
        return docs

    def document_chunks(self, doc_id: str) -> tuple[str, list[str]] | None:
        """(title, chunk texts in insert order) of one document, or None if it isn't stored."""
        rows = self._fetchall(
            sql.SQL("SELECT title, content FROM {table} WHERE doc_id = %s ORDER BY id").format(
                table=self.table
            ),
            (doc_id,),
        )
        return (rows[0][0], [c for _, c in rows]) if rows else None

    def has_document(self, doc_id: str) -> bool:
        return self._fetchall(
            sql.SQL("SELECT EXISTS (SELECT 1 FROM {table} WHERE doc_id = %s)").format(
                table=self.table
            ),
            (doc_id,),
        )[0][0]

    def count(self) -> int:
        """Number of stored chunks (used by the API health check)."""
        return self._fetchall(
            sql.SQL("SELECT count(*) FROM {table}").format(table=self.table)
        )[0][0]

    def close(self) -> None:
        self.pool.close()
