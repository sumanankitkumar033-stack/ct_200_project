"""
Unit tests targeting the specific structural irregularities baked into the
synthetic CT-200 manual (see scripts/generate_manual_v1.py for the full
list and scripts/generate_manual_v2.py for what changes between versions).

Run with:  pytest -q
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from app.parser.hierarchy import parse_pdf_to_tree

V1 = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "ct200_manual_v1.pdf")
V2 = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "ct200_manual_v2.pdf")


@pytest.fixture(scope="module")
def tree_v1():
    return parse_pdf_to_tree(V1, "CT-200 Manual")


@pytest.fixture(scope="module")
def tree_v2():
    return parse_pdf_to_tree(V2, "CT-200 Manual")


def find(tree, predicate):
    return [n for n in tree.walk() if predicate(n)]


# --- Irregularity 1: duplicate heading text under different parents ---------
def test_duplicate_heading_text_produces_distinct_nodes_with_correct_parents(tree_v1):
    cal_nodes = find(tree_v1, lambda n: n.heading.strip().endswith("Calibration"))
    assert len(cal_nodes) == 2, "expected exactly two 'Calibration' headings (Setup and Maintenance)"

    ids = {n.id for n in cal_nodes}
    assert len(ids) == 2, "duplicate heading text must not collapse into the same node id"

    parent_ids = {n.parent_id for n in cal_nodes}
    assert len(parent_ids) == 2, "the two Calibration nodes must have two DIFFERENT parents"

    # confirm parents are Setup (3.x) and Maintenance (5.x) respectively, not siblings of each other
    parents = {n.id: n for n in tree_v1.walk()}
    parent_headings = sorted(parents[pid].heading for pid in parent_ids)
    assert any("Setup" in h for h in parent_headings)
    assert any("Maintenance" in h for h in parent_headings)


# --- Irregularity 2: non-sequential / skipped top-level numbering -----------
def test_skipped_numbering_does_not_break_hierarchy_or_fabricate_nodes(tree_v1):
    top_level_numbers = [n.numbering_raw for n in tree_v1.children if n.level == 1]
    # "6" is intentionally absent from the source document (5 -> 7)
    assert "6" not in top_level_numbers
    assert not any(n.heading.strip() == "6" for n in tree_v1.walk()), "no phantom '6' node should be fabricated"

    troubleshooting = find(tree_v1, lambda n: n.heading.strip() == "7. Troubleshooting")
    assert len(troubleshooting) == 1
    assert troubleshooting[0].level == 1, "section 7 must still be parsed as a top-level node despite the gap"
    assert troubleshooting[0].parent_id == tree_v1.id, "section 7's parent must be the document root, not section 5"


# --- Irregularity 3: mixed top-level numbering conventions ------------------
def test_mixed_top_level_conventions_all_resolve_to_level_1(tree_v1):
    # "1. Overview" (numeric), "Section 2: Safety Information" (Section N: form),
    # and "3. Setup..." must all be recognized as siblings at level 1.
    overview = find(tree_v1, lambda n: n.heading.startswith("1. Overview"))[0]
    safety = find(tree_v1, lambda n: "Safety Information" in n.heading)[0]
    setup = find(tree_v1, lambda n: n.heading.startswith("3. Setup"))[0]
    assert overview.level == safety.level == setup.level == 1
    assert overview.parent_id == safety.parent_id == setup.parent_id


# --- Irregularity 4: font-identical caption vs. real heading ----------------
def test_figure_caption_is_not_classified_as_a_heading(tree_v1):
    # "Figure 1: ..." shares the exact same bold-oblique/11pt font as a real
    # h3 heading (e.g. "3.2.1 Fitting for Larger Arms"). It must be classified
    # as node_type "caption", not "section", and must NOT open a new stack
    # frame that subsequent real sections get mis-parented under.
    captions = find(tree_v1, lambda n: n.node_type == "caption" and n.heading.startswith("Figure 1"))
    assert len(captions) == 1
    assert captions[0].node_type == "caption"

    # the real numbered heading with the identical font must still be a "section"
    real_heading = find(tree_v1, lambda n: n.heading.strip() == "3.2.1 Fitting for Larger Arms")
    assert len(real_heading) == 1
    assert real_heading[0].node_type == "section"

    # and the section that follows the caption (3. Setup and Installation)
    # must be parented under the document root, not under the caption
    setup = find(tree_v1, lambda n: n.heading.startswith("3. Setup"))[0]
    assert setup.parent_id == tree_v1.id


def test_wrapped_caption_second_line_is_not_a_phantom_heading(tree_v1):
    # The Figure 1 caption wraps onto a second physical PDF line
    # ("instructions)."); that continuation must be merged into the caption
    # text, not parsed as its own heading node.
    phantom = find(tree_v1, lambda n: n.heading.strip().lower().startswith("instructions)"))
    assert phantom == [], "wrapped caption continuation must not become its own node"
    full_caption = find(tree_v1, lambda n: n.node_type == "caption" and "Figure 1" in n.heading)[0]
    assert "instructions" in full_caption.heading.lower() or "instructions" in full_caption.body_text.lower()


# --- Irregularity 5: table content must not leak into the heading stream ---
def test_table_header_row_does_not_leak_into_heading_stream(tree_v1):
    leaked = find(tree_v1, lambda n: n.node_type == "section" and "Code" in n.heading and "Meaning" in n.heading)
    assert leaked == [], "bold table header-row text must not be misread as a heading"
    tables = find(tree_v1, lambda n: n.node_type == "table")
    assert len(tables) == 1
    assert "E3" in tables[0].body_text and "E1" in tables[0].body_text


# --- Irregularity 6: paragraph split across a hard page break --------------
def test_content_split_across_page_break_stays_attached_to_its_section(tree_v1):
    reading_display = find(tree_v1, lambda n: n.heading.strip() == "4.2 Reading the Display")[0]
    assert "irregular heartbeat icon" in reading_display.body_text
    # the "(continued)" paragraph lives on the next PDF page but must still
    # be appended to 4.2's body text, not dropped or attached elsewhere
    assert "continued" in reading_display.body_text.lower()
    assert "three consecutive readings" in reading_display.body_text.lower()


# --- Version-matching sanity (see app/services/version_matcher.py) ---------
def test_v1_and_v2_trees_both_parse_without_error(tree_v1, tree_v2):
    assert sum(1 for _ in tree_v1.walk()) > 10
    assert sum(1 for _ in tree_v2.walk()) > 10
    # v2 removed 7.1 Common Issues entirely
    assert find(tree_v2, lambda n: n.heading.strip() == "7.1 Common Issues") == []
    assert find(tree_v1, lambda n: n.heading.strip() == "7.1 Common Issues") != []
    # v2 added 5.3 Firmware Updates
    assert find(tree_v2, lambda n: "Firmware Updates" in n.heading) != []
    assert find(tree_v1, lambda n: "Firmware Updates" in n.heading) == []
