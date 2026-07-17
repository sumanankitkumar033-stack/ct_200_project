from __future__ import annotations
import uuid
import datetime
from sqlalchemy import String, Integer, Text, Boolean, ForeignKey, DateTime, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class Document(Base):
    """A logical document (e.g. 'CT-200 Manual'). Has many versions."""
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=datetime.datetime.utcnow)

    versions: Mapped[list["DocumentVersion"]] = relationship(back_populates="document", order_by="DocumentVersion.version_number")


class DocumentVersion(Base):
    """One ingested revision of a Document. Nodes belong to exactly one version."""
    __tablename__ = "document_versions"
    __table_args__ = (UniqueConstraint("document_id", "version_number", name="uq_doc_version"),)

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    source_filename: Mapped[str] = mapped_column(String, nullable=False)
    ingested_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=datetime.datetime.utcnow)

    document: Mapped["Document"] = relationship(back_populates="versions")
    nodes: Mapped[list["DBNode"]] = relationship(back_populates="version", cascade="all, delete-orphan")


class DBNode(Base):
    """A single tree node belonging to exactly one DocumentVersion.

    `logical_id` is the cross-version identity: when the version matcher
    decides a v2 node is "the same" as a v1 node, the v2 row is created with
    logical_id = the v1 row's logical_id (not a fresh uuid). An unmatched
    ("new") node gets a fresh logical_id = its own id. This is what lets
    "give me this node across all versions" or "is this node's content the
    latest" queries work with a simple WHERE logical_id = ? without needing
    a separate mapping table.
    """
    __tablename__ = "nodes"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    logical_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("document_versions.id"), nullable=False, index=True)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("nodes.id"), nullable=True, index=True)

    level: Mapped[int] = mapped_column(Integer, default=0)
    heading: Mapped[str] = mapped_column(Text, default="")
    node_type: Mapped[str] = mapped_column(String, default="section")  # root|section|table|caption
    order_index: Mapped[int] = mapped_column(Integer, default=0)
    body_text: Mapped[str] = mapped_column(Text, default="")
    path: Mapped[str] = mapped_column(Text, default="")
    page_start: Mapped[int] = mapped_column(Integer, default=0)
    numbering_raw: Mapped[str | None] = mapped_column(String, nullable=True)
    content_hash: Mapped[str] = mapped_column(String, index=True)

    version: Mapped["DocumentVersion"] = relationship(back_populates="nodes")
    children: Mapped[list["DBNode"]] = relationship(
        "DBNode", back_populates="parent", cascade="all, delete-orphan",
    )
    parent: Mapped["DBNode | None"] = relationship("DBNode", remote_side=[id], back_populates="children")


class Selection(Base):
    """A named, version-pinned set of nodes submitted for QA-idea generation."""
    __tablename__ = "selections"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String, nullable=False)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String, index=True)  # sha256(sorted node ids) -- idempotency key
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=datetime.datetime.utcnow)

    items: Mapped[list["SelectionNode"]] = relationship(back_populates="selection", cascade="all, delete-orphan")


class SelectionNode(Base):
    """One (selection, node) pairing. node_id is a specific DBNode.id, which
    already belongs to exactly one DocumentVersion -- this IS the version pin."""
    __tablename__ = "selection_nodes"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    selection_id: Mapped[str] = mapped_column(ForeignKey("selections.id"), nullable=False)
    node_id: Mapped[str] = mapped_column(ForeignKey("nodes.id"), nullable=False)

    selection: Mapped["Selection"] = relationship(back_populates="items")
    node: Mapped["DBNode"] = relationship()
