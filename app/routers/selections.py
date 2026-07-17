from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas import SelectionCreateRequest, SelectionResponse
from app.services.selection_service import create_or_get_selection

router = APIRouter(prefix="/selections", tags=["selections"])


@router.post("", response_model=SelectionResponse)
def create_selection(req: SelectionCreateRequest, db: Session = Depends(get_db)):
    try:
        selection = create_or_get_selection(db, req.document_id, req.name, req.node_ids, req.force_new)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return SelectionResponse(
        id=selection.id, name=selection.name, document_id=selection.document_id,
        node_ids=[item.node_id for item in selection.items],
    )


@router.get("/{selection_id}", response_model=SelectionResponse)
def get_selection(selection_id: str, db: Session = Depends(get_db)):
    from app.models_db import Selection
    selection = db.query(Selection).filter(Selection.id == selection_id).one_or_none()
    if selection is None:
        raise HTTPException(404, "selection not found")
    return SelectionResponse(
        id=selection.id, name=selection.name, document_id=selection.document_id,
        node_ids=[item.node_id for item in selection.items],
    )
