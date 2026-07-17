"""
End-to-end demo of the full versioning + staleness flow, hitting a running
server (`uvicorn app.main:app --reload`) with plain `requests` calls. This is
the "script hitting your API" deliverable the assignment allows in place of
a Postman collection.

Run:
    uvicorn app.main:app --reload &
    python scripts/demo_e2e.py
"""
import os
import sys
import json
import requests

BASE = os.environ.get("CT200_API_BASE", "http://localhost:8000")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V1_PDF = os.path.join(HERE, "data", "ct200_manual_v1.pdf")
V2_PDF = os.path.join(HERE, "data", "ct200_manual_v2.pdf")


def pp(label, obj):
    print(f"\n=== {label} ===")
    print(json.dumps(obj, indent=2)[:2000])


def main():
    # 1. Ingest v1
    r = requests.post(f"{BASE}/ingest", json={"document_name": "CT-200 Manual", "pdf_path": V1_PDF})
    r.raise_for_status()
    v1 = r.json()
    pp("Ingest v1", v1)
    document_id = v1["document_id"]

    # 2. Browse v1 top-level sections
    r = requests.get(f"{BASE}/documents/{document_id}/sections", params={"version": 1})
    r.raise_for_status()
    sections_v1 = r.json()
    pp("Top-level sections (v1)", sections_v1)

    # find "2. Safety" section's child "2.2 Cuff Pressure Safety Limit" node id, and "3.3 Calibration"
    r = requests.get(f"{BASE}/documents/{document_id}/search", params={"q": "Cuff Pressure Safety Limit", "version": 1})
    r.raise_for_status()
    cuff_node_v1 = r.json()[0]
    pp("Search result: Cuff Pressure Safety Limit (v1)", cuff_node_v1)

    r = requests.get(f"{BASE}/documents/{document_id}/search", params={"q": "Troubleshooting", "version": 1})
    r.raise_for_status()
    troubleshooting_v1 = [n for n in r.json() if n["heading"].strip() == "7. Troubleshooting"][0]

    # 3. Create a selection pinned to v1 nodes
    r = requests.post(f"{BASE}/selections", json={
        "document_id": document_id, "name": "Cuff pressure QA batch",
        "node_ids": [cuff_node_v1["id"], troubleshooting_v1["id"]],
    })
    r.raise_for_status()
    selection = r.json()
    pp("Created selection (v1-pinned)", selection)

    # 3b. Submit the SAME selection again -- should return the same id (idempotency policy)
    r2 = requests.post(f"{BASE}/selections", json={
        "document_id": document_id, "name": "Cuff pressure QA batch (resubmit)",
        "node_ids": [cuff_node_v1["id"], troubleshooting_v1["id"]],
    })
    r2.raise_for_status()
    assert r2.json()["id"] == selection["id"], "expected idempotent selection re-use"
    print("\n[OK] Resubmitting the same node-id set returned the same selection id (idempotency policy verified)")

    # 4. Ingest v2 -- this is the versioning step
    r = requests.post(f"{BASE}/ingest", json={"document_name": "CT-200 Manual", "pdf_path": V2_PDF})
    r.raise_for_status()
    v2 = r.json()
    pp("Ingest v2", v2)

    # 5. Node-level staleness check for the v1-pinned cuff-pressure node, now that v2 exists
    r = requests.get(f"{BASE}/documents/{document_id}/nodes/{cuff_node_v1['id']}/staleness")
    r.raise_for_status()
    pp("Staleness of v1 'Cuff Pressure Safety Limit' node after v2 ingest (expect HIGH -- 280->300 mmHg)", r.json())

    r = requests.get(f"{BASE}/documents/{document_id}/nodes/{troubleshooting_v1['id']}/staleness")
    r.raise_for_status()
    pp("Staleness of v1 '7. Troubleshooting' node after v2 ingest (unchanged itself, though its child 7.1 was removed)", r.json())

    # 6. Generate QA test cases for the (v1-pinned) selection. Requires LLM_API_KEY.
    if not os.environ.get("LLM_API_KEY"):
        print("\n[SKIP] LLM_API_KEY not set -- skipping generation + staleness-of-generation demo.")
        print("       Set LLM_API_KEY (and optionally LLM_BASE_URL / LLM_MODEL) in your env, then re-run.")
        return

    r = requests.post(f"{BASE}/generations", json={"selection_id": selection["id"]})
    if r.status_code != 200:
        pp("Generation FAILED (visible failure, not silently swallowed)", r.json())
        return
    generation = r.json()
    pp("Generation result", generation)

    # 7. Re-submit generation for the same selection -- should return the cached generation (idempotency policy)
    r2 = requests.post(f"{BASE}/generations", json={"selection_id": selection["id"]})
    r2.raise_for_status()
    assert r2.json()["generation_id"] == generation["generation_id"]
    print("\n[OK] Re-submitting generation for the same selection returned the cached result (idempotency policy verified)")

    # 8. Retrieve the generation and inspect staleness -- the cuff-pressure
    # source node changed in v2 (280 -> 300 mmHg), so this MUST show as stale/high.
    r = requests.get(f"{BASE}/generations/{generation['generation_id']}")
    r.raise_for_status()
    pp("Retrieved generation with staleness (expect overall_severity=high)", r.json()["staleness"])


if __name__ == "__main__":
    main()
