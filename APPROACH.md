# Approach Document -- CT-200 QA Traceability API

## 0. Honesty about the input data

No actual CT-200 manual PDF was present in the assignment files I was given
-- only the assignment brief text. Building a parser against nothing and
declaring it correct would be exactly the "clean-looking but incorrect"
failure mode the brief warns against, so I built a synthetic-but-realistic
manual (`scripts/generate_manual_v1.py`, `v2.py`) with a documented, specific
list of structural irregularities, and validated the parser against that.
Every irregularity listed below is real and was actually hit and fixed
during development, not invented after the fact for the writeup -- section
3 ("what my initial implementation failed to handle") is a factual account
of bugs I found and fixed in this exact codebase, not a hypothetical. If the
real CT-200 files are substituted into `data/`, the parser's font-hierarchy
discovery is designed to run unmodified (see section 2), but I can't claim
certainty about irregularities I haven't seen.

## 1. OCR / document parsing approach

**pdfplumber**, operating on word-level bounding boxes + font
size/fontname, not a general OCR engine. The CT-200 manual (real or
synthetic) is a text-layer PDF, not a scanned image, so OCR in the
Tesseract sense isn't actually the bottleneck -- the hard part is
*structure* recovery from layout, which is what pdfplumber's word/table
extraction gives direct access to. If the real manual turns out to be a
scanned/rasterized PDF with no text layer, the front-end would need an OCR
pass (e.g. Tesseract or a VLM) before the same hierarchy-reconstruction
logic could run on the resulting text+bbox stream; I did not build that
because I had no evidence it was needed, and building it speculatively
would have cost time better spent making the hierarchy logic itself
correct. This is a real gap if the actual input differs from what I assumed
-- flagged here rather than silently hoped away.

I did not use PyMuPDF/fitz (not available in my dev sandbox, and pdfplumber
covers everything actually needed: font metadata, word bboxes, and its own
table-region detector `find_tables()`).

## 2. Hierarchy reconstruction strategy

Full design rationale is in the module docstring of
`app/parser/hierarchy.py` -- summarized here:

1. **Line extraction**: words grouped into visual lines by page + top
   coordinate (2pt tolerance), independent of page boundaries. A line is a
   line; a page break is not a structural signal, which is what makes
   irregularity #6 (paragraph split by a `PageBreak`) a non-issue -- there
   was never a check for "same page" to get wrong in the first place.

2. **Heading candidacy**: bold-ish font + font size that's part of the
   document's *own* discovered set of bold sizes (`_discover_heading_sizes`
   ranks distinct bold sizes found in the actual document, largest first --
   nothing is hardcoded to "16pt = h1"). This is what lets the parser run,
   unmodified, against a real manual using different point sizes than my
   synthetic one.

3. **Heading vs. caption disambiguation**: a caption ("Figure 1: ...") is
   given the *exact same* bold-oblique font/size as a real h3 heading in my
   synthetic doc specifically to test this -- font alone cannot
   distinguish them. Disambiguated via a text pattern
   (`^(Figure|Table)\s+\d+\s*:`). Named limitation: a caption not
   prefixed this way would slip through as a heading; I accept this rather
   than build a brittle secondary heuristic (e.g. "short line near a
   table") that would just move the false-negative rate rather than
   removing it.

4. **Level assignment**: numeric prefixes ("1.", "3.2.1") set level = dot
   count + 1, which is robust to *non-sequential* numbers (5 -> 7, no 6)
   because depth is checked, never contiguity. A different top-level
   convention ("Section 2: Safety Information") is force-mapped to level 1
   via a separate regex. Un-numbered bare headings ("Battery Replacement")
   fall back to the document's own font-size rank. When both a numbering
   signal and a font-size signal exist and disagree by more than one level,
   the node is flagged `level_conflict=True` rather than silently picking
   one -- this surfaces in the node data for a human/validation script to
   review, instead of guessing.

5. **Tree assembly**: a level-ordered stack (pop while top >= new level,
   attach to whatever remains, push). Node identity is a UUID assigned at
   creation, **never derived from heading text** -- this is what makes
   duplicate heading titles ("Calibration" under both Setup and
   Maintenance) a complete non-issue: they're just two different objects
   that happen to render the same string.

6. **Tables**: `page.find_tables()` regions are (a) extracted as
   `table`-type child nodes with markdown-ish serialized content, and (b)
   their word-level content is *excluded* from the heading/body line
   stream entirely (see bug #2 below) so a bold table header row can't be
   misread as a section heading and can't be double-counted as body text.

## 3. What my initial implementation failed to handle (found + fixed)

These were real failures, caught by running the parser against the
synthetic PDF and manually inspecting the printed tree (`print(tree)`-style
walk, not a validation script for this stage -- see section 4 for why that
was the right call here):

- **Bug 1 -- wrapped captions/headings became phantom nodes.** The Figure 1
  caption wraps onto a second physical PDF line ("...for fitting
  instructions)."), and that continuation line, sharing the exact
  bold-oblique font of a real heading, was independently evaluated as its
  own heading candidate -- producing a phantom node with heading text
  "instructions)." floating at the wrong level. **Fix**: a merge pass
  (`_merge_wrapped_heading_lines`) that folds a heading/caption-candidate
  line into the immediately preceding one when they share identical
  (size, fontname) and the continuation does *not* itself look like the
  start of a fresh heading (no numeric prefix, no "Section N:", no
  "Figure/Table N:"). Named limitation: two genuinely separate headings of
  identical style placed back-to-back with zero body text between them
  would be wrongly merged by this heuristic. That case doesn't occur in
  this document; a production version might additionally check for a
  minimum vertical gap between the two lines as a second signal.

- **Bug 2 -- table cell text leaked into the heading stream.** The error
  table's bold header row ("Code / Meaning / User Action", rendered at 9pt
  bold by the table style) was picked up by the general word-extraction
  pass *in addition to* `find_tables()` correctly extracting the table
  itself -- so the header row appeared a second time as a bogus top-level
  section heading, because 9pt-bold happened to be a font size the
  discovery step hadn't seen anywhere else and therefore treated as a new,
  valid heading rank. **Fix**: any word whose bounding-box center falls
  inside a detected table's bbox is excluded from the line-extraction pass
  entirely, so table content is represented exactly once, via the table
  node.

- **Bug 3 (cosmetic, not fixed) -- the title page's title and subtitle
  ("CardioTrack CT-200" / "Home Blood Pressure Monitor -- User & Service
  Manual") get parsed as two ordinary heading nodes** (level 1 and 2
  respectively) since they're large and bold with no numbering, rather than
  being recognized as document metadata. I left this as-is: it's harmless
  (nothing gets mis-parented under them, since "1. Overview" immediately
  pops the stack back to root), and a special-case "page-1-is-metadata"
  rule felt like exactly the kind of speculative, untested heuristic I
  wanted to avoid adding without a second real example to validate it
  against.

## 4. How I identified these failures

Manual inspection of a full printed tree walk (heading, level, node_type,
numbering, conflict flag) run against the actual synthetic PDF, cross-read
against the generator script (since I know exactly what structure *should*
come out, having authored the source). This was the right tool for this
stage specifically because the synthetic document's ground truth was known
exactly -- a validation script encoding the same ground truth is what the
unit tests in `tests/test_parser_irregularities.py` became once the bugs
above were fixed, so the *debugging* step (find the bug) was manual
inspection, and the *regression-prevention* step (keep it fixed) is now
codified as pytest assertions (duplicate-heading distinct-ids, no
phantom-6 node, caption-not-a-heading, wrapped-caption-not-a-phantom-node,
table-header-not-leaked, page-break-content-still-attached -- six targeted
tests, exceeding the "at least 3" requirement).

## 5. Version-matching strategy (and where it breaks)

**Path-based matching (primary) + fuzzy title-match fallback (secondary),
constrained to the same already-matched parent.** Full rationale and code
comments in `app/services/version_matcher.py`; summary:

- Build a "structural path" per node from numbering tokens where available
  (e.g. `"9"` for a top-level numbered section), falling back to
  `heading-text#sibling-index` for un-numbered nodes. An exact path match
  between v1 and v2 is treated as "same logical node" -- this is cheap,
  explainable, and correctly handles a heading being *reworded* while its
  numbering stays put (verified: "9. Regulatory and Warranty Information"
  -> "9. Regulatory & Warranty Info" matches via path, then gets flagged
  `content_changed=True` because the hash naturally differs).
- For anything left unmatched after the path pass, fall back to fuzzy
  title similarity (rapidfuzz `token_sort_ratio`, or `difflib` if
  rapidfuzz isn't installed), but **only against unmatched v1 siblings
  under the already-matched parent** -- this exists specifically to avoid
  a renamed/renumbered node accidentally fuzzy-matching some unrelated
  node elsewhere in the document that happens to have similar wording.

**Where it breaks, named explicitly, not hidden:**
- A node that is simultaneously renumbered, retitled, *and* moved to a
  different parent in one revision loses every signal this strategy uses
  and will show up as a plain remove+add. Distinguishing "moved and
  heavily rewritten" from "deleted, unrelated new content added elsewhere"
  is genuinely underdetermined by structure+text alone; solving it would
  need semantic embeddings of body text, which I scoped out as genuinely
  out-of-scope-for-this-assignment rather than skipped for lack of time.
- Two sibling nodes both heavily reworded in the same revision could, in
  principle, fuzzy-match against each other's wrong counterpart if their
  post-edit titles happen to be more similar to each other than to their
  own prior selves. The same-parent constraint reduces but does not
  eliminate this.
- Verified against the synthetic data (`tests/test_version_matching.py`):
  added-section detection, removed-section detection, renamed-but-same-body
  detection via path (not fuzzy -- fuzzy match count is 0 in this dataset,
  since numbering-based path matching was sufficient for every case I
  built), and confirming every v2 node receives exactly one match result
  (no node silently dropped from the diff).

## 6. LLM prompt design + structured-output / retry strategy

Prompt: `app/llm/prompts.py`. Asks for a bare JSON array (no markdown
fences, no wrapper object) of 3-5 objects with exactly four keys (`title`,
`steps`, `expected_result`, `rationale`), built from the reconstructed text
of every node in a selection.

**Malformed-output policy** (`app/services/generation_service.py`):
1. Call the model.
2. Strip ```json fences defensively, `json.loads`, then validate: is-a-list,
   3-5 items, exactly the required keys per item (no missing, no extras),
   `steps` non-empty list, all string fields non-empty.
3. On *any* parse or validation failure: **one** repair attempt -- send the
   bad output plus the specific error back to the model and ask it to fix
   it to match the schema.
4. If the repair attempt also fails: **do not fabricate a fallback result
   and do not return the malformed data as if it were valid.** Persist the
   attempt (both raw responses) with `status="failed"` so it's inspectable,
   and raise a typed error that the API layer turns into an HTTP 502
   carrying the `generation_id` -- a human can `GET /generations/{id}` and
   see exactly what the model returned and why it didn't validate. A
   network/HTTP failure (no response at all) skips straight to this
   failure path without a repair attempt, since there's nothing to repair.

I chose exactly one repair attempt, not an open-ended retry loop, on
purpose: for a QA tool feeding a regulated-device workflow, a bounded,
visible failure that a human then looks at is more trustworthy than a
system that quietly keeps trying until something parses -- the latter can
end up accepting a technically-valid-schema response that is still
low-quality because the retry pressure optimized for "parses" not "is
right."

## 7. Decision log (required)

**What's the one part of this system most likely to silently give wrong
results without erroring?**
The fuzzy-match fallback in the version matcher. A path-based match either
hits or it doesn't -- there's no partial-credit ambiguity. But a fuzzy
match above the 0.85 threshold *will* confidently declare two nodes "the
same logical section" even when that's a coincidence of wording rather
than genuine identity, and nothing in the system currently surfaces "this
was a fuzzy match, maybe double-check it" to an API consumer -- the
`match_method` field exists internally but isn't yet exposed on the
staleness API responses. I'd catch it by (a) exposing `match_method` and
`similarity` on the staleness endpoints so a low-but-passing-threshold
match is visible rather than presented with the same confidence as an
exact path match, and (b) adding a "borderline" band (e.g. 0.85-0.92) that
gets flagged for human review instead of auto-accepted.

**Where did I choose simplicity over correctness because of time, and what
would break first in production?**
The JSON-file NoSQL store for generations (`app/store/json_store.py`).
`find_by_selection` and `find_by_node_logical_id` do a full directory scan
and `json.load` of every file in `gen_store/` on every call -- correct for
this assignment's data volume, but the first thing that breaks under real
production load is exactly that: it's O(number of generations ever
created) per read, with no index, and two concurrent writers can race on
the same file with last-write-wins, silently dropping one generation's
persisted record if they ever collided (unlikely here since generation_ids
are UUIDs and each write is to a distinct file, but *reads* across many
files under concurrent write growth would get slower linearly, not the
individual writes). I'd swap this for either real MongoDB with an index on
`selection_id` and `source_node_snapshot.logical_id`, or even just a
Postgres table with a JSONB column and those two columns indexed
separately -- either removes the full-scan behavior.

**Name one input I did not handle, and what the system does when it sees
it.**
A PDF where the *same physical page* contains two headings of literally
identical numbering (e.g. a corrupted/duplicated page produced two "3.2
Cuff Fitting" headings back to back with real, non-trivial body text under
each). The parser has no dedup logic for this at all -- it will happily
create two separate sibling nodes with the same heading text and numbering
token. Downstream, the version matcher's path-based index
(`v1_path_index[_structural_path(n, ...)] = n`) would silently let the
*second* occurrence overwrite the first in that dict during index
construction, meaning one of the two duplicate-numbered v1 nodes becomes
permanently unmatchable against v2 (it would show up as spuriously
"removed" even if its content survived under the other twin). I did not
handle this because I judged a literally-duplicated-numbering PDF to be
rare enough, and correcting for it convincingly (which twin is the "real"
one?) ambiguous enough, that building a heuristic for it without a real
example to validate against would likely just move the bug rather than
fix it -- consistent with the same judgment call as the caption-pattern
gap in section 2.

## 8. What I'd do differently with more time

- Expose `match_method`/`similarity` on the staleness API (see decision
  log above) instead of only using it internally.
- Add a lightweight admin/debug endpoint that dumps the full parsed tree
  with `level_conflict` flags surfaced, so a human reviewing a freshly
  ingested real manual can spot-check ambiguous classifications in one
  request instead of needing to query node-by-node.
- Replace the JSON file store with a real indexed store once
  read/write volume justifies it (see decision log).
- If the real manual turns out to be a scanned PDF with no text layer, add
  an OCR pre-pass (Tesseract or a vision-capable LLM) that emits the same
  word+bbox+font-adjacent structure the rest of the pipeline expects, so
  the hierarchy logic itself wouldn't need to change.
- Build a small "confidence score" per node (combining `level_conflict`,
  whether it came from a numbering match vs. font-size fallback, and
  whether it was a caption/heading disambiguation call) so a QA reviewer
  ingesting a brand-new real-world document could triage which parts of
  the auto-generated hierarchy need a human glance before trusting it for
  traceability -- which is, after all, the entire point of this tool.
