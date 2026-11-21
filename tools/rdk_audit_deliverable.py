#!/usr/bin/env python3
"""Audit mission deliverable quality after long run."""
import json
import re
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


def mission_deliverable() -> tuple[str, int, int | str, int | str, bool | None]:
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
    text = mission.get("deliverable") or ""
    return (
        text,
        len(text),
        au.get("iteration", "?"),
        loop.get("tickCount", "?"),
        loop.get("running"),
    )


def degenerate_repeat_score(text: str, window: int = 80) -> list[str]:
    issues = []
    if not text:
        return ["empty deliverable"]
    # repeated identical lines
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    from collections import Counter
    c = Counter(lines)
    dupes = [(ln, n) for ln, n in c.items() if n >= 3 and len(ln) > 20]
    dupes.sort(key=lambda x: -x[1])
    for ln, n in dupes[:5]:
        issues.append(f"repeated_line x{n}: {ln[:70]!r}")
    # meta pollution
    for p in ("[llm-error]", "[cache]", "[tool:", "JSON {", '"arousal"'):
        if p in text:
            issues.append(f"meta_pollution: contains {p!r}")
    # tail repetition heuristic
    tail = text[-window:] if len(text) > window else text
    words = tail.split()
    if len(words) >= 12 and len(set(words)) <= max(4, len(words) // 3):
        issues.append(f"degenerate_tail: {tail[-120:]!r}")
    return issues


def main() -> int:
    text, n, it, ticks, running = mission_deliverable()
    print(f"deliverable_len={n} iteration={it} tick_count={ticks} running={running}")
    if ticks and isinstance(ticks, int) and ticks > 0:
        print(f"avg_chars_per_tick={n / ticks:.1f}")
    issues = degenerate_repeat_score(text)
    if issues:
        print("ISSUES:")
        for i in issues:
            print(f"  - {i}")
    else:
        print("quality=OK (no obvious repetition/meta pollution)")
    print("\n--- HEAD (600) ---")
    print(text[:600])
    print("\n--- TAIL (800) ---")
    print(text[-800:])
    return 1 if issues else 0


if __name__ == "__main__":
    sys.exit(main())
