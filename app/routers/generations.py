from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.models_db import Selection
from app.schemas import GenerateRequest
from app.services.selection_service import reconstruct_selection_sections
from app.services.generation_service import generate_test_cases_for_selection, GenerationFailedError
from app.services.staleness_lookup import generation_staleness
from app.store import json_store

router = APIRouter(tags=["generation"])


@router.post("/generations")
def generate(req: GenerateRequest, db: Session = Depends(get_db)):
    selection = db.query(Selection).filter(Selection.id == req.selection_id).one_or_none()
    if selection is None:
        raise HTTPException(404, "selection not found")

    sections = reconstruct_selection_sections(db, selection)
    if not sections:
        raise HTTPException(400, "selection has no nodes")

    try:
        record = generate_test_cases_for_selection(
            selection_id=selection.id, selection_name=selection.name,
            document_id=selection.document_id, sections=sections,
            force_regenerate=req.force_regenerate,
        )
    except GenerationFailedError as e:
        # visible, inspectable failure -- not a silently-swallowed one.
        raise HTTPException(
            status_code=502,
            detail={"message": str(e), "generation_id": e.generation_id},
        )
    return record


@router.get("/generations/{generation_id}")
def get_generation(generation_id: str, db: Session = Depends(get_db)):
    record = json_store.load_generation(generation_id)
    if record is None:
        raise HTTPException(404, "generation not found")
    staleness = generation_staleness(db, record["document_id"], record["source_node_snapshot"])
    return {**record, "staleness": staleness}


@router.get("/selections/{selection_id}/generations")
def get_generations_for_selection(selection_id: str, db: Session = Depends(get_db)):
    records = json_store.find_by_selection(selection_id)
    out = []
    for r in records:
        staleness = generation_staleness(db, r["document_id"], r["source_node_snapshot"])
        out.append({**r, "staleness": staleness})
    return out


@router.get("/nodes/{node_id}/generations")
def get_generations_for_node(node_id: str, db: Session = Depends(get_db)):
    """Retrieve every generation that used this logical node (across any
    version pin) as a source -- resolves via logical_id, not raw node_id,
    so this also surfaces generations built from an OLDER version of the
    same logical section."""
    from app.models_db import DBNode
    node = db.query(DBNode).filter(DBNode.id == node_id).one_or_none()
    if node is None:
        raise HTTPException(404, "node not found")
    records = json_store.find_by_node_logical_id(node.logical_id)
    out = []
    for r in records:
        staleness = generation_staleness(db, r["document_id"], r["source_node_snapshot"])
        out.append({**r, "staleness": staleness})
    return out
