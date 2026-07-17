from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import or_

from app.db import get_db
from app.models_db import Document, DocumentVersion, DBNode
from app.services.staleness_lookup import get_latest_version, node_staleness
from app.schemas import NodeSummary, NodeDetail

router = APIRouter(prefix="/documents", tags=["browse"])


def _resolve_version(db: Session, document_id: str, version_number: int | None) -> DocumentVersion:
    if version_number is None:
        v = get_latest_version(db, document_id)
    else:
        v = (
            db.query(DocumentVersion)
            .filter(DocumentVersion.document_id == document_id, DocumentVersion.version_number == version_number)
            .one_or_none()
        )
    if v is None:
        raise HTTPException(404, "document version not found")
    return v


@router.get("/{document_id}/sections", response_model=list[NodeSummary])
def list_top_level_sections(document_id: str, version: int | None = Query(None), db: Session = Depends(get_db)):
    v = _resolve_version(db, document_id, version)
    nodes = (
        db.query(DBNode)
        .filter(DBNode.version_id == v.id, DBNode.parent_id.is_(None))
        .order_by(DBNode.order_index)
        .all()
    )
    return nodes


@router.get("/{document_id}/nodes/{node_id}", response_model=NodeDetail)
def get_node(document_id: str, node_id: str, db: Session = Depends(get_db)):
    node = db.query(DBNode).filter(DBNode.id == node_id).one_or_none()
    if node is None:
        raise HTTPException(404, "node not found")
    return NodeDetail(
        id=node.id, logical_id=node.logical_id, heading=node.heading, level=node.level,
        node_type=node.node_type, numbering_raw=node.numbering_raw, content_hash=node.content_hash,
        body_text=node.body_text, path=node.path, parent_id=node.parent_id,
        children=[NodeSummary.model_validate(c) for c in node.children],
    )


@router.get("/{document_id}/search", response_model=list[NodeSummary])
def search_nodes(document_id: str, q: str, version: int | None = Query(None), db: Session = Depends(get_db)):
    v = _resolve_version(db, document_id, version)
    like = f"%{q}%"
    nodes = (
        db.query(DBNode)
        .filter(DBNode.version_id == v.id, or_(DBNode.heading.ilike(like), DBNode.body_text.ilike(like)))
        .order_by(DBNode.order_index)
        .all()
    )
    return nodes


@router.get("/{document_id}/nodes/{node_id}/staleness")
def check_node_staleness(document_id: str, node_id: str, db: Session = Depends(get_db)):
    result = node_staleness(db, document_id, node_id)
    if not result.get("found"):
        raise HTTPException(404, "node not found")
    return result
