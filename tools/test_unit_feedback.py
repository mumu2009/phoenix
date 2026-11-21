#!/usr/bin/env python3
"""Compare hidden vs dec_enc matrix feedback on patched llama-server.

Usage:
  python tools/test_unit_feedback.py --host 127.0.0.1 --port 8082
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request


def post(host: str, port: int, path: str, body: dict, timeout: float = 120.0) -> dict:
    url = f"http://{host}:{port}{path}"
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def run_once(host: str, port: int, feedback_mode: str, prompt: str, max_tokens: int) -> dict:
    enc = post(host, port, "/phx/enc", {"content": prompt, "add_special": True})
    hidden = enc.get("hidden")
    if not hidden:
        raise RuntimeError(f"enc failed: {enc}")
    gen = post(
        host,
        port,
        "/phx/generate",
        {
            "hidden": hidden,
            "max_tokens": max_tokens,
            "temperature": 0.0,
            "top_p": 0.9,
            "decode_text": True,
            "loop_mode": "unit",
            "feedback_mode": feedback_mode,
        },
    )
    return gen


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8082)
    ap.add_argument("--max-tokens", type=int, default=8)
    ap.add_argument("--prompt", default="The capital of France is")
    args = ap.parse_args()

    results = {}
    for mode in ("hidden", "dec_enc"):
        try:
            gen = run_once(args.host, args.port, mode, args.prompt, args.max_tokens)
            text = gen.get("text", "")
            results[mode] = {"ok": bool(text), "text": text, "n_tokens": gen.get("n_tokens")}
            print(f"[{mode}] ok={bool(text)} n={gen.get('n_tokens')} text={text!r}")
        except Exception as ex:
            results[mode] = {"ok": False, "error": str(ex)}
            print(f"[{mode}] FAIL: {ex}", file=sys.stderr)

    hidden_ok = results.get("hidden", {}).get("ok")
    dec_ok = results.get("dec_enc", {}).get("ok")
    if hidden_ok and not dec_ok:
        print("\nverdict: prefer hidden feedback (dec_enc failed)")
    elif dec_ok and not hidden_ok:
        print("\nverdict: use dec_enc fallback (hidden failed)")
    elif hidden_ok and dec_ok:
        print("\nverdict: both modes work; default hidden, keep autoFeedbackFallback")
    else:
        print("\nverdict: both failed — check llama-server patch / model")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
