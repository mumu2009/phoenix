#!/usr/bin/env python3
"""Poll deliverable growth until target ticks or timeout."""
import json
import sys
import time
import urllib.request

GW = "http://127.0.0.1:5080"
UI = "http://127.0.0.1:5081"


def get(url: str, path: str) -> dict:
    with urllib.request.urlopen(url + path, timeout=60) as r:
        return json.loads(r.read())


def post(url: str, path: str, payload: dict) -> dict:
    req = urllib.request.Request(
        url + path,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def snapshot() -> tuple[int, int | str, bool | None, int | str]:
    au = get(GW, "/api/cognition/autonomy/status")["result"]
    lp = post(GW, "/api/cognition/autonomy/loop", {"action": "status"})
    loop = lp.get("result") or {}
    ms = get(UI, "/api/mission/status")["result"]
    missions = ms.get("missions") or []
    if missions:
        mission = (missions[0].get("stats") or {}).get("mission") or {}
    else:
        mission = (ms.get("stats") or {}).get("mission") or {}
    deliv = mission.get("deliverable") or ""
    return (
        len(deliv),
        au.get("iteration", "?"),
        loop.get("running"),
        loop.get("tickCount", "?"),
    )


def main() -> int:
    poll_sec = float(sys.argv[1]) if len(sys.argv) > 1 else 60.0
    minutes = float(sys.argv[2]) if len(sys.argv) > 2 else 90.0
    min_growth_events = int(sys.argv[3]) if len(sys.argv) > 3 else 2

    deadline = time.time() + minutes * 60.0
    last_len = -1
    growth_events = 0
    print(f"watch poll={poll_sec}s minutes={minutes} need_growth={min_growth_events}")

    while time.time() < deadline:
        d, it, running, ticks = snapshot()
        grew = d - last_len if last_len >= 0 else 0
        if grew > 0:
            growth_events += 1
            print(f"[GROWTH +{grew}] events={growth_events} iter={it} ticks={ticks} deliv={d}")
        else:
            print(f"poll iter={it} ticks={ticks} running={running} deliv={d} growth_events={growth_events}")
        last_len = d
        if growth_events >= min_growth_events and ticks not in ("?", 0, 1) and isinstance(ticks, int) and ticks >= min_growth_events:
            print(f"OK: {growth_events} growth events, tick_count={ticks}")
            return 0
        time.sleep(poll_sec)

    print(f"TIMEOUT: growth_events={growth_events} last_deliv={last_len}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
