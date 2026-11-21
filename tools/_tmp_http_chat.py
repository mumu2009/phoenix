#!/usr/bin/env python3
"""Robust chat via http.client. Prints JSON one line per attempt."""
from __future__ import annotations

import http.client
import json
import sys
import time


def chat(host: str, port: int, session: str, token: str, max_tokens: int, timeout: int):
    body = json.dumps({
        "text": (
            "Reply in one short sentence and include the exact token "
            f"{token}. Do not mention other sessions or any mission draft."
        ),
        "sessionId": session,
        "maxTokens": max_tokens,
        "disableReasoningCritic": True,
        "enableAddonToolContract": False,
    }).encode()
    t0 = time.time()
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        conn.request(
            "POST",
            "/api/chat",
            body=body,
            headers={
                "Authorization": "Bearer local-dev",
                "Accept": "application/json",
                "Content-Type": "application/json; charset=utf-8",
                "Connection": "close",
            },
        )
        resp = conn.getresponse()
        raw = resp.read()
        status = resp.status
    except Exception as e:
        return {
            "ok": False,
            "n": 0,
            "ms": int((time.time() - t0) * 1000),
            "error": f"{type(e).__name__}: {e}",
            "foreign": [],
            "head": "",
        }
    finally:
        conn.close()
    doc = {}
    try:
        doc = json.loads(raw.decode("utf-8", "replace")) if raw else {}
    except Exception:
        doc = {"error": raw[:200].decode("utf-8", "replace")}
    r = doc.get("result") if isinstance(doc.get("result"), dict) else {}
    reply = ""
    for src in (r, doc):
        for k in ("reply", "transformerReply", "text", "content"):
            v = src.get(k)
            if isinstance(v, str) and v:
                reply = v
                break
        if reply:
            break
    others = [x for x in ("SCOPECANARY-CHAT-A", "SCOPECANARY-CHAT-B", "SCOPECANARY-CHAT-C") if x != token and x in reply]
    return {
        "ok": bool(reply) and not others,
        "n": len(reply),
        "ms": int((time.time() - t0) * 1000),
        "status": status,
        "error": str(doc.get("error") or ""),
        "foreign": others,
        "head": reply[:100],
        "hasToken": token in reply,
    }


def main():
    host = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 5080
    label = sys.argv[3] if len(sys.argv) > 3 else "C"
    token = f"SCOPECANARY-CHAT-{label}"
    sid = f"iso-http-{label}-{int(time.time())}"
    out = None
    for i in range(3):
        rec = chat(host, port, sid, token, 48, 300)
        rec["attempt"] = i + 1
        rec["token"] = token
        print(json.dumps(rec, ensure_ascii=False), flush=True)
        out = rec
        if rec["n"] > 0:
            break
        time.sleep(2)
    sys.exit(0 if out and out["n"] > 0 and not out["foreign"] else 2)


if __name__ == "__main__":
    main()
