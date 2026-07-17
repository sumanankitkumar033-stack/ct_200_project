"""
NoSQL store for generations, backed by one JSON file per generation under
gen_store/. Justification for JSON-over-MongoDB (also in APPROACH.md):
generations are write-once, read-by-id-or-by-selection, never queried with
complex filters, and small in volume for this assignment's scope -- a real
document/KV store's main advantages (secondary indexes, concurrent writers,
horizontal scale) aren't exercised here. A JSON store keeps the whole
project runnable with zero extra infra (no Atlas account, no local mongod).
If this went to production with real concurrent write volume, Mongo (or
even just a `generations` SQL table with a JSON column) would be the first
thing I'd swap in -- called out explicitly in the decision log.
"""
from __future__ import annotations
import json
import os
import glob
from typing import Optional

STORE_DIR = os.environ.get("CT200_GEN_STORE_DIR", "gen_store")


def _ensure_dir():
    os.makedirs(STORE_DIR, exist_ok=True)


def save_generation(generation_id: str, data: dict) -> None:
    _ensure_dir()
    path = os.path.join(STORE_DIR, f"{generation_id}.json")
    with open(path, "w") as f:
        json.dump(data, f, indent=2, default=str)


def load_generation(generation_id: str) -> Optional[dict]:
    path = os.path.join(STORE_DIR, f"{generation_id}.json")
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)


def find_by_selection(selection_id: str) -> list[dict]:
    _ensure_dir()
    out = []
    for path in glob.glob(os.path.join(STORE_DIR, "*.json")):
        with open(path) as f:
            data = json.load(f)
        if data.get("selection_id") == selection_id:
            out.append(data)
    out.sort(key=lambda d: d.get("created_at", ""))
    return out


def find_by_node_logical_id(logical_id: str) -> list[dict]:
    _ensure_dir()
    out = []
    for path in glob.glob(os.path.join(STORE_DIR, "*.json")):
        with open(path) as f:
            data = json.load(f)
        snap_logical_ids = {s.get("logical_id") for s in data.get("source_node_snapshot", [])}
        if logical_id in snap_logical_ids:
            out.append(data)
    out.sort(key=lambda d: d.get("created_at", ""))
    return out
