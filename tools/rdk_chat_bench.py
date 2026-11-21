#!/usr/bin/env python3
"""Benchmark RDK chat endpoints from the Windows host with timing + content."""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request


def post(url: str, body: dict, timeout: float) -> tuple[float, dict, str]:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
    except Exception as e:
        return time.perf_counter() - t0, {"ok": False, "error": str(e)}, ""
    elapsed = time.perf_counter() - t0
    try:
        doc = json.loads(raw)
    except json.JSONDecodeError:
        doc = {"ok": False, "error": "invalid json", "raw": raw[:500]}
    return elapsed, doc, raw


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="http://192.168.0.107:5080")
    p.add_argument("--timeout", type=float, default=120.0)
    args = p.parse_args()

    cases = [
        (
            "transformer/fast",
            f"{args.base}/api/transformer/chat",
            {
                "text": "Reply with one word: OK",
                "maxTokens": 8,
                "sessionId": "bench-t-fast",
                "enableGraphSelector": False,
            },
        ),
        (
            "transformer/math",
            f"{args.base}/api/transformer/chat",
            {
                "text": "What is 1+1? Answer with only the digit.",
                "maxTokens": 8,
                "sessionId": "bench-t-math",
                "enableGraphSelector": False,
            },
        ),
        (
            "chat/fast",
            f"{args.base}/api/chat",
            {
                "text": "Reply with one word: OK",
                "maxTokens": 8,
                "sessionId": "bench-c-fast",
                "enableGraphSelector": False,
            },
        ),
    ]

    print(f"base={args.base} timeout={args.timeout}s")
    rc = 0
    for name, url, body in cases:
        elapsed, doc, _ = post(url, body, args.timeout)
        reply = ""
        if isinstance(doc.get("result"), dict):
            reply = doc["result"].get("reply") or doc["result"].get("transformerReply") or ""
        ok = bool(doc.get("ok"))
        print(f"\n=== {name} ===")
        print(f"  time={elapsed:.1f}s ok={ok}")
        print(f"  reply={reply!r}")
        if not ok:
            print(f"  error={doc.get('error')}")
            rc = 1
        if elapsed > 90:
            print(f"  WARN: >90s — investigate pipeline or disable GNN/mission on RDK")
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
