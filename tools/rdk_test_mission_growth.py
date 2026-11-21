#!/usr/bin/env python3
"""Quick mission assign + deliverable growth poll (manual debug)."""
import json
import time
import urllib.request

BASE = "http://127.0.0.1:5081"
GOAL_PATH = "/media/KINGSTON/v6.0Alixander/phoenix/test/intelligence/questionPrompt.txt"


def get(path: str) -> dict:
    with urllib.request.urlopen(f"{BASE}{path}", timeout=60) as r:
        return json.loads(r.read().decode())


def post(path: str, payload: dict) -> dict:
    req = urllib.request.Request(
        f"{BASE}{path}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read().decode())


def mission_snapshot() -> tuple[int, int | str, bool | None, str]:
    au = get("/api/cognition/autonomy/status")["result"]
    ms = get("/api/mission/status")["result"]
    missions = ms.get("missions") or []
    if missions:
        mission = (missions[0].get("stats") or {}).get("mission") or {}
    else:
        mission = (ms.get("stats") or {}).get("mission") or {}
    deliv = mission.get("deliverable") or ""
    lp = post("/api/cognition/autonomy/loop", {"action": "status"})
    loop = lp.get("result") or {}
    return len(deliv), au.get("iteration", "?"), loop.get("running"), deliv


def main() -> None:
    try:
        goal = open(GOAL_PATH, encoding="utf-8").read()
    except FileNotFoundError:
        goal = (
            "Design the Helios Mars station software system. "
            "Write detailed technical chapters covering power, thermal, and autonomy."
        )
        print("WARN: goal file missing, using fallback goal")
    r = post(
        "/api/mission/assign",
        {
            "goal": goal,
            "ctxSize": 4096,
            "contextPack": "full_and_summary",
            "includeGnnSummary": True,
            "pressureMode": "asymptotic",
        },
    )
    mid = (r.get("result") or {}).get("mission", {}).get("id", "?")
    print(f"assign ok mission_id={mid}")

    last = -1
    for i in range(12):
        d, it, loop, _ = mission_snapshot()
        print(f"poll={i} iter={it} deliv={d} loop={loop} delta={d - last if last >= 0 else 0}")
        last = d
        time.sleep(120)


if __name__ == "__main__":
    main()
