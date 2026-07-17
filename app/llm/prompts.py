SYSTEM_PROMPT = """You are a QA engineer generating test-case ideas for a Class II medical \
device (a home blood pressure monitor). You will be given the text of one or more \
sections of the device manual. Generate concrete, executable test cases -- each one \
should be specific enough that another engineer could run it without asking you \
clarifying questions.

Respond with ONLY a JSON array (no markdown fences, no prose before or after). Each \
element must be an object with exactly these keys:
  - "title": short string, e.g. "Cuff over-pressure triggers E3 and auto-deflate"
  - "steps": array of strings, the concrete steps to execute the test
  - "expected_result": string, what should happen if the device is correct
  - "rationale": string, one sentence on which requirement/section this covers and why it matters

Generate between 3 and 5 test cases. Do not include any keys other than the four above. \
Do not wrap the array in an object. Output valid JSON only.
"""


def build_user_prompt(selection_name: str, sections: list[dict]) -> str:
    """`sections` is a list of {heading, body_text, path} dicts, already
    reconstructed from the pinned node ids in a Selection."""
    parts = [f"Selection: {selection_name}\n"]
    for s in sections:
        parts.append(f"### {s['heading']}  (path: {s['path']})\n{s['body_text']}\n")
    parts.append(
        "\nGenerate 3-5 QA test case ideas covering the above section(s). "
        "Remember: JSON array only, exactly the four keys specified."
    )
    return "\n".join(parts)


REPAIR_PROMPT_TEMPLATE = """Your previous response could not be parsed as valid JSON matching \
the required schema. Here is what you returned:

---
{bad_output}
---

Error: {error}

Return ONLY a corrected JSON array of 3-5 objects, each with exactly the keys "title", \
"steps" (array of strings), "expected_result", and "rationale". No markdown fences, no \
prose, no extra keys.
"""
