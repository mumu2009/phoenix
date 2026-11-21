#!/usr/bin/env python3
"""Quick /phx/generate smoke test on RDK localhost."""
import json
import sys
import urllib.error
import urllib.request


def call(payload: dict) -> None:
    req = urllib.request.Request(
        "http://127.0.0.1:8082/phx/generate",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            body = r.read().decode("utf-8", "replace")
            print(f"OK status={r.status} keys={list(json.loads(body).keys())[:6]}")
            print(body[:400])
    except urllib.error.HTTPError as e:
        print(f"HTTP {e.code}: {e.read()[:400].decode('utf-8', 'replace')}")
    except Exception as e:
        print(f"FAIL: {e}")


def main() -> int:
    print("=== plain generate ===")
    call(
        {
            "content": "Say hello in one sentence.",
            "max_tokens": 16,
            "temperature": 0.2,
            "top_p": 0.9,
            "decode_text": True,
            "return_hidden": False,
        }
    )
    print("=== with n_parallel (should be avoided by mission) ===")
    call(
        {
            "content": "Say hello in one sentence.",
            "max_tokens": 16,
            "temperature": 0.2,
            "top_p": 0.9,
            "decode_text": True,
            "return_hidden": False,
            "n_parallel": 4,
            "parallel_mode": "jacobi",
        }
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
