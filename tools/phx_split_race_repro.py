#!/usr/bin/env python3
"""phx_split_race_repro.py - reproduce the llama-server process_token crash.

Background (doc/v10.1/round_2026-11-15.md s10.5, doc/v10.1/crash_and_test_fixes.md)
--------------------------------------------------------------------------------
The Phoenix patched llama-server exposes /phx/* endpoints (/phx/enc, /phx/infer,
/phx/dec, /phx/generate) that call llama_phx_encode/infer/decode DIRECTLY on the
one shared llama_context owned by server_context.  The server's normal slot loop
(server_context::update_slots) also decodes on that context and then samples in
server_context::process_token.  The only lock the patch adds (phx_mutex) is taken
by the /phx handlers among themselves - update_slots() does not take it at all.

So one client on /completion and one client on /phx/generate run two decode
graphs on one context: the /phx handler's llama_kv_cache_clear()/llama_decode()
reallocates or invalidates the logits/output buffers that process_token /
common_sampler_sample are reading.  Observed on this host: 0xC0000005 inside
llama-server.exe and (much more often) an abort from a llama.cpp assertion, which
Windows reports as 0xC0000409 with faulting module ucrtbase.dll offset 0x7286e.

This script drives both paths concurrently and reports whether the server died.
It is a regression test: with the pre-fix binary it exits nonzero (server died),
with the exclusive-gate patch applied it exits zero.

Usage:
  python tools/phx_split_race_repro.py --port 18321 --seconds 60
  python tools/phx_split_race_repro.py --port 18321 --iters 200 --workers 2
  python tools/phx_split_race_repro.py --port 18321 --health-only
"""
import argparse
import json
import sys
import threading
import time
import urllib.error
import urllib.request

BASE = None
STOP = threading.Event()
DEAD = threading.Event()
ERRORS = []
LOCK = threading.Lock()
COUNTS = {"completion_ok": 0, "completion_err": 0, "phx_ok": 0, "phx_err": 0}


def post(path, payload, timeout=120):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        BASE + path, data=data, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def note_error(where, exc):
    with LOCK:
        if len(ERRORS) < 20:
            ERRORS.append("%s: %s" % (where, exc))


def completion_worker(idx):
    while not STOP.is_set() and not DEAD.is_set():
        try:
            post(
                "/completion",
                {
                    "prompt": "Explain in one sentence why the sky is blue. (%d)" % idx,
                    "n_predict": 48,
                    "temperature": 0.8,
                    "top_p": 0.95,
                    "cache_prompt": False,
                },
            )
            with LOCK:
                COUNTS["completion_ok"] += 1
        except Exception as exc:  # noqa: BLE001 - repro reports any failure
            note_error("completion", exc)
            with LOCK:
                COUNTS["completion_err"] += 1
            if is_connection_dead(exc):
                DEAD.set()
                return


def phx_worker(idx):
    while not STOP.is_set() and not DEAD.is_set():
        try:
            body = {
                "content": "List three uses of recursion. (%d)" % idx,
                "max_tokens": 48,
                "temperature": 0.8,
                "top_p": 0.95,
                "decode_text": True,
                "return_hidden": False,
            }
            post("/phx/generate", body)
            with LOCK:
                COUNTS["phx_ok"] += 1
        except urllib.error.HTTPError as exc:
            # 409/503 is the expected answer of the fixed exclusive gate while
            # a slot is busy: that is a clean refusal, not a crash.
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:200]
            except Exception:
                pass
            note_error("phx", "HTTP %d %s" % (exc.code, detail))
            with LOCK:
                COUNTS["phx_err"] += 1
        except Exception as exc:  # noqa: BLE001
            note_error("phx", exc)
            with LOCK:
                COUNTS["phx_err"] += 1
            if is_connection_dead(exc):
                DEAD.set()
                return


def is_connection_dead(exc):
    text = str(exc).lower()
    return (
        "connection refused" in text
        or "actively refused" in text
        or "10061" in text
        or "connection reset" in text
        or "10054" in text
        or "remote end closed" in text
        or "unexpected eof" in text
    )


def health(timeout=3):
    req = urllib.request.Request(BASE + "/health")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def main():
    global BASE
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--seconds", type=float, default=60.0,
                    help="wall-clock budget for the mixed traffic")
    ap.add_argument("--iters", type=int, default=0,
                    help="optional per-worker iteration cap (0 = time based)")
    ap.add_argument("--workers", type=int, default=1,
                    help="concurrent workers per path (default 1+1)")
    ap.add_argument("--health-only", action="store_true")
    ap.add_argument("--json-out", default="")
    args = ap.parse_args()

    BASE = "http://%s:%d" % (args.host, args.port)
    try:
        h = health()
        if h.get("status") != "ok":
            print("server not ready: %s" % h)
            return 3
    except Exception as exc:  # noqa: BLE001
        print("server unreachable at %s: %s" % (BASE, exc))
        return 3
    if args.health_only:
        print("health ok")
        return 0

    threads = []
    for i in range(args.workers):
        threads.append(threading.Thread(target=completion_worker, args=(i,), daemon=True))
        threads.append(threading.Thread(target=phx_worker, args=(i,), daemon=True))
    for t in threads:
        t.start()

    start = time.time()
    died_at = None
    while time.time() - start < args.seconds:
        if DEAD.is_set():
            died_at = time.time() - start
            break
        if args.iters:
            with LOCK:
                done = min(COUNTS["completion_ok"], COUNTS["phx_ok"])
            if done >= args.iters:
                break
        time.sleep(0.2)
    STOP.set()
    for t in threads:
        t.join(timeout=30)

    # A crashed server normally fails /health, but the process may also abort
    # while the socket backlog keeps accept() alive for a moment: both are death.
    alive = False
    try:
        alive = health().get("status") == "ok"
    except Exception:  # noqa: BLE001
        alive = False

    report = {
        "base": BASE,
        "wall_seconds": round(time.time() - start, 2),
        "counts": dict(COUNTS),
        "errors": list(ERRORS),
        "died_during_run": died_at is not None,
        "died_after_seconds": None if died_at is None else round(died_at, 2),
        "server_alive_at_end": alive,
        "verdict": "CRASH" if (DEAD.is_set() or not alive) else "CLEAN",
    }
    print(json.dumps(report, indent=2))
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2)
    return 1 if report["verdict"] == "CRASH" else 0


if __name__ == "__main__":
    sys.exit(main())
