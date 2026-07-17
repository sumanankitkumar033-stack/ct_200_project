"""
LLM-powered generation, with the two policy decisions the assignment
explicitly asks for spelled out here (not hidden in code comments elsewhere):

POLICY 1 -- malformed/incomplete LLM output:
  1. Call the model asking for a strict JSON array (see app/llm/prompts.py).
  2. Try to parse + validate (exactly 3-5 items, each with the 4 required
     keys, "steps" non-empty). Strip ```json fences defensively first.
  3. On failure, make ONE repair attempt: send the bad output + the parse/
     validation error back to the model and ask it to fix it.
  4. If the repair attempt ALSO fails validation, we do NOT fabricate
     fallback test cases and do NOT silently return partial/malformed data
     as if it were good. We persist the failed attempt (both raw responses,
     for debuggability) with status="failed" and raise GenerationFailedError,
     which the API layer turns into a 502 that still includes the
     generation_id so a human can inspect exactly what the model returned.
     "It usually works" is not acceptable for a device-QA tool; a visible,
     inspectable failure is much better than a plausible-looking but wrong
     test case silently entering the record.

POLICY 2 -- same selection submitted twice:
  We treat generation as expensive-and-idempotent-by-default: if a
  COMPLETED (status="ok") generation already exists for this exact
  selection_id, we return that existing generation instead of calling the
  LLM again, UNLESS the caller passes force_regenerate=True. Rationale: LLM
  calls cost money and are non-deterministic, and QA test-case ideas for
  unchanged source text shouldn't silently multiply every time someone
  re-opens the selection. A caller who genuinely wants a fresh take (e.g.
  different temperature, updated prompt) opts in explicitly.
"""
from __future__ import annotations
import json
import re
import uuid
import datetime
from dataclasses import dataclass, field
from typing import Optional

from app.llm.client import call_llm, LLMCallError
from app.llm.prompts import SYSTEM_PROMPT, build_user_prompt, REPAIR_PROMPT_TEMPLATE
from app.store import json_store

REQUIRED_KEYS = {"title", "steps", "expected_result", "rationale"}


class GenerationFailedError(Exception):
    def __init__(self, message: str, generation_id: str):
        super().__init__(message)
        self.generation_id = generation_id


def _strip_fences(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _validate(parsed) -> list[dict]:
    if not isinstance(parsed, list):
        raise ValueError("top-level JSON must be an array")
    if not (3 <= len(parsed) <= 5):
        raise ValueError(f"expected 3-5 test cases, got {len(parsed)}")
    for i, item in enumerate(parsed):
        if not isinstance(item, dict):
            raise ValueError(f"item {i} is not an object")
        missing = REQUIRED_KEYS - set(item.keys())
        if missing:
            raise ValueError(f"item {i} missing keys: {missing}")
        extra = set(item.keys()) - REQUIRED_KEYS
        if extra:
            raise ValueError(f"item {i} has unexpected keys: {extra}")
        if not isinstance(item["steps"], list) or not item["steps"]:
            raise ValueError(f"item {i}.steps must be a non-empty array")
        for key in ("title", "expected_result", "rationale"):
            if not isinstance(item[key], str) or not item[key].strip():
                raise ValueError(f"item {i}.{key} must be a non-empty string")
    return parsed


def _parse_and_validate(raw: str) -> list[dict]:
    cleaned = _strip_fences(raw)
    parsed = json.loads(cleaned)  # raises json.JSONDecodeError on malformed JSON
    return _validate(parsed)


def generate_test_cases_for_selection(
    selection_id: str,
    selection_name: str,
    document_id: str,
    sections: list[dict],   # [{node_id, logical_id, heading, body_text, path, content_hash}]
    force_regenerate: bool = False,
) -> dict:
    if not force_regenerate:
        existing = [g for g in json_store.find_by_selection(selection_id) if g.get("status") == "ok"]
        if existing:
            return existing[-1]  # most recent successful generation, idempotent return

    generation_id = str(uuid.uuid4())
    user_prompt = build_user_prompt(selection_name, sections)

    attempts = []
    raw = None
    error = None
    try:
        raw = call_llm(SYSTEM_PROMPT, user_prompt)
        attempts.append({"raw": raw, "error": None})
        test_cases = _parse_and_validate(raw)
        status = "ok"
    except LLMCallError as e:
        # network/HTTP failure talking to the provider -- not a malformed-output
        # case, so no repair retry makes sense; fail immediately and visibly.
        record = _build_record(generation_id, selection_id, selection_name, document_id,
                                sections, user_prompt, attempts, status="failed",
                                test_cases=None, error=str(e))
        json_store.save_generation(generation_id, record)
        raise GenerationFailedError(f"LLM call failed: {e}", generation_id) from e
    except (json.JSONDecodeError, ValueError) as e:
        error = str(e)
        # ONE repair attempt
        try:
            repair_prompt = REPAIR_PROMPT_TEMPLATE.format(bad_output=raw or "", error=error)
            raw2 = call_llm(SYSTEM_PROMPT, repair_prompt)
            attempts.append({"raw": raw2, "error": None})
            test_cases = _parse_and_validate(raw2)
            status = "repaired"
        except LLMCallError as e2:
            record = _build_record(generation_id, selection_id, selection_name, document_id,
                                    sections, user_prompt, attempts, status="failed",
                                    test_cases=None, error=str(e2))
            json_store.save_generation(generation_id, record)
            raise GenerationFailedError(f"LLM call failed during repair attempt: {e2}", generation_id) from e2
        except (json.JSONDecodeError, ValueError) as e2:
            attempts.append({"raw": None, "error": str(e2)})
            record = _build_record(generation_id, selection_id, selection_name, document_id,
                                    sections, user_prompt, attempts, status="failed",
                                    test_cases=None, error=f"repair also failed: {e2}")
            json_store.save_generation(generation_id, record)
            raise GenerationFailedError(
                f"Model output failed validation twice (original: {error}; repair: {e2}). "
                f"See generation {generation_id} for both raw responses.",
                generation_id,
            ) from e2

    record = _build_record(generation_id, selection_id, selection_name, document_id,
                            sections, user_prompt, attempts, status=status,
                            test_cases=test_cases, error=None)
    json_store.save_generation(generation_id, record)
    return record


def _build_record(generation_id, selection_id, selection_name, document_id, sections,
                   user_prompt, attempts, status, test_cases, error) -> dict:
    return {
        "generation_id": generation_id,
        "selection_id": selection_id,
        "selection_name": selection_name,
        "document_id": document_id,
        "created_at": datetime.datetime.utcnow().isoformat(),
        "status": status,             # "ok" | "repaired" | "failed"
        "prompt_version": "v1",
        "user_prompt": user_prompt,
        "attempts": attempts,          # raw LLM responses, for debuggability
        "error": error,
        "test_cases": test_cases,
        "source_node_snapshot": [
            {
                "node_id": s["node_id"],
                "logical_id": s["logical_id"],
                "heading": s["heading"],
                "body_text": s["body_text"],
                "path": s["path"],
                "content_hash": s["content_hash"],
            }
            for s in sections
        ],
    }
