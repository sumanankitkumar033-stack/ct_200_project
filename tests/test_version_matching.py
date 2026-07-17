import os
from app.parser.hierarchy import parse_pdf_to_tree
from app.services.version_matcher import match_versions

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V1 = os.path.join(HERE, "data", "ct200_manual_v1.pdf")
V2 = os.path.join(HERE, "data", "ct200_manual_v2.pdf")


def _diff():
    tv1 = parse_pdf_to_tree(V1, "CT-200 Manual")
    tv2 = parse_pdf_to_tree(V2, "CT-200 Manual")
    return tv1, tv2, match_versions(tv1, tv2)


def test_added_section_detected_as_new():
    tv1, tv2, diff = _diff()
    v2_by_id = {n.id: n for n in tv2.walk()}
    new_headings = [v2_by_id[m.v2_node_id].heading for m in diff.matches if m.v1_node_id is None]
    assert any("Firmware Updates" in h for h in new_headings)


def test_removed_section_detected():
    tv1, tv2, diff = _diff()
    v1_by_id = {n.id: n for n in tv1.walk()}
    removed_headings = [v1_by_id[rid].heading for rid in diff.removed_v1_node_ids]
    assert any(h.strip() == "7.1 Common Issues" for h in removed_headings)


def test_renamed_heading_still_matches_via_numbering_path():
    # "9. Regulatory and Warranty Information" -> "9. Regulatory & Warranty Info"
    # numbering ("9") is unchanged, so path-based matching should catch this
    # even though the heading text itself changed.
    tv1, tv2, diff = _diff()
    v1_by_id = {n.id: n for n in tv1.walk()}
    v2_by_id = {n.id: n for n in tv2.walk()}
    reg_v2 = [n for n in tv2.walk() if n.heading.startswith("9. Regulatory")][0]
    m = [m for m in diff.matches if m.v2_node_id == reg_v2.id][0]
    assert m.v1_node_id is not None, "renamed section 9 must still match its v1 counterpart"
    assert v1_by_id[m.v1_node_id].heading.strip() == "9. Regulatory and Warranty Information"
    assert m.content_changed is True  # heading text differs even though body is identical


def test_unchanged_nodes_are_not_flagged_as_changed():
    tv1, tv2, diff = _diff()
    unchanged = [m for m in diff.matches if m.v1_node_id and not m.content_changed]
    assert len(unchanged) > 15, "most of the document should be recognized as unchanged"


def test_every_v2_node_gets_exactly_one_match_result():
    tv1, tv2, diff = _diff()
    v2_ids = {n.id for n in tv2.walk() if n.node_type != "root"}
    matched_ids = {m.v2_node_id for m in diff.matches}
    assert v2_ids == matched_ids
