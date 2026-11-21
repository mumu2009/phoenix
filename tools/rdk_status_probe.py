#!/usr/bin/env python3
import json
import sys
import urllib.request

UI = "http://127.0.0.1:5081"
GW = "http://127.0.0.1:5080"


def get(url: str, path: str) -> dict:
    with urllib.request.urlopen(url + path, timeout=30) as r:
        return json.loads(r.read())


def post(url: str, path: str, payload: dict) -> dict:
    req = urllib.request.Request(
        url + path,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def main() -> int:
    au = get(GW, "/api/cognition/autonomy/status")["result"]
    lp = post(GW, "/api/cognition/autonomy/loop", {"action": "status"})
    loop = lp.get("result") or {}
    ms = get(UI, "/api/mission/status")["result"]
    missions = ms.get("missions") or []
    if missions:
        mission = (missions[0].get("stats") or {}).get("mission") or {}
        mid = missions[0].get("id", "?")
    else:
        mission = (ms.get("stats") or {}).get("mission") or {}
        mid = ms.get("defaultMissionId", "?")
    deliv = mission.get("deliverable") or ""
    print("mission_id", mid)
    print("iteration", au.get("iteration"))
    print("loop_running", loop.get("running"))
    print("tick_count", loop.get("tickCount"))
    print("deliverable_len", len(deliv))
    print("state", mission.get("state"))
    print("tail", repr(deliv[-160:]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
