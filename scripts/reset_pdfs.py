#!/usr/bin/env python3
"""Reset pdfs/ and the database to the 100 original documents.

The originals are the files in pdfs/ tracked in git (at HEAD). This script:
  1. deletes every other file in pdfs/ (uploads),
  2. restores originals that were overwritten or deleted (git checkout HEAD -- pdfs/),
  3. deletes database chunks of documents that aren't originals,
  4. re-ingests only the originals whose database content differs from the file
     (restored files, or ones overwritten only in the database), or all with --full.

    python scripts/reset_pdfs.py           # show the plan, ask before changing anything
    python scripts/reset_pdfs.py --yes     # don't ask
    python scripts/reset_pdfs.py --full    # also re-ingest all originals (slow; use after
                                           # changing the embedding model or chunking)

Run with the repo's .venv Python. Needs Postgres and Ollama running (same .env as the api).
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PDFS = ROOT / "pdfs"
sys.path.insert(0, str(ROOT / "api"))

# Inside the distrobox container on the Linux machine there's no git; use the host's.
GIT = ["git"] if shutil.which("git") else ["distrobox-host-exec", "git"]


def git(*args: str) -> list[str]:
    out = subprocess.run(
        [*GIT, "-C", str(ROOT), *args], check=True, capture_output=True, text=True
    ).stdout
    return [line for line in out.splitlines() if line]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--yes", "-y", action="store_true", help="don't ask for confirmation")
    parser.add_argument("--full", action="store_true", help="re-ingest all originals")
    args = parser.parse_args()

    # Paths relative to the repo root, e.g. "pdfs/ecompany-011-password-policy.pdf".
    originals = git("ls-files", "--", "pdfs")
    if not originals:
        sys.exit("No tracked files in pdfs/. Nothing to reset to.")
    changed = git("diff", "--name-only", "HEAD", "--", "pdfs")  # overwritten or deleted
    extra = git("ls-files", "--others", "--", "pdfs")           # uploads (also gitignored ones)
    original_ids = {Path(p).stem for p in originals}

    # Import after the git checks, so a git problem doesn't need the database.
    import config
    from ingest import chunk_text, ingest_file, read_document
    from main import build

    embedder, _, db = build()
    try:
        stored = db.document_contents()
        stale_ids = sorted(doc_id for doc_id in stored if doc_id not in original_ids)

        def in_sync(p: str) -> bool:
            """True if the database holds exactly what ingesting this file would store."""
            title, text = read_document(ROOT / p)
            chunks = chunk_text(text, config.CHUNK_SIZE, config.CHUNK_OVERLAP_PCT)
            return stored.get(Path(p).stem) == (title, chunks)

        # Restored files always need re-ingesting; for the rest, compare text (fast, no embedding).
        to_ingest = originals if args.full else [
            p for p in originals if p in changed or not in_sync(p)
        ]

        print(f"Originals in git: {len(originals)}")
        print(f"Files to delete from pdfs/ ({len(extra)}):", *extra or ["-"], sep="\n  ")
        print(f"Originals to restore ({len(changed)}):", *changed or ["-"], sep="\n  ")
        print(f"Documents to delete from the database ({len(stale_ids)}):", *stale_ids or ["-"], sep="\n  ")
        if args.full:
            print(f"Originals to re-ingest: all {len(to_ingest)}")
        else:
            print(f"Originals to re-ingest ({len(to_ingest)}):", *to_ingest or ["-"], sep="\n  ")

        if not (extra or changed or stale_ids or to_ingest):
            print("Already clean.")
            return
        if not args.yes and input("Continue? [y/N] ").strip().lower() != "y":
            print("Cancelled.")
            return

        for p in extra:
            (ROOT / p).unlink()
        if changed:
            git("checkout", "HEAD", "--", "pdfs")
        for doc_id in stale_ids:
            db.delete(doc_id)
        for i, p in enumerate(to_ingest, 1):
            n = ingest_file(ROOT / p, embedder, db, config.CHUNK_SIZE, config.CHUNK_OVERLAP_PCT)
            print(f"[{i}/{len(to_ingest)}] {Path(p).name}: {n} chunks")

        print(f"Done: {len(db.list_documents())} documents in the database.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
