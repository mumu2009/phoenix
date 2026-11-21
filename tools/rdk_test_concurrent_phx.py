#!/usr/bin/env python3
"""Fire /phx/generate while mission /completion may be active."""
import json
import time
import urllib.request


def gen(label: str, text: str) -> None:
    payload = {
        "content": text,
        "max_tokens": 8,
        "temperature": 0.2,
        "decode_text": True,
        "return_hidden": False,
    }
    req = urllib.request.Request(
        "http://127.0.0.1:8082/phx/generate",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            body = r.read()[:120]
            print(f"{label} OK {r.status} dt={time.time()-t0:.1f}s {body!r}")
    except Exception as e:
        print(f"{label} FAIL dt={time.time()-t0:.1f}s {e}")


def main() -> None:
    gen("concurrent1", "Hello during mission tick.")
    gen("concurrent2", "Second concurrent phx call.")
    try:
        with urllib.request.urlopen("http://127.0.0.1:8082/health", timeout=5) as r:
            print("health", r.read()[:80])
    except Exception as e:
        print("health FAIL", e)


if __name__ == "__main__":
    main()
