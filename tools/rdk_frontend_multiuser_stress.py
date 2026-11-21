#!/usr/bin/env python3
"""Multi-user frontend soak for RDK X5.

Hits :5081 (UI proxy), never llama /health.
Maps the boundary: sequential chat vs concurrent chat vs poll storm.
A crash of phoenix_main / frontend-only / llama-server is FAIL.
429 chat-busy is an expected boundary, not a crash.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def http_json(url: str, method: str = "GET", body: dict | None = None, timeout: float = 60.0):
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            status = resp.status
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        status = e.code
        elapsed = time.perf_counter() - t0
        try:
            doc = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            doc = {"ok": False, "error": "invalid-json", "raw": raw[:240]}
        return elapsed, status, doc
    except Exception as e:
        return time.perf_counter() - t0, 0, {"ok": False, "error": str(e)}
    elapsed = time.perf_counter() - t0
    try:
        doc = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        doc = {"ok": False, "error": "invalid-json", "raw": raw[:240]}
    return elapsed, status, doc


def classify(status: int, doc: dict) -> str:
    err = str(doc.get("error") or "")
    if status == 429 or err == "chat-busy":
        return "busy"
    if status == 0:
        return "down"
    if 200 <= status < 300 and doc.get("ok") is not False:
        return "ok"
    if "disconnected" in err or "timeout" in err:
        return "timeout"
    return "error"


def _pct(samples: list[float], p: float) -> float | None:
    if not samples:
        return None
    xs = sorted(samples)
    i = min(len(xs) - 1, max(0, int(round((p / 100.0) * (len(xs) - 1)))))
    return round(xs[i], 3)


class Stats:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.counts: Counter[str] = Counter()
        self.by_path: Counter[str] = Counter()
        self.started = time.time()
        self.last_ok = 0.0
        self.last_down = ""
        self.lat_poll: list[float] = []
        self.lat_chat_ok: list[float] = []
        self.lat_chat_busy: list[float] = []
        self.slow_poll = 0

    def add(self, path: str, kind: str, elapsed: float) -> None:
        with self.lock:
            self.counts[kind] += 1
            self.by_path[f"{path}:{kind}"] += 1
            if kind == "ok":
                self.last_ok = time.time()
            if kind == "down":
                self.last_down = path
            if path != "/api/chat":
                self.lat_poll.append(elapsed)
                if elapsed >= 2.0:
                    self.slow_poll += 1
            elif kind == "ok":
                self.lat_chat_ok.append(elapsed)
            elif kind == "busy":
                self.lat_chat_busy.append(elapsed)

    def snapshot(self) -> dict:
        with self.lock:
            return {
                "elapsedSec": int(time.time() - self.started),
                "counts": dict(self.counts),
                "byPath": dict(self.by_path),
                "lastOkAgeSec": None if not self.last_ok else int(time.time() - self.last_ok),
                "lastDown": self.last_down,
                "pollMs": {
                    "n": len(self.lat_poll),
                    "p50": _pct(self.lat_poll, 50),
                    "p95": _pct(self.lat_poll, 95),
                    "slowGe2s": self.slow_poll,
                },
                "chatOkSec": {
                    "n": len(self.lat_chat_ok),
                    "p50": _pct(self.lat_chat_ok, 50),
                    "p95": _pct(self.lat_chat_ok, 95),
                },
                "chatBusySec": {
                    "n": len(self.lat_chat_busy),
                    "p50": _pct(self.lat_chat_busy, 50),
                    "p95": _pct(self.lat_chat_busy, 95),
                },
            }


def worker_poll(base: str, stats: Stats, stop: threading.Event, interval: float) -> None:
    paths = [
        "/api/system/status",
        "/api/mission/status",
        "/api/cognition/autonomy/status",
    ]
    i = 0
    while not stop.wait(interval):
        path = paths[i % len(paths)]
        i += 1
        elapsed, status, doc = http_json(base + path, timeout=20)
        stats.add(path, classify(status, doc), elapsed)


def worker_chat(base: str, stats: Stats, stop: threading.Event, session: str, interval: float, timeout: float) -> None:
    n = 0
    while not stop.is_set():
        n += 1
        body = {
            "text": f"Reply with one word: OK. n={n} sid={session}",
            "sessionId": session,
            "maxTokens": 8,
            "enableGraphSelector": False,
        }
        elapsed, status, doc = http_json(base + "/api/chat", method="POST", body=body, timeout=timeout)
        stats.add("/api/chat", classify(status, doc), elapsed)
        if stop.wait(interval):
            break


def write_json(path: str, obj: dict) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="http://127.0.0.1:5081")
    p.add_argument("--hours", type=float, default=3.0)
    p.add_argument("--chat-users", type=int, default=4)
    p.add_argument("--poll-users", type=int, default=4)
    p.add_argument("--chat-interval", type=float, default=8.0)
    p.add_argument("--poll-interval", type=float, default=6.0)
    p.add_argument("--chat-timeout", type=float, default=180.0)
    p.add_argument("--report", default="/tmp/rdk_frontend_multiuser.json")
    p.add_argument("--log-every-sec", type=int, default=1200)
    args = p.parse_args()

    elapsed0, st0, doc0 = http_json(args.base + "/api/system/status", timeout=15)
    print(f"{now_iso()} probe {args.base}/api/system/status status={st0} dt={elapsed0:.2f} ok={doc0.get('ok')}", flush=True)
    if st0 == 0:
        print("FAIL: frontend/gateway not reachable (do not continue)", flush=True)
        return 2

    stats = Stats()
    stop = threading.Event()
    threads: list[threading.Thread] = []
    for i in range(max(0, args.poll_users)):
        t = threading.Thread(target=worker_poll, args=(args.base, stats, stop, args.poll_interval), daemon=True)
        t.start()
        threads.append(t)
    for i in range(max(0, args.chat_users)):
        sid = f"stress-u{i}-{int(time.time())}"
        t = threading.Thread(
            target=worker_chat,
            args=(args.base, stats, stop, sid, args.chat_interval, args.chat_timeout),
            daemon=True,
        )
        t.start()
        threads.append(t)

    deadline = time.time() + args.hours * 3600.0
    next_log = time.time() + args.log_every_sec
    rc = 0
    print(
        f"{now_iso()} start hours={args.hours} chatUsers={args.chat_users} pollUsers={args.poll_users}",
        flush=True,
    )
    try:
        while time.time() < deadline:
            time.sleep(5)
            snap = stats.snapshot()
            if snap["counts"].get("down", 0) >= 8 and (snap["lastOkAgeSec"] or 0) > 90:
                print(f"{now_iso()} FAIL processes look down {snap}", flush=True)
                rc = 2
                break
            if time.time() >= next_log:
                print(f"{now_iso()} progress {json.dumps(snap, ensure_ascii=False)}", flush=True)
                write_json(args.report, {"at": now_iso(), "progress": snap})
                next_log = time.time() + args.log_every_sec
    except KeyboardInterrupt:
        print(f"{now_iso()} interrupted", flush=True)
        rc = 130
    stop.set()
    for t in threads:
        t.join(timeout=2)
    snap = stats.snapshot()
    verdict = "FAIL" if rc not in (0, 130) else "PASS"
    if rc == 0 and snap["counts"].get("ok", 0) == 0 and snap["counts"].get("busy", 0) == 0:
        verdict = "FAIL"
        rc = 2
    out = {"at": now_iso(), "verdict": verdict, "final": snap, "base": args.base}
    write_json(args.report, out)
    print(f"{now_iso()} {verdict} {json.dumps(out, ensure_ascii=False)}", flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
