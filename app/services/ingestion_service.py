from __future__ import annotations
from typing import Optional
from sqlalchemy.orm import Session

from app.parser.hierarchy import parse_pdf_to_tree
from app.parser.model import Node
from app.services.version_matcher import match_versions
from app.models_db import Document, DocumentVersion, DBNode


def _persist_tree(db: Session, version: DocumentVersion, root: Node, logical_id_by_node_id: dict[str, str]) -> None:
    """Insert every non-root Node into `nodes`, using the precomputed
    logical_id mapping (node.id -> logical_id)."""
    for n in root.walk():
        if n.node_type == "root":
            continue
        db.add(DBNode(
            id=n.id,
            logical_id=logical_id_by_node_id[n.id],
            version_id=version.id,
            parent_id=None if n.parent_id is None or n.parent_id == root.id else n.parent_id,
            level=n.level,
            heading=n.heading,
            node_type=n.node_type,
            order_index=n.order_index,
            body_text=n.body_text,
            path=n.path,
            page_start=n.page_start,
            numbering_raw=n.numbering_raw,
            content_hash=n.hash,
        ))


def ingest_document(db: Session, document_name: str, pdf_path: str, source_filename: str) -> DocumentVersion:
    """Ingest a PDF as either version 1 of a new Document, or the next
    version of an existing Document (matched by name). This is the single
    entry point used by both the v1 initial ingest and the v2 re-ingest --
    version matching only kicks in when a prior version actually exists."""
    document = db.query(Document).filter(Document.name == document_name).one_or_none()
    if document is None:
        document = Document(name=document_name)
        db.add(document)
        db.flush()

    prev_version: Optional[DocumentVersion] = (
        db.query(DocumentVersion)
        .filter(DocumentVersion.document_id == document.id)
        .order_by(DocumentVersion.version_number.desc())
        .first()
    )
    next_version_number = 1 if prev_version is None else prev_version.version_number + 1

    root = parse_pdf_to_tree(pdf_path, doc_title=document_name)

    version = DocumentVersion(
        document_id=document.id,
        version_number=next_version_number,
        source_filename=source_filename,
    )
    db.add(version)
    db.flush()

    if prev_version is None:
        # first version: every node is its own new logical entity
        logical_id_by_node_id = {n.id: n.id for n in root.walk() if n.node_type != "root"}
    else:
        prev_root = _rebuild_tree_from_db(db, prev_version.id)
        diff = match_versions(prev_root, root)
        v1_logical_by_id = {
            row.id: row.logical_id
            for row in db.query(DBNode).filter(DBNode.version_id == prev_version.id).all()
        }
        logical_id_by_node_id = {}
        for m in diff.matches:
            if m.v1_node_id is not None:
                logical_id_by_node_id[m.v2_node_id] = v1_logical_by_id[m.v1_node_id]
            else:
                logical_id_by_node_id[m.v2_node_id] = m.v2_node_id  # brand new logical node

    _persist_tree(db, version, root, logical_id_by_node_id)
    db.commit()
    db.refresh(version)
    return version


def _rebuild_tree_from_db(db: Session, version_id: str) -> Node:
    """Reconstruct an in-memory Node tree from a previously-persisted
    version, so the version matcher (which operates on Node objects) can
    compare it against the freshly parsed new version without re-parsing
    the original PDF."""
    rows = db.query(DBNode).filter(DBNode.version_id == version_id).order_by(DBNode.order_index).all()
    by_id: dict[str, Node] = {}
    root = Node(id="__root__", node_type="root", heading="root")
    by_id[root.id] = root

    # first pass: create Node objects
    for r in rows:
        n = Node(
            id=r.id, parent_id=r.parent_id, level=r.level, heading=r.heading,
            node_type=r.node_type, order_index=r.order_index, body_text=r.body_text,
            path=r.path, page_start=r.page_start, numbering_raw=r.numbering_raw,
        )
        by_id[r.id] = n

    # second pass: wire up children (top-level rows have parent_id None -> attach to synthetic root)
    for r in rows:
        n = by_id[r.id]
        parent = by_id.get(r.parent_id) if r.parent_id else root
        if parent is None:
            parent = root
        parent.children.append(n)
        if parent is root:
            n.parent_id = root.id

    return root
