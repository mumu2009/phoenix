#!/usr/bin/env python3
"""On-device A/B: hidden vs dec_enc vs token feedback."""
import json
import sys
import urllib.request

HOST = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8082
PROMPT = sys.argv[3] if len(sys.argv) > 3 else "The capital of France is"
N = int(sys.argv[4]) if len(sys.argv) > 4 else 8


def post(path, body, timeout=180.0):
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        f"http://{HOST}:{PORT}{path}",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def classify(text):
    t = (text or "").strip()
    if not t:
        return "empty"
    words = t.split()
    if len(words) >= 6 and len(set(words)) <= max(2, len(words) // 4):
        return "degenerate"
    letters = sum(ch.isalpha() for ch in t)
    punct = sum(ch in ":/,.#" for ch in t)
    if t and punct >= 3 and letters / max(1, len(t)) < 0.55:
        return "garbage"
    if "Paris" in t or "france" in t.lower() or "capital" in t.lower():
        return "on-topic"
    if t and letters / max(1, len(t)) < 0.3:
        return "garbage"
    return "prose"


def main():
    enc = post("/phx/enc", {"content": PROMPT, "add_special": True})
    hidden = enc.get("hidden")
    print(f"enc n_tokens={enc.get('n_tokens')} n_embd={enc.get('n_embd')}")
    if not hidden:
        print("FATAL enc:", json.dumps(enc)[:400])
        return 1

    results = {}
    for mode, extra in (
        ("hidden", {"loop_mode": "unit", "feedback_mode": "hidden"}),
        ("dec_enc", {"loop_mode": "unit", "feedback_mode": "dec_enc"}),
        ("token", {"loop_mode": "token", "feedback_mode": "dec_enc"}),
    ):
        body = {
            "hidden": hidden,
            "max_tokens": N,
            "temperature": 0.0,
            "top_p": 0.9,
            "decode_text": True,
            "return_hidden": False,
        }
        body.update(extra)
        try:
            gen = post("/phx/generate", body, timeout=300.0)
            text = gen.get("text", "")
            kind = classify(text)
            results[mode] = {"ok": bool(text), "kind": kind, "text": text,
                             "n": gen.get("n_tokens")}
            print(f"[{mode}] n={gen.get('n_tokens')} kind={kind} text={text!r}")
        except Exception as ex:
            results[mode] = {"ok": False, "kind": "error", "error": str(ex)}
            print(f"[{mode}] FAIL {ex}")

    hidden_ok = results.get("hidden", {}).get("kind") in ("on-topic", "prose")
    dec_ok = results.get("dec_enc", {}).get("kind") in ("on-topic", "prose")
    tok_ok = results.get("token", {}).get("kind") in ("on-topic", "prose")
    print("\n=== verdict ===")
    if hidden_ok and dec_ok:
        print("both_ok: default hidden (faster); keep dec_enc fallback")
    elif dec_ok and not hidden_ok:
        print("use_dec_enc: hidden feedback is not producing language")
    elif hidden_ok and not dec_ok:
        print("prefer_hidden: dec_enc failed")
    elif tok_ok:
        print("use_token_legacy: unit modes failed, token loop works")
    else:
        print("all_failed: inspect llama-server logs")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
