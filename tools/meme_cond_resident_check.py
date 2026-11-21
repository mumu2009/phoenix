"""Resident conditional server, paths fixed before the run.

One process loads the model once. Two requests then use the same
decide() and the same threshold 0.2818081893704152.

Request 1: "a note pops up on the morning of the chosen day"
  profiles: emotion, instinct, mission, self, calendar
  required path: calendar

Request 2: "the river stone is cold under the violet willow"
  same profiles
  required path: empty

A different path is a failure. The threshold is not changed.
"""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import meme_cond_train as cond
import meme_pair_train as pair

PYTHON = ROOT / "runtime_store" / "intent_train_venv" / "Scripts" / "python.exe"
HOST = "127.0.0.1"
PORT = 8107
HIT = "a note pops up on the morning of the chosen day"
PROSE = "the river stone is cold under the violet willow"


def profiles() -> list[dict]:
    return [{"id": row["id"], "text": row["profile"]} for row in cond.candidates()]


def ask(sentence: str) -> dict:
    payload = json.dumps({"description": sentence, "profiles": profiles()}) + "\n"
    sock = socket.create_connection((HOST, PORT), timeout=120)
    sock.settimeout(120)
    sock.sendall(payload.encode("utf-8"))
    buf = b""
    while b"\n" not in buf:
        chunk = sock.recv(65536)
        if not chunk:
            break
        buf += chunk
    sock.close()
    return json.loads(buf.decode("utf-8").splitlines()[0])


def main() -> int:
    log_path = ROOT / "runtime_store" / "models" / "meme_pair" / "resident_check.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_file = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen(
        [str(PYTHON), str(ROOT / "tools" / "meme_cond_resident.py")],
        cwd=str(ROOT),
        stdout=subprocess.DEVNULL,
        stderr=log_file,
    )
    ready = False
    deadline = time.time() + 180
    err = ""
    while time.time() < deadline:
        if proc.poll() is not None:
            log_file.flush()
            err = log_path.read_text(encoding="utf-8", errors="replace")
            print("FAIL cond-resident server-exit", proc.returncode, err[-400:])
            return 1
        log_file.flush()
        err = log_path.read_text(encoding="utf-8", errors="replace")
        if "listening" in err:
            ready = True
            break
        time.sleep(0.5)
    if not ready:
        proc.kill()
        print("FAIL cond-resident not-listening")
        return 1
    try:
        first = ask(HIT)
        second = ask(PROSE)
    except OSError as exc:
        proc.kill()
        print("FAIL cond-resident io", exc)
        return 1
    finally:
        proc.kill()
    ok = first.get("path") == "calendar" and second.get("path") == ""
    print(
        "INFO hit",
        first.get("path"),
        first.get("margin"),
        "prose",
        second.get("path"),
        second.get("margin"),
    )
    if "loaded threshold" not in err:
        print("FAIL cond-resident no-load-line")
        return 1
    if ok:
        print("PASS cond-resident")
        return 0
    print("FAIL cond-resident")
    return 1


if __name__ == "__main__":
    sys.exit(main())
