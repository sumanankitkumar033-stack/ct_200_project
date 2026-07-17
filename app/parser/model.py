"""
Plain-dataclass representation of a parsed document tree. Deliberately kept
independent of SQLAlchemy so the parser can be unit-tested with zero DB/ORM
dependency (see tests/test_parser_irregularities.py).
"""
from __future__ import annotations
import hashlib
import uuid
from dataclasses import dataclass, field, asdict
from typing import Optional, List


def content_hash(heading: str, body_text: str) -> str:
    """Hash of a node's OWN text (heading + body), not its children.
    Used for staleness detection: if this hash differs between v1 and v2
    for the "same" logical node, that node's content changed."""
    normalized = (heading.strip() + "\n" + body_text.strip()).lower()
    # collapse whitespace so pure re-wrapping/line-break differences from the
    # PDF layout engine don't register as false-positive changes
    normalized = " ".join(normalized.split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


@dataclass
class Node:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    parent_id: Optional[str] = None
    level: int = 0
    heading: str = ""
    node_type: str = "section"          # "root" | "section" | "table" | "caption"
    order_index: int = 0                 # sibling order, for stable re-rendering
    body_text: str = ""
    path: str = ""                       # human-readable breadcrumb e.g. "3 > 3.2 > 3.2.1"
    page_start: int = 0
    numbering_raw: Optional[str] = None  # the literal numbering token found, e.g. "3.2.1" or None
    level_conflict: bool = False         # True if numbering-derived and font-derived levels disagreed
    children: List["Node"] = field(default_factory=list)

    @property
    def hash(self) -> str:
        return content_hash(self.heading, self.body_text)

    def to_flat_dict(self) -> dict:
        d = asdict(self)
        d.pop("children")
        d["content_hash"] = self.hash
        return d

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()
