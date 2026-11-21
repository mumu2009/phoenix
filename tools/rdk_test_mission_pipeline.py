#!/usr/bin/env python3
"""Reproduce mission-style split pipeline on RDK localhost."""
import json
import urllib.error
import urllib.request


def post(path: str, payload: dict, timeout: float = 180.0) -> tuple[int, str]:
    req = urllib.request.Request(
        f"http://127.0.0.1:8082{path}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def main() -> None:
    try:
        goal = open(
            "/media/KINGSTON/v6.0Alixander/phoenix/test/intelligence/questionPrompt.txt",
            encoding="utf-8",
        ).read()[:1200]
    except FileNotFoundError:
        goal = "Design the Helios Mars station software system. Write chapter 1."
    static = (
        "You are an autonomous agent working toward this goal:\n"
        + goal
        + "\n\nTools (name only): math\n\nReply with plain text.\n"
    )
    dynamic = "deliverable.md does not exist yet - first write a MINIMAL draft.\n"

    st, body = post(
        "/apply-template",
        {
            "messages": [
                {"role": "system", "content": static},
                {"role": "user", "content": dynamic},
            ],
            "add_generation_prompt": True,
        },
    )
    print("apply-template", st, "len", len(body))
    tpl = json.loads(body)
    prompt = tpl.get("prompt") or body
    print("prompt_chars", len(prompt))

    for label, extra in [
        ("plain", {}),
        ("cache_slot", {"cache_prompt": True, "id_slot": 0}),
        ("cache_slot_hash", {"cache_prompt": True, "id_slot": 1234567 % 1}),
    ]:
        payload = {
            "content": prompt,
            "max_tokens": 48,
            "temperature": 0.0,
            "top_p": 0.9,
            "decode_text": True,
            "return_hidden": False,
            **extra,
        }
        st, body = post("/phx/generate", payload)
        print(f"generate[{label}]", st, body[:240])


if __name__ == "__main__":
    main()
