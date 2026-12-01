#!/usr/bin/env bash
# Delete every ingested chunk from the pgvector database.
#
#   ./scripts/reset_db_state.sh          empty the table (keeps its embedding size)
#   ./scripts/reset_db_state.sh --drop   drop the table; the api recreates it on the
#                                        next run (use this after changing EMBED_DIM)
set -euo pipefail

CONTAINER=postgres
DB=ragdb
TABLE=chunks

case "${1:-}" in
  "")     SQL="TRUNCATE ${TABLE} RESTART IDENTITY;" ;;
  --drop) SQL="DROP TABLE IF EXISTS ${TABLE};" ;;
  *)      echo "usage: $0 [--drop]" >&2; exit 2 ;;
esac

echo "Running on ${CONTAINER}/${DB}: ${SQL}"
docker exec "${CONTAINER}" psql -v ON_ERROR_STOP=1 -U postgres -d "${DB}" -c "${SQL}"
