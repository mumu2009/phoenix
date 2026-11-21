#!/usr/bin/env python3
"""20-min observe loop until both retest10 soaks exit. No llama /health."""
from __future__ import annotations

import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / "runtime_store"
OBSERVE = ROOT / "tools" / "scope_soak_observe_retest10.py"
DONE = STORE / "scope_soak_retest10_watch_done.json"


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_report(name: str) -> dict:
    path = STORE / name
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def main() -> int:
    ticks = 0
    while True:
        ticks += 1
        print(f"[watch] tick={ticks} t={now()}", flush=True)
        try:
            subprocess.run(["python", str(OBSERVE)], cwd=str(ROOT), timeout=90, check=False)
        except Exception as e:
            print(f"[watch] observe-fail {e}", flush=True)
        host = load_report("host_scope_soak_2h_retest10.json")
        rdk = load_report("rdk_scope_soak_3h_retest10.json")
        host_done = bool(host.get("endedUtc")) and not host.get("live")
        rdk_done = bool(rdk.get("endedUtc")) and not rdk.get("live")
        print(
            json.dumps(
                {
                    "t": now(),
                    "ticks": ticks,
                    "hostPhase": host.get("phase") or host.get("verdict"),
                    "hostLive": host.get("live"),
                    "hostEnded": host.get("endedUtc"),
                    "rdkPhase": rdk.get("phase") or rdk.get("verdict"),
                    "rdkLive": rdk.get("live"),
                    "rdkEnded": rdk.get("endedUtc"),
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
        if host_done and rdk_done:
            DONE.write_text(
                json.dumps(
                    {
                        "t": now(),
                        "ticks": ticks,
                        "hostEnded": host.get("endedUtc"),
                        "rdkEnded": rdk.get("endedUtc"),
                        "hostVerdict": host.get("verdict"),
                        "rdkVerdict": rdk.get("verdict"),
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            print("[watch] both ended", flush=True)
            return 0
        time.sleep(1200)


if __name__ == "__main__":
    raise SystemExit(main())
