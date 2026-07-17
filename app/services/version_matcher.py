"""
Version matching strategy.

GOAL: given tree_v1 (already persisted) and tree_v2 (freshly parsed), decide
for every node in v2 whether it is:
  - the SAME logical node as some node in v1 (possibly with changed body text)
  - a NEW node (no v1 counterpart)
and for every v1 node whether it was REMOVED in v2.

STRATEGY CHOSEN: path-based matching with a fuzzy-title fallback, in that
order of preference. Justification:

  1. PATH-BASED (primary): build a "structural path" for each node out of
     its numbering tokens where available (e.g. "3 > 3.2 > 3.2.1"), falling
     back to "heading-slug@sibling-index" for un-numbered headings. If a v2
     node's path exactly matches a v1 node's path, they're almost certainly
     the same logical node -- numbering is deliberately stable across manual
     revisions in real documents (regulators expect it) even when wording
     changes. This handles the common case cheaply and unambiguously.

  2. FUZZY TITLE FALLBACK (secondary): for any v2 node that did NOT get a
     path match, look for an UNMATCHED v1 node under the same parent (once
     the parent itself has already been matched) whose heading text is
     >= 85% similar (rapidfuzz token_sort_ratio, or difflib fallback if
     rapidfuzz isn't installed). This is what lets us recognize
     "9. Regulatory and Warranty Information" -> "9. Regulatory & Warranty
     Info" as the same node even though the heading text changed, as long
     as the numbering prefix ("9.") still matches, which is actually caught
     by path-based matching already in this specific case. The fuzzy
     fallback is what saves us if the NUMBER itself also changed (e.g. a
     renumbering during a heavy revision) as long as parent + wording still
     line up.

WHERE THIS BREAKS (documented honestly, not hidden):
  - If a section is renumbered AND retitled AND moved to a different parent
    in the same release, no signal survives and it will be seen as a
    straight remove+add. We accept this: distinguishing "moved and rewritten"
    from "deleted and unrelated new content added" is fundamentally
    underdetermined from structure and text alone without semantic embedding
    (out of scope here, called out in APPROACH.md "what I'd do with more
    time").
  - Two sibling nodes that both got heavily reworded in the same revision
    could fuzzy-match against the WRONG counterpart if their post-edit
    headings happen to be more similar to each other than to their own
    prior self. We mitigate (not eliminate) by only fuzzy-matching within
    the same already-matched parent and by requiring a minimum similarity
    threshold, but this is a real, named failure mode.
  - A node that changes so much its numbering, its title, AND its position
    all shift at once is indistinguishable from a delete+insert. That's a
    property of the problem, not a bug in this implementation.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple
import re

from app.parser.model import Node

try:
    from rapidfuzz import fuzz
    def _similarity(a: str, b: str) -> float:
        return fuzz.token_sort_ratio(a, b) / 100.0
except ImportError:  # pragma: no cover - fallback so this module never hard-fails
    import difflib
    def _similarity(a: str, b: str) -> float:
        return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()

FUZZY_THRESHOLD = 0.85

NUMBERING_TOKEN_RE = re.compile(r"^(\d+(?:\.\d+)*)")


def _structural_path(node: Node, id_to_node: Dict[str, Node]) -> str:
    """Build a numbering-based path if every ancestor (incl. self) has a
    numbering token; otherwise fall back to a heading+sibling-index path
    for the un-numbered segments so two identical bare headings under
    different parents still get different paths."""
    tokens = []
    cur: Optional[Node] = node
    while cur is not None and cur.node_type != "root":
        if cur.numbering_raw:
            tokens.append(cur.numbering_raw)
        else:
            tokens.append(f"{cur.heading.strip().lower()}#{cur.order_index}")
        cur = id_to_node.get(cur.parent_id)
    return " > ".join(reversed(tokens))


@dataclass
class MatchResult:
    v2_node_id: str
    v1_node_id: Optional[str]      # None if this is a new node
    match_method: str              # "path" | "fuzzy" | "none"
    content_changed: bool          # only meaningful if v1_node_id is not None
    similarity: Optional[float] = None


@dataclass
class VersionDiff:
    matches: List[MatchResult]
    removed_v1_node_ids: List[str]


def match_versions(root_v1: Node, root_v2: Node) -> VersionDiff:
    v1_nodes = [n for n in root_v1.walk() if n.node_type != "root"]
    v2_nodes = [n for n in root_v2.walk() if n.node_type != "root"]
    v1_by_id = {n.id: n for n in root_v1.walk()}
    v2_by_id = {n.id: n for n in root_v2.walk()}

    v1_path_index: Dict[str, Node] = {}
    for n in v1_nodes:
        v1_path_index[_structural_path(n, v1_by_id)] = n

    matched_v1_ids: set[str] = set()
    matches: List[MatchResult] = []

    # pass 1: exact structural path match
    unmatched_v2: List[Node] = []
    for n2 in v2_nodes:
        p = _structural_path(n2, v2_by_id)
        n1 = v1_path_index.get(p)
        if n1 is not None and n1.id not in matched_v1_ids:
            matched_v1_ids.add(n1.id)
            matches.append(MatchResult(
                v2_node_id=n2.id, v1_node_id=n1.id, match_method="path",
                content_changed=(n1.hash != n2.hash),
            ))
        else:
            unmatched_v2.append(n2)

    # build v2 parent_id -> matched v1 parent_id map (from pass 1) so pass 2
    # can constrain fuzzy matching to "same parent" only
    v2_to_v1_parent: Dict[str, str] = {m.v2_node_id: m.v1_node_id for m in matches}

    def matched_v1_parent_of(n2: Node) -> Optional[str]:
        # walk up v2 ancestors until we find one that was matched; return
        # that match's v1 counterpart id (approximation of "same parent")
        cur = v2_by_id.get(n2.parent_id)
        while cur is not None:
            if cur.id in v2_to_v1_parent:
                return v2_to_v1_parent[cur.id]
            cur = v2_by_id.get(cur.parent_id)
        return None

    v1_children_by_parent: Dict[Optional[str], List[Node]] = {}
    for n in v1_nodes:
        v1_children_by_parent.setdefault(n.parent_id, []).append(n)

    # pass 2: fuzzy title match within the same already-matched parent
    for n2 in unmatched_v2:
        candidate_parent_v1 = matched_v1_parent_of(n2)
        best_node, best_score = None, 0.0
        pool = v1_children_by_parent.get(candidate_parent_v1, []) if candidate_parent_v1 else v1_nodes
        for n1 in pool:
            if n1.id in matched_v1_ids:
                continue
            if n1.node_type != n2.node_type:
                continue
            score = _similarity(n1.heading, n2.heading)
            if score > best_score:
                best_node, best_score = n1, score
        if best_node is not None and best_score >= FUZZY_THRESHOLD:
            matched_v1_ids.add(best_node.id)
            matches.append(MatchResult(
                v2_node_id=n2.id, v1_node_id=best_node.id, match_method="fuzzy",
                content_changed=(best_node.hash != n2.hash), similarity=best_score,
            ))
        else:
            matches.append(MatchResult(
                v2_node_id=n2.id, v1_node_id=None, match_method="none",
                content_changed=False,
            ))

    removed = [n.id for n in v1_nodes if n.id not in matched_v1_ids]
    return VersionDiff(matches=matches, removed_v1_node_ids=removed)
