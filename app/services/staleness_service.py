"""
Staleness / impact detection.

A generation (set of QA test-case ideas) is created from a specific node's
text at a specific version. Later, that node's text may change in a new
version. This module answers: "did it change, and how much should the user
care?"

HONEST LIMITATION (asked for explicitly in the assignment):
A pure text diff cannot tell the difference between a stylistic edit and a
safety-critical one. "severe arrhythmia" -> "significant arrhythmia" and
"280 mmHg" -> "300 mmHg" are both a one-token change by word-count. We do NOT
claim to solve this with NLP. Instead we apply one cheap, explainable,
inspectable heuristic: if the set of numeric tokens differs between old and
new text, we escalate severity to HIGH regardless of how small the edit looks
by word count, because in a device manual numbers are disproportionately
likely to be clinically/safety load-bearing (thresholds, timings, dosages,
ranges). This is a heuristic, not a guarantee -- a non-numeric but clinically
critical wording change (e.g. "may" -> "must") would still only score
MEDIUM/LOW here. We say this plainly rather than pretend severity scoring is
solved.
"""
from __future__ import annotations
import difflib
import re
from dataclasses import dataclass
from typing import List

NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")


@dataclass
class DiffSummary:
    changed: bool
    severity: str                 # "none" | "low" | "medium" | "high"
    changed_numbers: List[str]    # numeric tokens present in one side but not the other
    word_change_ratio: float      # fraction of words touched (0.0 - 1.0)
    diff_lines: List[str]         # short unified-diff-style preview (old vs new)
    reason: str                   # human-readable one-liner for the API response


def _numbers(text: str) -> set:
    return set(NUMBER_RE.findall(text))


def diff_summary(old_heading: str, old_body: str, new_heading: str, new_body: str) -> DiffSummary:
    old_text = f"{old_heading}\n{old_body}".strip()
    new_text = f"{new_heading}\n{new_body}".strip()

    if old_text == new_text:
        return DiffSummary(changed=False, severity="none", changed_numbers=[],
                            word_change_ratio=0.0, diff_lines=[], reason="No change detected.")

    old_words = old_text.split()
    new_words = new_text.split()
    sm = difflib.SequenceMatcher(None, old_words, new_words)
    ratio = 1.0 - sm.ratio()  # SequenceMatcher.ratio() is similarity; invert for "change"

    old_nums, new_nums = _numbers(old_text), _numbers(new_text)
    changed_numbers = sorted(old_nums.symmetric_difference(new_nums))

    diff_lines = list(difflib.unified_diff(
        old_text.splitlines(), new_text.splitlines(), lineterm="", n=0,
        fromfile="previous_version", tofile="current_version",
    ))[:20]  # cap preview length

    if changed_numbers:
        severity = "high"
        reason = (f"Numeric value(s) changed ({', '.join(changed_numbers)}) -- treated as "
                  f"high severity regardless of overall edit size, since numbers in this "
                  f"document are disproportionately likely to be safety-relevant.")
    elif ratio >= 0.4:
        severity = "medium"
        reason = f"Substantial wording change ({ratio:.0%} of words touched)."
    else:
        severity = "low"
        reason = f"Minor wording change ({ratio:.0%} of words touched); no numeric values affected."

    return DiffSummary(changed=True, severity=severity, changed_numbers=changed_numbers,
                        word_change_ratio=round(ratio, 3), diff_lines=diff_lines, reason=reason)
