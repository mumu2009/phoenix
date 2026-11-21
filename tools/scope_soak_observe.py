#!/usr/bin/env python3
"""One-shot observe of host+RDK isolation soaks. Never hits llama /health."""
from __future__ import annotations

import json
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DIRTY = {
    "2678077",
    "6477259",
    "9374278",
    "main45-helios",
    "main45-ops",
    "scope-soak-2429",
    "eng-fix-15737",
    "eng-fix-rdk-16030",
}
STORE = Path(__file__).resolve().parents[1] / "runtime_store"


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get(url: str, token: str = "", timeout: float = 20.0):
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", errors="replace"))


def file_read(base: str, mid: str, token: str = "") -> str:
    data = json.dumps({"action": "read", "path": "deliverable.md", "missionId": mid}).encode()
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"{base}/api/mission/file", data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            doc = json.loads(r.read().decode("utf-8", errors="replace"))
    except Exception:
        return ""
    if doc.get("content"):
        return str(doc["content"])
    res = doc.get("result") if isinstance(doc.get("result"), dict) else {}
    return str(res.get("content") or "")


def side(name: str, base: str, token: str = "") -> dict:
    out = {"name": name, "base": base, "t": now(), "ok": False}
    try:
        msn = get(f"{base}/api/mission/status", token)
        cog = get(f"{base}/api/cognition/autonomy/status", token)
    except Exception as e:
        out["error"] = str(e)
        return out
    res = msn.get("result") or {}
    ids = [str(m.get("id")) for m in (res.get("missions") or []) if m.get("id")]
    dirty = [i for i in ids if i in DIRTY]
    tm = (cog.get("result") or {}).get("trainableMemory") or {}
    keys = [str(k) for k in (tm.get("keys") or [])]
    foreign = [k for k in keys if k.startswith("mission:") and not any(k.endswith(":" + i) or k == f"mission:{i}" for i in ids)]
    mid = str(res.get("defaultMissionId") or (ids[0] if ids else ""))
    body = file_read(base, mid, token) if mid else ""
    out.update(
        {
            "ok": True,
            "missionIds": ids,
            "defaultMissionId": mid,
            "dirtyRunning": dirty,
            "keys": keys,
            "foreignKeys": foreign,
            "delivChars": len(body),
            "delivHead": body[:160],
            "pressure": None,
        }
    )
    for m in res.get("missions") or []:
        if str(m.get("id")) == mid:
            out["pressure"] = (m.get("stats") or {}).get("pressure")
    return out


def report_tail(name: str) -> dict:
    path = STORE / name
    if not path.is_file():
        return {"missing": True, "path": str(path)}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        return {"error": str(e), "path": str(path)}
    keep = (
        "retest",
        "previousVerdict",
        "label",
        "phase",
        "t",
        "startedUtc",
        "missionId",
        "verdict",
        "engineeringStop",
        "leak",
        "chatCounts",
        "immediateAsk",
        "immediateAskNotBusy",
        "deliverableChars",
        "canarySeen",
        "live",
    )
    return {k: doc.get(k) for k in keep if k in doc}


def main() -> None:
    snap = {
        "t": now(),
        "retest": True,
        "host": side("host", "http://127.0.0.1:5080", "local-dev"),
        "rdk": {"name": "rdk", "note": "do-not-hit-board-over-wifi; use SSH fetch"},
        "hostReport": report_tail("host_scope_soak_2h_retest3.json"),
        "rdkReport": report_tail("rdk_scope_soak_3h_retest3.json"),
    }
    path = STORE / "scope_soak_observe.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(snap, ensure_ascii=False) + "\n")
    print(json.dumps(snap, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
