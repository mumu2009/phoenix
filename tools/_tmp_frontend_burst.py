#!/usr/bin/env python3
"""One-shot concurrent chat vs status latency probe. Never hits llama /health."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

BASE = "http://127.0.0.1:5081"


def http_json(url: str, method: str = "GET", body: dict | None = None, timeout: float = 120.0):
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            status = resp.status
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        status = e.code
    except Exception as e:
        return time.perf_counter() - t0, 0, {"error": str(e)}
    try:
        doc = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        doc = {"raw": raw[:200]}
    return time.perf_counter() - t0, status, doc


def status_once(tag: str) -> None:
    dt, st, doc = http_json(BASE + "/api/system/status", timeout=10)
    print(f"{tag} status={st} dt={dt:.3f}s ok={doc.get('ok')} err={doc.get('error')}", flush=True)


def chat_one(i: int):
    body = {
        "text": f"Reply with one word: OK. burst={i}",
        "sessionId": f"burst-{i}",
        "maxTokens": 8,
        "enableGraphSelector": False,
    }
    dt, st, doc = http_json(BASE + "/api/chat", method="POST", body=body, timeout=180)
    err = doc.get("error")
    return i, st, dt, err, doc.get("ok")


def main() -> int:
    status_once("before")
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(chat_one, i) for i in range(4)]
        time.sleep(0.4)
        status_once("during-chat")
        for f in as_completed(futs):
            i, st, dt, err, ok = f.result()
            print(f"chat i={i} status={st} dt={dt:.3f}s ok={ok} err={err}", flush=True)
    status_once("after")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
