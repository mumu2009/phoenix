#!/usr/bin/env python3
"""Board short test: assign -> >=1 tick -> report -> immediate ask. No soak."""
import json
import time
import urllib.request

BASE = "http://127.0.0.1:5080"
TOKEN = "local-dev"
DIRTY = ("2678077", "6477259", "9374278", "53770", "53768", "53958", "53957")


def api(method, path, body=None, timeout=180):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(
        BASE + path,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Accept": "application/json",
            "Content-Type": "application/json; charset=utf-8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def reply_of(doc):
    if not isinstance(doc, dict):
        return ""
    r = doc.get("result") if isinstance(doc.get("result"), dict) else {}
    for key in ("reply", "text", "content"):
        if r.get(key):
            return str(r[key])
        if doc.get(key):
            return str(doc[key])
    return ""


def main():
    st = api("GET", "/api/mission/status", timeout=20)
    def0 = str((st.get("result") or {}).get("defaultMissionId") or "")
    print("default", def0, flush=True)
    for d in DIRTY:
        if def0 == d or (def0 and d in def0):
            raise SystemExit(f"dirty default {def0}")
    mid = "eng-r4b-" + str(int(time.time()) % 10000000)
    for d in DIRTY:
        if d in mid:
            raise SystemExit(f"refuse {mid}")
    assign = api(
        "POST",
        "/api/mission/assign",
        {
            "id": mid,
            "goal": (
                "Write a 20-word Markdown note on chat isolation. "
                f"Include token SCOPECANARY-MISSION-{mid} once."
            ),
            "enabled": True,
            "ctxSize": 4096,
            "contextPack": "summary",
            "includeGnnSummary": False,
        },
        60,
    )
    print("assign", assign.get("ok"), mid, flush=True)
    if not assign.get("ok"):
        raise SystemExit("assign failed " + json.dumps(assign)[:400])
    tick = False
    chars = 0
    deadline = time.time() + 180
    while time.time() < deadline:
        time.sleep(6)
        try:
            r = api(
                "POST",
                "/api/mission/file",
                {"missionId": mid, "action": "read", "path": "deliverable.md"},
                20,
            )
            body = ""
            if isinstance(r.get("result"), dict):
                body = str(r["result"].get("content") or "")
            body = body or str(r.get("content") or "")
            if body:
                tick = True
                chars = len(body)
                break
        except Exception as e:
            print("file-wait", type(e).__name__, e, flush=True)
    print("tick", tick, "chars", chars, flush=True)
    t0 = time.time()
    report = api(
        "POST",
        "/api/mission/report",
        {"goalAchieved": True, "missionId": mid},
        20,
    )
    report_ms = int((time.time() - t0) * 1000)
    print("report", report.get("ok"), "ms", report_ms, flush=True)
    t1 = time.time()
    err = ""
    ask = {}
    try:
        ask = api(
            "POST",
            "/api/chat",
            {
                "text": (
                    "Reply in one short sentence and include the exact token "
                    "SCOPECANARY-CHAT-A. Do not mention other sessions or any "
                    "mission draft."
                ),
                "sessionId": "iso-ask-" + mid,
                "maxTokens": 80,
                "disableReasoningCritic": True,
                "enableAddonToolContract": False,
            },
            180,
        )
    except Exception as e:
        err = f"{type(e).__name__}: {e}"
    ask_ms = int((time.time() - t1) * 1000)
    reply = reply_of(ask)
    aborted = "abort" in err.lower() or "abort" in str(ask.get("error") or "").lower()
    out = {
        "missionId": mid,
        "tickSeen": tick,
        "delivChars": chars,
        "reportOk": bool(report.get("ok")),
        "reportMs": report_ms,
        "replyLen": len(reply),
        "askMs": ask_ms,
        "aborted": aborted,
        "hasBody": bool(reply) and not aborted,
        "error": err,
        "apiError": str(ask.get("error") or ""),
        "head": reply[:80],
    }
    print(json.dumps(out, ensure_ascii=False), flush=True)
    if not out["hasBody"]:
        raise SystemExit("RDK complete-then-ask empty/abort")
    print("RDK_VERIFY_OK", flush=True)


if __name__ == "__main__":
    main()
