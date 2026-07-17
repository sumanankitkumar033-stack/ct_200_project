# CT-200 QA Traceability API

Turns the CardioTrack CT-200 manual into a browsable, versioned tree and
generates QA test-case ideas from selected sections, while tracking
whether a previously generated test case is still backed by current
document text.

See **APPROACH.md** for the full design writeup, decision log, and known
limitations -- that document is the primary deliverable to read.

## What's in here

```
data/                         synthetic ct200_manual_v1.pdf / v2.pdf (see below)
scripts/generate_manual_v1.py generator for the v1 PDF (documents every
scripts/generate_manual_v2.py   irregularity baked in on purpose)
scripts/demo_e2e.py            end-to-end script hitting a running server
app/parser/                   PDF -> hierarchical tree (no DB dependency)
app/services/version_matcher.py   path-based + fuzzy cross-version node matching
app/services/staleness_service.py  diff + severity scoring
app/services/generation_service.py LLM call, retry/validation, idempotency
app/models_db.py               SQLAlchemy models (Document/Version/Node/Selection)
app/store/json_store.py        file-backed store for generated test cases
app/routers/                   FastAPI endpoints
tests/                         pytest unit tests (parser irregularities,
                                version matching, staleness scoring)
```

### About the sample data

**No real CT-200 manual PDF was provided in this environment** -- only the
assignment brief itself. Rather than build and validate a parser against
nothing, I wrote a synthetic-but-realistic manual generator
(`scripts/generate_manual_v1.py`) that deliberately reproduces the kinds of
structural irregularities described in the assignment (mixed numbering
conventions, duplicate heading titles under different parents, skipped
numbering, a font-identical caption/heading ambiguity, a real table, a
paragraph split across a page break, etc. -- each one is commented inline
in the generator script). `scripts/generate_manual_v2.py` produces a second
revision with a mix of: an unrelated one-word wording change, a
safety-critical numeric threshold change, an added section, a removed
section, and a renamed-but-unchanged section -- specifically so the
versioning/staleness logic has real signal to be tested against, not just
happy-path unchanged text.

**If you do have the real `data/ct200_manual_v1.pdf` and `ct200_manual_v2.pdf`
from the assignment package, drop them into `data/` (overwriting the
synthetic ones) and everything downstream — parser, ingestion, tests —
runs unmodified.** The parser was deliberately built to discover a
document's font-size hierarchy dynamically rather than hardcode the sizes
used in the synthetic file (see APPROACH.md, "Hierarchy reconstruction
strategy"), so it is not just tuned to pass against my own fixture. That
said, a real scanned/exported manual may have irregularities the synthetic
one doesn't model (e.g. actual OCR noise if it's a scanned PDF rather than
a text-layer PDF) -- see "What I'd do with more time" in APPROACH.md.

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then fill in LLM_API_KEY (Groq free tier is fine)
```

The synthetic PDFs are already committed under `data/`. To regenerate them
(e.g. after editing the generator scripts):

```bash
python scripts/generate_manual_v1.py
python scripts/generate_manual_v2.py
```

## Run the tests

```bash
pytest -q
```

Covers (see `tests/`):
- `test_parser_irregularities.py` -- duplicate headings, skipped numbering,
  mixed numbering conventions, caption/heading font ambiguity (+ its
  multi-line-wrap edge case), table content not leaking into headings,
  content surviving a mid-paragraph page break.
- `test_version_matching.py` -- added/removed/renamed section detection.
- `test_staleness.py` -- numeric-change-forces-high-severity vs. plain
  wording-change severity scoring.

## Run the API

```bash
uvicorn app.main:app --reload
```

This creates `ct200.db` (SQLite) and a `gen_store/` directory on first run.

## Trigger the v1 -> v2 re-ingestion flow specifically

```bash
curl -X POST localhost:8000/ingest \
  -H 'Content-Type: application/json' \
  -d '{"document_name": "CT-200 Manual", "pdf_path": "'"$PWD"'/data/ct200_manual_v1.pdf"}'

curl -X POST localhost:8000/ingest \
  -H 'Content-Type: application/json' \
  -d '{"document_name": "CT-200 Manual", "pdf_path": "'"$PWD"'/data/ct200_manual_v2.pdf"}'
```

Re-ingesting with the **same `document_name`** is what triggers version
matching (`app/services/ingestion_service.py`): it reconstructs version 1's
tree from the DB, runs `match_versions()` against the freshly-parsed
version 2 tree, and persists version 2's nodes with `logical_id` lineage
carried over from their matched v1 counterparts (or a fresh `logical_id`
if genuinely new).

## Full demo (ingestion -> selection -> generation -> staleness)

```bash
uvicorn app.main:app --reload &
python scripts/demo_e2e.py
```

This script ingests v1, browses it, creates a version-pinned selection,
ingests v2 (triggering version matching), checks node-level staleness for a
node whose content changed (`280 mmHg -> 300 mmHg`, expect `severity: high`)
and one that didn't, then (if `LLM_API_KEY` is set) generates QA test
cases and shows staleness at the generation level too, plus demonstrates
both idempotency policies (resubmitting an identical selection, and
resubmitting a generation request for the same selection).

If `LLM_API_KEY` is not set, the script runs everything except the
generation step and says so explicitly -- it does not silently skip without
telling you.

## API surface

| Method | Path | Purpose |
|---|---|---|
| POST | `/ingest` | Parse a PDF and persist it as a new (or next) version of a named document |
| GET | `/documents/{id}/sections?version=` | Top-level sections (default: latest version) |
| GET | `/documents/{id}/nodes/{node_id}` | Node detail incl. children, body text, content hash |
| GET | `/documents/{id}/search?q=&version=` | Search headings/body text |
| GET | `/documents/{id}/nodes/{node_id}/staleness` | Has this node's logical successor changed in the latest version? |
| POST | `/selections` | Create (or idempotently reuse) a version-pinned named selection |
| GET | `/selections/{id}` | Selection detail |
| POST | `/generations` | Generate 3-5 QA test-case ideas from a selection |
| GET | `/generations/{id}` | Retrieve a generation, with live staleness against the latest version |
| GET | `/selections/{id}/generations` | All generations for a selection, with staleness |
| GET | `/nodes/{node_id}/generations` | All generations that used this logical node as a source, across versions |

## A note on what I could and couldn't run in this environment

The sandbox I built this in has no network access, so I could not `pip
install` FastAPI/SQLAlchemy/pytest to execute the full API/DB layer end to
end here. What I *did* run and verify directly: the PDF parser end-to-end
against both synthetic PDFs (including catching and fixing two real bugs --
see APPROACH.md), the version matcher against real v1/v2 trees, and the
staleness severity scoring, all via plain Python with only `pdfplumber`
available. The DB/API/LLM layers are written carefully against
SQLAlchemy 2.0 / FastAPI / Pydantic v2 APIs I'm confident in, but you should
run `pytest` and `uvicorn app.main:app --reload` yourself as the first
step -- I'd rather say this plainly than claim a green run I didn't
actually get to see.
