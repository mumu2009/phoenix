# 10h goal-mode run over questionaire.txt.
# Records per-module snapshots, gateway log lines, and bug_shooter memory.
# Does not start or stop GPU training.

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = ROOT / "test" / "intelligence" / "questionPrompt.txt"
OUT = ROOT / "runtime_store" / "longrun"
BASE = os.environ.get("PHOENIX_BASE", "http://127.0.0.1:5080")
TOKEN = os.environ.get("PHOENIX_TOKEN", "local-runtime-decode")
HOURS = float(os.environ.get("LONGRUN_HOURS", "10"))
SLICE_SEC = int(os.environ.get("LONGRUN_SLICE_SEC", "900"))
POLL_SEC = int(os.environ.get("LONGRUN_POLL_SEC", "30"))
MIN_FREE_MB = int(os.environ.get("LONGRUN_MIN_FREE_MB", "8192"))


def now_ms():
    return int(time.time() * 1000)


def free_mb():
    try:
        import ctypes

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(stat)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
        return int(stat.ullAvailPhys / (1024 * 1024))
    except Exception:
        return MIN_FREE_MB


def request(method, path, payload=None, timeout=60):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Authorization", "Bearer " + TOKEN)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
            return resp.status, body
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except Exception as exc:
        return 0, str(exc)


def append(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def load_questions():
    text = QUESTIONS.read_text(encoding="utf-8").strip()
    return [text] if text else []


def goal_for(question):
    return (
        "This is one long mission. Work through the task below in order, "
        "chapter by chapter, and keep writing into the workspace until the "
        "document is complete. Do not switch topics.\n\n"
        + question
    )


def assign(question):
    return request(
        "POST",
        "/api/mission/assign",
        {
            "goal": goal_for(question),
            "pressureMode": "linear",
            "painGainPerSec": 1.0 / max(1, int(HOURS * 3600)),
            "maxPain": 1.0,
            "pressureFloor": 0.0,
            "pressureHorizonSec": max(SLICE_SEC, int(HOURS * 3600)),
            "deadlineSec": int(HOURS * 3600) + 600,
        },
        timeout=120,
    )


def stop_mission():
    return request(
        "POST",
        "/api/mission/report",
        {"goalAchieved": False, "reason": "longrun slice rotate"},
        timeout=120,
    )


MODULES = [
    ("mission", "GET", "/api/mission/status"),
    ("self", "GET", "/api/self/status"),
    ("autonomy", "GET", "/api/cognition/autonomy/status"),
    ("summon", "GET", "/api/summon/status"),
    ("safety", "GET", "/api/safety/estop/status"),
]


def snapshot(module_log, question_index, question):
    free = free_mb()
    stamp = now_ms()
    for name, method, path in MODULES:
        status, body = request(method, path, timeout=30)
        append(
            module_log,
            {
                "atMs": stamp,
                "module": name,
                "questionIndex": question_index,
                "freeMb": free,
                "http": status,
                "body": body[:8000],
            },
        )
    shooter = ROOT / "runtime_store" / "bug_shooter_status.json"
    if shooter.exists():
        try:
            status_doc = json.loads(shooter.read_text(encoding="utf-8"))
        except Exception as exc:
            status_doc = {"error": str(exc)}
        append(
            module_log,
            {
                "atMs": stamp,
                "module": "bug_shooter",
                "questionIndex": question_index,
                "freeMb": free,
                "body": status_doc,
            },
        )
    return free


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    questions = load_questions()
    manifest = {
        "startedAtMs": now_ms(),
        "hours": HOURS,
        "sliceSec": SLICE_SEC,
        "questions": len(questions),
        "base": BASE,
        "gpuTrainingLeftAlone": True,
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    module_log = OUT / "modules.jsonl"
    events = OUT / "events.jsonl"
    deadline = time.time() + HOURS * 3600
    question = questions[0]
    stop_status, stop_body = stop_mission()
    append(events, {"atMs": now_ms(), "event": "stop_previous", "http": stop_status, "body": stop_body[:1000]})
    status, body = assign(question)
    append(
        events,
        {
            "atMs": now_ms(),
            "event": "assign",
            "prompt": str(QUESTIONS),
            "http": status,
            "question": question[:240],
            "body": body[:2000],
        },
    )
    while time.time() < deadline:
        free = snapshot(module_log, 0, question)
        if free < MIN_FREE_MB:
            append(events, {"atMs": now_ms(), "event": "memory_guard", "freeMb": free})
        time.sleep(POLL_SEC)
    append(events, {"atMs": now_ms(), "event": "finished", "prompt": str(QUESTIONS)})


if __name__ == "__main__":
    main()
