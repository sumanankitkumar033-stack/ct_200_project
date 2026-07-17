r"""
PDF -> hierarchy parser for the CT-200 manual family.

Design (see APPROACH.md for the full narrative):

1. LINE EXTRACTION
   pdfplumber gives per-word bounding boxes + font size/name. We group words
   into visual lines by (page, rounded 'top'), independent of page
   boundaries -- i.e. a line is a line, a page break is not treated as a
   structural signal at all. This is what lets irregularity #6 (a paragraph
   split across a PageBreak) "just work": the parser never asked "are we on
   the same page" in the first place, so there's nothing to get wrong.

2. HEADING CLASSIFICATION
   A line is a *heading candidate* if its dominant font is bold-ish AND its
   size is >= the smallest observed heading-like size in the doc (computed
   per-document, not hardcoded -- see `_discover_heading_sizes`). This
   deliberately does NOT hardcode "16pt = h1" because a real regulated
   manual won't necessarily use the same point sizes we chose for our
   synthetic one.

   A heading candidate is then reclassified as NOT a heading (i.e. a
   caption) if it matches a caption-like textual pattern (`^(Figure|Table)\s+\d+\s*:`).
   This exists because irregularity #4 gives captions the EXACT SAME font
   (Bold-Oblique, same size) as a real h3 heading -- font alone cannot
   distinguish them, so we fall back to a text-pattern rule. This is a real,
   named limitation: a caption that doesn't start with "Figure N:"/"Table N:"
   would slip through as a heading. We accept that risk explicitly rather
   than silently guessing, and flag it in the approach doc.

3. LEVEL ASSIGNMENT
   - If the line starts with a numeric prefix ("1.", "3.2.1", "1)"), the
     heading's level is the number of dot-separated numeric segments. This
     is robust to skipped/non-sequential numbers (5 -> 7, no 6) because we
     never check that numbers are contiguous -- only how many segments deep
     the prefix is.
   - If the line matches "Section N:" (a different top-level convention
     used inconsistently in this doc), it is forced to level 1.
   - Otherwise (a bare heading with no numbering at all, e.g. "Battery
     Replacement") the level is derived from a per-document font-size rank
     table built by `_discover_heading_sizes`.
   - If numbering-derived level and font-size-derived level disagree by
     more than 1, we do NOT silently pick one -- we record a
     `level_conflict` flag on the node so it surfaces in validation instead
     of quietly mis-parenting content.

4. TREE ASSEMBLY
   A stack of currently-open (level, node) pairs. On a new heading of level
   L: pop the stack while its top level >= L, attach the new node as a
   child of whatever remains on top of the stack (or the synthetic root),
   push (L, node). Duplicate heading text (e.g. "Calibration" appearing
   under both Setup and Maintenance) is a complete non-issue for this
   structure because node identity is a UUID assigned at creation time,
   never derived from heading text.

5. TABLES
   pdfplumber's `page.extract_tables()` results are attached as `table`-type
   child nodes of whatever section is currently open when the table's
   vertical position is reached, serialized as a markdown-ish grid so they
   survive round-tripping through plain text fields.
"""
from __future__ import annotations
import re
from collections import Counter
from dataclasses import dataclass
from typing import List, Optional

import pdfplumber

from app.parser.model import Node

NUMBERED_HEADING_RE = re.compile(r"^(\d+(?:\.\d+)*)[\.\)]?\s+(\S.*)$")
SECTION_COLON_RE = re.compile(r"^Section\s+(\d+)\s*:\s*(\S.*)$", re.IGNORECASE)
CAPTION_RE = re.compile(r"^(Figure|Table)\s+\d+\s*:", re.IGNORECASE)
BULLET_CHAR_RE = re.compile(r"^\(cid:\d+\)$")


@dataclass
class Line:
    page: int
    top: float
    x0: float
    text: str
    size: float
    fontname: str

    @property
    def is_bold(self) -> bool:
        return "Bold" in self.fontname

    @property
    def is_oblique(self) -> bool:
        return "Oblique" in self.fontname or "Italic" in self.fontname


def _extract_lines(pdf: "pdfplumber.PDF") -> List[Line]:
    lines: List[Line] = []
    for pno, page in enumerate(pdf.pages):
        table_bboxes = [t.bbox for t in page.find_tables()]

        def in_table(w) -> bool:
            cx, cy = (w["x0"] + w["x1"]) / 2, (w["top"] + w["bottom"]) / 2
            for (x0, top, x1, bottom) in table_bboxes:
                if x0 <= cx <= x1 and top <= cy <= bottom:
                    return True
            return False

        words = page.extract_words(extra_attrs=["size", "fontname"], use_text_flow=False)
        words = [w for w in words if not in_table(w)]
        # group words into visual lines: same page + top within 2pt tolerance
        buckets: List[List[dict]] = []
        for w in words:
            placed = False
            for b in buckets:
                if abs(b[-1]["top"] - w["top"]) <= 2.0:
                    b.append(w)
                    placed = True
                    break
            if not placed:
                buckets.append([w])
        for b in buckets:
            b_sorted = sorted(b, key=lambda w: w["x0"])
            # drop bullet glyph tokens (reportlab bullets extract as (cid:127) etc.)
            tokens = [w["text"] for w in b_sorted if not BULLET_CHAR_RE.match(w["text"])]
            if not tokens:
                continue
            text = " ".join(tokens).strip()
            if not text:
                continue
            sizes = Counter(round(w["size"], 1) for w in b_sorted)
            fonts = Counter(w["fontname"] for w in b_sorted)
            dom_size = sizes.most_common(1)[0][0]
            dom_font = fonts.most_common(1)[0][0]
            lines.append(Line(page=pno, top=b_sorted[0]["top"], x0=b_sorted[0]["x0"],
                               text=text, size=dom_size, fontname=dom_font))
    # stable reading order: page, then top
    lines.sort(key=lambda l: (l.page, l.top))
    return lines


def _discover_heading_sizes(lines: List[Line]) -> List[float]:
    """Rank distinct bold-ish font sizes, largest first. This is the
    document's own font hierarchy, discovered rather than assumed."""
    sizes = sorted({l.size for l in lines if l.is_bold}, reverse=True)
    return sizes


def _is_heading_candidate(line: Line, heading_sizes: List[float]) -> bool:
    if not line.is_bold:
        return False
    if line.size not in heading_sizes:
        return False
    if CAPTION_RE.match(line.text):
        return False
    return True


def _classify_level(line: Line, heading_sizes: List[float]) -> tuple[int, Optional[str], bool]:
    """Returns (level, numbering_raw, level_conflict)."""
    numbering_level = None
    m = NUMBERED_HEADING_RE.match(line.text)
    if m:
        numbering_level = m.group(1).count(".") + 1
        numbering_raw = m.group(1)
    else:
        m2 = SECTION_COLON_RE.match(line.text)
        if m2:
            numbering_level = 1
            numbering_raw = f"Section {m2.group(1)}"
        else:
            numbering_raw = None

    font_level = heading_sizes.index(line.size) + 1 if line.size in heading_sizes else None

    if numbering_level is not None and font_level is not None:
        conflict = abs(numbering_level - font_level) > 1
        return numbering_level, numbering_raw, conflict
    if numbering_level is not None:
        return numbering_level, numbering_raw, False
    if font_level is not None:
        return font_level, numbering_raw, False
    return 1, numbering_raw, False


def _serialize_table(table_rows: List[List[Optional[str]]]) -> str:
    lines_out = []
    for row in table_rows:
        cells = [(c or "").strip().replace("\n", " ") for c in row]
        lines_out.append(" | ".join(cells))
    return "\n".join(lines_out)


def _merge_wrapped_heading_lines(lines: List[Line], heading_sizes: List[float]) -> List[Line]:
    """A heading or caption that wraps onto a second physical line (same
    font+size, no intervening body text) would otherwise be seen as two
    separate heading candidates -- e.g. a two-line Figure caption whose
    second line has no "Figure N:" prefix, which is otherwise indistinguishable
    from a genuine new heading. We merge a candidate line into the previous
    one when they share the exact same (size, fontname) AND the candidate
    line does not itself look like the START of a fresh heading (no numeric
    prefix, no "Section N:", no "Figure/Table N:"). This is a heuristic, not
    a guarantee: two genuinely separate same-styled headings placed with zero
    body text between them would be wrongly merged. That case does not occur
    in this document; it is called out as a known limitation in APPROACH.md.
    """
    if not lines:
        return lines
    merged: List[Line] = [lines[0]]
    for ln in lines[1:]:
        prev = merged[-1]
        prev_is_heading = _is_heading_candidate(prev, heading_sizes) or CAPTION_RE.match(prev.text)
        same_style = (ln.size == prev.size and ln.fontname == prev.fontname)
        looks_like_new_heading_start = bool(
            NUMBERED_HEADING_RE.match(ln.text) or SECTION_COLON_RE.match(ln.text) or CAPTION_RE.match(ln.text)
        )
        if prev_is_heading and same_style and not looks_like_new_heading_start and ln.page == prev.page:
            prev.text = f"{prev.text} {ln.text}"
        else:
            merged.append(ln)
    return merged



def parse_pdf_to_tree(pdf_path: str, doc_title: str = "Document") -> Node:
    root = Node(parent_id=None, level=0, heading=doc_title, node_type="root", path=doc_title)

    with pdfplumber.open(pdf_path) as pdf:
        lines = _extract_lines(pdf)
        heading_sizes = _discover_heading_sizes(lines)
        lines = _merge_wrapped_heading_lines(lines, heading_sizes)

        # collect tables per page with an approximate top position so we can
        # splice them into reading order alongside text lines
        table_entries = []
        for pno, page in enumerate(pdf.pages):
            for tbl in page.find_tables():
                rows = tbl.extract()
                top = tbl.bbox[1]
                table_entries.append((pno, top, rows))

    stack: List[Node] = [root]  # stack[i].level < stack[i+1].level always holds
    order_counters = {}  # parent_id -> next order_index

    def next_order(parent_id):
        order_counters.setdefault(parent_id, 0)
        v = order_counters[parent_id]
        order_counters[parent_id] += 1
        return v

    def attach(node: Node, level: int):
        while len(stack) > 1 and stack[-1].level >= level:
            stack.pop()
        parent = stack[-1]
        node.parent_id = parent.id
        node.order_index = next_order(parent.id)
        node.path = f"{parent.path} > {node.heading}" if parent.node_type != "root" else node.heading
        parent.children.append(node)
        stack.append(node)

    current_body_lines: List[str] = []
    current_target: Optional[Node] = None

    def flush_body():
        if current_target is not None and current_body_lines:
            text = "\n".join(current_body_lines).strip()
            if text:
                current_target.body_text = (
                    (current_target.body_text + "\n" + text) if current_target.body_text else text
                )
        current_body_lines.clear()

    # merge tables into line stream by (page, top) ordering
    table_iter = sorted(table_entries, key=lambda t: (t[0], t[1]))
    ti = 0

    for line in lines:
        # splice any tables that occur before this line
        while ti < len(table_iter) and (table_iter[ti][0], table_iter[ti][1]) < (line.page, line.top):
            pno, top, rows = table_iter[ti]
            flush_body()
            tnode = Node(level=stack[-1].level + 1, heading=f"[table @ p{pno+1}]",
                          node_type="table", body_text=_serialize_table(rows), page_start=pno)
            attach(tnode, tnode.level)
            stack.pop()  # tables never have children; don't leave them open
            current_target = stack[-1]
            ti += 1

        if _is_heading_candidate(line, heading_sizes):
            flush_body()
            level, numbering_raw, conflict = _classify_level(line, heading_sizes)
            node = Node(level=level, heading=line.text, node_type="section",
                        page_start=line.page, numbering_raw=numbering_raw)
            node.level_conflict = conflict  # dynamic attr, surfaced via to_flat_dict override below
            attach(node, level)
            current_target = node
        elif CAPTION_RE.match(line.text) or (line.is_oblique and line.is_bold and CAPTION_RE.match(line.text)):
            flush_body()
            cnode = Node(level=stack[-1].level + 1, heading=line.text[:60], node_type="caption",
                         body_text=line.text, page_start=line.page)
            attach(cnode, cnode.level)
            stack.pop()
            current_target = stack[-1]
        else:
            if current_target is None:
                current_target = root
            current_body_lines.append(line.text)

    # remaining tables after the last line
    while ti < len(table_iter):
        pno, top, rows = table_iter[ti]
        flush_body()
        tnode = Node(level=stack[-1].level + 1, heading=f"[table @ p{pno+1}]",
                      node_type="table", body_text=_serialize_table(rows), page_start=pno)
        attach(tnode, tnode.level)
        stack.pop()
        current_target = stack[-1]
        ti += 1

    flush_body()
    return root
