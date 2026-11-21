#!/usr/bin/env python3
"""Verify consecutive /phx/generate calls after KV-clear fix."""
import json
import time
import urllib.error
import urllib.request


def gen(label: str, text: str, max_tokens: int = 12) -> None:
    payload = {
        "content": text,
        "max_tokens": max_tokens,
        "temperature": 0.2,
        "top_p": 0.9,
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
        with urllib.request.urlopen(req, timeout=300) as r:
            body = r.read().decode("utf-8", "replace")
            print(f"[{label}] OK {r.status} dt={time.time()-t0:.1f}s body={body[:180]}")
    except urllib.error.HTTPError as e:
        print(f"[{label}] HTTP {e.code} dt={time.time()-t0:.1f}s {e.read()[:200]}")
    except Exception as e:
        print(f"[{label}] FAIL dt={time.time()-t0:.1f}s {e}")


def gen_long(label: str, text: str, max_tokens: int = 16) -> None:
    payload = {
        "content": text,
        "max_tokens": max_tokens,
        "temperature": 0.2,
        "top_p": 0.9,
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
        with urllib.request.urlopen(req, timeout=900) as r:
            body = r.read().decode("utf-8", "replace")
            print(f"[{label}] OK {r.status} dt={time.time()-t0:.1f}s body={body[:180]}")
    except urllib.error.HTTPError as e:
        print(f"[{label}] HTTP {e.code} dt={time.time()-t0:.1f}s {e.read()[:200]}")
    except Exception as e:
        print(f"[{label}] FAIL dt={time.time()-t0:.1f}s {e}")


def main() -> None:
    medium = ("Write a paragraph about Mars surface operations. " * 20).strip()
    print("medium_chars", len(medium))
    gen("short1", "Say hello in one short sentence.")
    gen("short2", "Say goodbye in one short sentence.")
    gen("medium1", medium, 16)
    gen("medium2", medium, 16)
    gen_long("longish", medium + "\n" + ("Include energy, dust, and thermal constraints. " * 30), 16)


if __name__ == "__main__":
    main()
