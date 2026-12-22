"""Repeatable CLI ingestion command for the JUDI legal corpus into CourtFlow AI."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(str(ROOT))

from app.knowledge.config import get_rag_settings
from app.knowledge.ingest import run_ingestion
from app.knowledge.store import SQLiteKnowledgeStore


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest JUDI legal corpus into CourtFlow AI RAG store")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of documents (for testing)")
    parser.add_argument("--force", action="store_true", help="Re-process even unchanged documents")
    parser.add_argument("--no-embeddings", action="store_true", help="Skip rebuilding dense embeddings")
    parser.add_argument("--doc-ids", type=str, default="", help="Comma-separated doc IDs to ingest")
    args = parser.parse_args()

    settings = get_rag_settings()
    store = SQLiteKnowledgeStore(settings.sqlite_path)
    try:
        doc_filter = {x.strip() for x in args.doc_ids.split(",") if x.strip()} if args.doc_ids else None
        stats = run_ingestion(
            store,
            settings,
            started_by="cli_admin",
            limit=args.limit,
            force=args.force,
            rebuild_embeddings=not args.no_embeddings,
            doc_ids_filter=doc_filter,
        )
        print("\n=== INGESTION SUMMARY ===")
        print(json.dumps(stats, indent=2))
        print("\n=== STORE STATS ===")
        print(json.dumps(store.get_stats(), indent=2))
    finally:
        store.close()


if __name__ == "__main__":
    main()
