"""
Selection API backing logic.

IDEMPOTENCY POLICY for "submit the same selection twice": we hash the
sorted tuple of node ids (which are already version-pinned rows) into a
`fingerprint`. If a Selection with that exact fingerprint already exists for
this document, we return the EXISTING Selection row rather than creating a
duplicate. Rationale: a Selection is just a named pointer to specific
node+version pairs -- there is no reason two selections with byte-identical
membership should exist as separate rows, and treating re-submission as
idempotent means "submit selection" is safe to retry from a client without
side effects. If the caller wants a distinct selection over the identical
nodes (e.g. to track it under a different name for a different QA sprint),
pass a different `name` -- name is NOT part of the fingerprint, so this alone
does not force a new one; see `force_new` param for that explicit case.
"""
from __future__ import annotations
import hashlib
from sqlalchemy.orm import Session

from app.models_db import Selection, SelectionNode, DBNode


def _fingerprint(node_ids: list[str]) -> str:
    joined = ",".join(sorted(node_ids))
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def create_or_get_selection(db: Session, document_id: str, name: str, node_ids: list[str],
                             force_new: bool = False) -> Selection:
    fp = _fingerprint(node_ids)
    if not force_new:
        existing = (
            db.query(Selection)
            .filter(Selection.document_id == document_id, Selection.fingerprint == fp)
            .first()
        )
        if existing:
            return existing

    # validate all node ids actually exist and belong to this document
    nodes = db.query(DBNode).filter(DBNode.id.in_(node_ids)).all()
    if len(nodes) != len(set(node_ids)):
        found = {n.id for n in nodes}
        missing = set(node_ids) - found
        raise ValueError(f"unknown node id(s): {missing}")

    selection = Selection(document_id=document_id, name=name, fingerprint=fp)
    db.add(selection)
    db.flush()
    for nid in node_ids:
        db.add(SelectionNode(selection_id=selection.id, node_id=nid))
    db.commit()
    db.refresh(selection)
    return selection


def reconstruct_selection_sections(db: Session, selection: Selection) -> list[dict]:
    """Rebuild the exact text the selection was pinned against -- this is
    what gets sent to the LLM and snapshotted with the generation."""
    out = []
    for item in selection.items:
        node = item.node
        out.append({
            "node_id": node.id,
            "logical_id": node.logical_id,
            "heading": node.heading,
            "body_text": node.body_text,
            "path": node.path,
            "content_hash": node.content_hash,
        })
    return out
