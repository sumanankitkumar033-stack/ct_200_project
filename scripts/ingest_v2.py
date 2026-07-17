"""Ingest the v2 manual directly (no running server needed). Run
scripts/ingest_v1.py first -- this triggers version matching against
whatever the latest existing version of "CT-200 Manual" is.

    python scripts/ingest_v1.py
    python scripts/ingest_v2.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db import init_db, SessionLocal
from app.services.ingestion_service import ingest_document

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PDF_PATH = os.path.join(HERE, "data", "ct200_manual_v2.pdf")

if __name__ == "__main__":
    init_db()
    db = SessionLocal()
    try:
        version = ingest_document(db, "CT-200 Manual", PDF_PATH, "ct200_manual_v2.pdf")
        print(f"Ingested document_id={version.document_id} version_id={version.id} "
              f"version_number={version.version_number}")
    finally:
        db.close()
