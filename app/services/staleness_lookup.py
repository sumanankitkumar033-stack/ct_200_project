from __future__ import annotations
from sqlalchemy.orm import Session

from app.models_db import Document, DocumentVersion, DBNode
from app.services.staleness_service import diff_summary


def get_latest_version(db: Session, document_id: str) -> DocumentVersion | None:
    return (
        db.query(DocumentVersion)
        .filter(DocumentVersion.document_id == document_id)
        .order_by(DocumentVersion.version_number.desc())
        .first()
    )


def node_staleness(db: Session, document_id: str, node_id: str) -> dict:
    """Given a node id from ANY version, report whether its logical
    successor in the latest version has changed (or disappeared)."""
    node = db.query(DBNode).filter(DBNode.id == node_id).one_or_none()
    if node is None:
        return {"found": False}

    latest_version = get_latest_version(db, document_id)
    latest_node = (
        db.query(DBNode)
        .filter(DBNode.version_id == latest_version.id, DBNode.logical_id == node.logical_id)
        .one_or_none()
    )

    if latest_node is None:
        return {
            "found": True,
            "node_id": node.id,
            "logical_id": node.logical_id,
            "is_latest_version": node.version_id == latest_version.id,
            "removed_in_latest": True,
            "changed": True,
            "severity": "high",
            "reason": "This section no longer exists in the latest ingested version of the document.",
        }

    if latest_node.id == node.id:
        return {
            "found": True,
            "node_id": node.id,
            "logical_id": node.logical_id,
            "is_latest_version": True,
            "removed_in_latest": False,
            "changed": False,
            "severity": "none",
            "reason": "This is already the latest version of this section.",
        }

    d = diff_summary(node.heading, node.body_text, latest_node.heading, latest_node.body_text)
    return {
        "found": True,
        "node_id": node.id,
        "logical_id": node.logical_id,
        "latest_node_id": latest_node.id,
        "is_latest_version": False,
        "removed_in_latest": False,
        "changed": d.changed,
        "severity": d.severity,
        "changed_numbers": d.changed_numbers,
        "word_change_ratio": d.word_change_ratio,
        "diff_preview": d.diff_lines,
        "reason": d.reason,
    }


SEVERITY_RANK = {"none": 0, "low": 1, "medium": 2, "high": 3}


def generation_staleness(db: Session, document_id: str, source_node_snapshot: list[dict]) -> dict:
    """For a stored generation, check every source node it was built from
    against the latest ingested version. Returns per-node detail plus a
    single overall_severity (the max across all source nodes) so a caller
    can show one badge without inspecting the whole list."""
    latest_version = get_latest_version(db, document_id)
    per_node = []
    for snap in source_node_snapshot:
        latest_node = (
            db.query(DBNode)
            .filter(DBNode.version_id == latest_version.id, DBNode.logical_id == snap["logical_id"])
            .one_or_none()
        )
        if latest_node is None:
            per_node.append({
                "logical_id": snap["logical_id"], "heading": snap["heading"],
                "removed_in_latest": True, "changed": True, "severity": "high",
                "reason": "Source section no longer exists in the latest version.",
            })
            continue
        if latest_node.content_hash == snap["content_hash"]:
            per_node.append({
                "logical_id": snap["logical_id"], "heading": snap["heading"],
                "removed_in_latest": False, "changed": False, "severity": "none",
                "reason": "Unchanged since this was generated.",
            })
            continue
        d = diff_summary(snap["heading"], snap["body_text"], latest_node.heading, latest_node.body_text)
        per_node.append({
            "logical_id": snap["logical_id"], "heading": snap["heading"],
            "removed_in_latest": False, "changed": True, "severity": d.severity,
            "changed_numbers": d.changed_numbers, "diff_preview": d.diff_lines, "reason": d.reason,
        })

    overall_severity = max(per_node, key=lambda p: SEVERITY_RANK[p["severity"]])["severity"] if per_node else "none"
    return {
        "overall_stale": overall_severity != "none",
        "overall_severity": overall_severity,
        "per_source_node": per_node,
    }
