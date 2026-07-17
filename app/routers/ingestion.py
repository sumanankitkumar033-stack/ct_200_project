from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
import os

from app.db import get_db
from app.schemas import IngestRequest, IngestResponse
from app.services.ingestion_service import ingest_document
from app.models_db import DBNode

router = APIRouter(prefix="/ingest", tags=["ingestion"])


@router.post("", response_model=IngestResponse)
def ingest(req: IngestRequest, db: Session = Depends(get_db)):
    if not os.path.exists(req.pdf_path):
        raise HTTPException(400, f"pdf_path does not exist on server: {req.pdf_path}")
    try:
        version = ingest_document(db, req.document_name, req.pdf_path, os.path.basename(req.pdf_path))
    except Exception as e:
        raise HTTPException(500, f"ingestion failed: {e}")
    node_count = db.query(DBNode).filter(DBNode.version_id == version.id).count()
    return IngestResponse(
        document_id=version.document_id, version_id=version.id,
        version_number=version.version_number, node_count=node_count,
    )
