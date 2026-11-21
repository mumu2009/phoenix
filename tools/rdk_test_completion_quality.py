#!/usr/bin/env python3
"""Manual quality check: native /completion vs /phx/generate on RDK."""
import json
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8082"
PROMPT = (
    "You are a technical writer.\n\n"
    "User: Write two sentences about Mars rover autonomous operations.\n"
)


def post(path: str, payload: dict, timeout: float = 300.0) -> tuple[int, str, float]:
    req = urllib.request.Request(
        f"{BASE}{path}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace"), time.time() - t0
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace"), time.time() - t0


def main() -> None:
    print("health", post("/health", {}, timeout=10)[1][:80])
    for label, path, payload in [
        (
            "completion",
            "/completion",
            {
                "prompt": PROMPT,
                "n_predict": 48,
                "stream": False,
                "temperature": 0.35,
                "top_p": 0.9,
                "frequency_penalty": 0.15,
            },
        ),
        (
            "phx_generate",
            "/phx/generate",
            {
                "content": PROMPT,
                "max_tokens": 48,
                "temperature": 0.35,
                "top_p": 0.9,
                "decode_text": True,
                "return_hidden": False,
            },
        ),
    ]:
        st, body, dt = post(path, payload)
        text = ""
        try:
            j = json.loads(body)
            text = j.get("content") or j.get("text") or str(j)[:200]
        except json.JSONDecodeError:
            text = body[:200]
        print(f"\n=== {label} status={st} dt={dt:.1f}s ===")
        print(text[:400])


if __name__ == "__main__":
    main()
