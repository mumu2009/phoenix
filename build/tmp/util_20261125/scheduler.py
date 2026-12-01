#!/usr/bin/env python3
"""util_20261125/scheduler.py -- VRAM-tier-aware job scheduler (prototype).

Design contract (doc/v10.1/memory_and_scheduler.md):

  1. Detect the card's VRAM with `vram_tier.exe` (cuDeviceTotalMem_v2 + NVML;
     no allocation probe) and pick a tier: 6G / 8G / 12G / 24G.
  2. Every job class declares a VRAM need and a GPU-time weight.  Classes are
     strictly prioritised:  RSI drill > W2/W3 training > W1 extraction >
     W7 RAG > W5 bench.
  3. A class may only start a GPU slice if
         free_vram - need >= 1024 MiB            (never exceed free-1GB)
     and need <= the class's cap for the detected tier.
     If either test fails the class does NOT retry, does NOT shrink the guard:
     it degrades to its CPU fallback (or idles).  Idling is always preferred
     to a "just fits" allocation -- that allocation is what TDRs a WDDM box.
  4. GPU-capable classes share the card by weighted deficit round robin
     (WDRR).  Credit_i += weight_i * dt; a unit costs its measured GPU time.
     Long-run GPU share therefore converges to weight_i.
  5. `lease` mode spends 0 MiB: the class is served by the already-resident
     VRAM model over HTTP.  On a saturated card (the local 6 GB box) lease is
     the only way to raise utilisation without a new allocation.

Shipped default (v10.1 maintenance 2026-12-01): the GPU weight sum is 0.85
(rsi 0.68 + w7 0.17), the highest value that passed the T3.1 gate
(doc/v10.1/arch_experiments_20261127.md: util mean 86.65 %, 79.04 GPU-s,
health p95 25.3 ms, VRAM +21 MiB, 0 TDR).  The older 0.52 table is kept
only as the historical run-A demo in doc/v10.1/memory_and_scheduler.md.

CLI:
  python scheduler.py detect
  python scheduler.py plan --tier auto --free auto --at 22.5
  python scheduler.py selftest
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass, asdict

GUARD_MIB = 1024

# --------------------------------------------------------------------------
# Tier table.  `class_cap` is the ceiling for ONE class of that job type on
# that tier; `budget_mib` is total usable by the scheduler (total - 1 GiB).
# A cap of 0 with mode="lease" means "no dedicated slice on this tier; use the
# resident model".  Sum(class_cap) + guard <= total by construction.
# --------------------------------------------------------------------------
TIERS = {
    "6G": {
        "total_mib": 6144, "guard_mib": GUARD_MIB, "budget_mib": 5120,
        "note": "local box; resident 8B holds ~5.8 GiB, so slices are ~always refused",
        "class_cap": {"rsi": 1536, "w23": 1024, "w1": 512, "w7": 0, "w5": 0},
    },
    "8G": {
        "total_mib": 8192, "guard_mib": GUARD_MIB, "budget_mib": 7168,
        "note": "rented 8 GiB tier; one 8B Q4 resident, small slices still tight",
        "class_cap": {"rsi": 2560, "w23": 2048, "w1": 1024, "w7": 0, "w5": 0},
    },
    "12G": {
        "total_mib": 12288, "guard_mib": GUARD_MIB, "budget_mib": 11264,
        "note": "rented 12 GiB tier; resident 8B + one 2-3 GiB slice",
        "class_cap": {"rsi": 3584, "w23": 3072, "w1": 1536, "w7": 2048, "w5": 512},
    },
    "24G": {
        "total_mib": 24576, "guard_mib": GUARD_MIB, "budget_mib": 23552,
        "note": "24 GiB tier; everything can own a slice, W7 may prefer lease",
        "class_cap": {"rsi": 7168, "w23": 7168, "w1": 3072, "w7": 3072, "w5": 1536},
    },
}


@dataclass(frozen=True)
class JobClass:
    key: str
    title: str
    prio: int
    weight: float          # share of the contended GPU resource
    mode: str              # "lease" | "slice" | "cpu"
    vram_mib: int          # declared slice size (0 for lease/cpu)
    window: tuple          # (start_hour, end_hour), wraps midnight
    est_unit_s: float      # measured/expected GPU seconds for one unit
    cpu_fallback: bool     # may run degraded on CPU when the GPU is refused
    cpu_threads: int       # CPU thread budget (differential on the CPU side)


# Priorities are strict: a higher-priority class preempts at unit boundaries.
# v10.1 maintenance 2026-12-01: shipped default = GPU weight sum 0.85
# (rsi 0.68 + w7 0.17).  Only the two GPU-capable lease classes changed; the
# slice classes stay at their declared caps (refused on the 6G box) and W5
# stays on CPU.  This is the rental scheduler prototype: no production effect.
CLASSES = [
    JobClass("rsi", "RSI drill",       100, 0.68, "lease",    0, (0, 24),  1.1, True, 8),
    JobClass("w23", "W2/W3 training",   80, 0.25, "slice", 2048, (20, 8),  8.0, True, 6),
    JobClass("w1",  "W1 extraction",    60, 0.15, "slice",  512, (18, 8),  2.0, True, 4),
    JobClass("w7",  "W7 RAG",           40, 0.17, "lease",    0, (0, 24),  3.0, True, 2),
    JobClass("w5",  "W5 bench",         20, 0.08, "cpu",      0, (22, 6),  1.5, True, 2),
]
BY_KEY = {c.key: c for c in CLASSES}


def in_window(hour: float, window: tuple) -> bool:
    start, end = window
    if start == end:
        return True
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


def guard_ok(free_mib: int, need_mib: int, guard_mib: int = GUARD_MIB) -> tuple:
    """The one rule: allocation must leave >= 1 GiB free.  Returns (ok, left)."""
    left = free_mib - need_mib
    return (left >= guard_mib, left)


def plan(tier: str, free_mib: int, at_hour: float, resident_ok: bool = True) -> dict:
    """Decide what each class may do right now.  Pure function, no side effects."""
    t = TIERS[tier]
    caps = t["class_cap"]
    rows, granted_mib, refused = [], 0, []
    for c in sorted(CLASSES, key=lambda x: -x.prio):
        cap = caps[c.key]
        row = {
            "key": c.key, "title": c.title, "prio": c.prio, "weight": c.weight,
            "mode": c.mode, "requested_mib": c.vram_mib, "cap_mib": cap,
            "window": list(c.window), "verdict": None, "reason": None,
            "free_mib": free_mib, "left_after_mib": None,
        }
        if not in_window(at_hour, c.window):
            row["verdict"] = "defer_window"
            row["reason"] = (f"outside window {c.window[0]:02d}:00-{c.window[1]:02d}:00 "
                             f"(now {at_hour:.1f}h)")
            rows.append(row)
            continue

        if c.mode == "lease":
            if resident_ok:
                row["verdict"] = "lease"
                row["reason"] = ("served by resident VRAM model: 0 MiB new VRAM, "
                                 "bounded by lease slots")
            else:
                row["verdict"] = "idle"
                row["reason"] = "resident model unhealthy and lease needs no slice; idle"
            rows.append(row)
            continue

        if c.mode == "cpu":
            row["verdict"] = "cpu"
            row["reason"] = "CPU-only class; no VRAM requested"
            rows.append(row)
            continue

        # mode == "slice"
        need = c.vram_mib
        if cap < need:
            row["verdict"] = "cpu_fallback" if c.cpu_fallback else "idle"
            row["reason"] = (f"tier {tier} class cap {cap} MiB < declared need {need} MiB; "
                             + ("degraded to CPU" if c.cpu_fallback else "idle"))
            refused.append(row)
            rows.append(row)
            continue
        ok, left = guard_ok(free_mib, need)
        row["left_after_mib"] = left
        if not ok:
            row["verdict"] = "cpu_fallback" if c.cpu_fallback else "idle"
            row["reason"] = (f"free {free_mib} - need {need} = {left} MiB < guard "
                             f"{GUARD_MIB} MiB -> refuse slice, "
                             + ("degrade to CPU" if c.cpu_fallback else "idle"))
            refused.append(row)
            rows.append(row)
            continue
        row["verdict"] = "run_slice"
        row["reason"] = (f"free {free_mib} - need {need} = {left} MiB >= guard "
                         f"{GUARD_MIB} MiB")
        granted_mib += need
        rows.append(row)

    return {
        "tier": tier,
        "total_mib": t["total_mib"],
        "budget_mib": t["budget_mib"],
        "guard_mib": GUARD_MIB,
        "free_mib": free_mib,
        "at_hour": at_hour,
        "resident_ok": resident_ok,
        "granted_slice_mib": granted_mib,
        "refused": [r["key"] for r in refused],
        "classes": rows,
    }


class Wdrr:
    """Weighted deficit round robin over GPU-capable classes."""

    def __init__(self, classes=None, weights=None):
        self.classes = classes or [c for c in CLASSES if c.mode != "cpu"]
        self.credit = {c.key: 0.0 for c in self.classes}
        self.served = {c.key: 0.0 for c in self.classes}
        if weights:
            self.weights = dict(weights)
        else:
            self.weights = {c.key: c.weight for c in self.classes}

    def tick(self, dt: float):
        for k in self.credit:
            self.credit[k] += self.weights[k] * dt

    def eligible(self, pending: dict, guard_row: dict):
        """Highest-priority eligible class: pending work, credit, guard-permitted.

        Credit is charged with the unit's measured GPU seconds, so this rule
        makes long-run GPU share converge to weight_i (a class that has spent
        more than its share has negative credit and waits).
        """
        for c in sorted(self.classes, key=lambda x: -x.prio):
            if pending.get(c.key, 0) <= 0:
                continue
            if self.credit[c.key] < 0.0:
                continue
            row = guard_row.get(c.key)
            if row and row["verdict"] not in ("run_slice", "lease"):
                continue
            return c
        return None

    def charge(self, key: str, used_s: float):
        self.credit[key] -= used_s
        self.served[key] += used_s


def detect(exe: str = "vram_tier.exe") -> dict:
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, exe)
    p = subprocess.run([path], capture_output=True, text=True, timeout=20)
    if p.returncode != 0 or not p.stdout.strip():
        raise RuntimeError(f"vram_tier failed rc={p.returncode}: {p.stderr.strip()[:300]}")
    return json.loads(p.stdout.strip().splitlines()[0])


def _selftest() -> int:
    fails = []
    def chk(name, cond):
        (print(f"PASS {name}") if cond else fails.append(name))

    ok, left = guard_ok(118, 2048);    chk("free118+need2048 refused", (not ok) and left == -1930)
    ok, left = guard_ok(4000, 2048);   chk("free4000+need2048 allowed (left1952)", ok and left == 1952)
    ok, left = guard_ok(3071, 2048);   chk("boundary 1023 refused", (not ok) and left == 1023)
    ok, left = guard_ok(3072, 2048);   chk("boundary 1024 allowed", ok and left == 1024)
    chk("sum caps + guard <= total for every tier",
        all(sum(t["class_cap"].values()) + t["guard_mib"] <= t["total_mib"]
            for t in TIERS.values()))
    p6 = plan("6G", 118, 22.5)
    chk("6G w23 refused by cap", next(r for r in p6["classes"] if r["key"] == "w23")["verdict"] == "cpu_fallback")
    chk("6G w1 refused by guard", next(r for r in p6["classes"] if r["key"] == "w1")["verdict"] == "cpu_fallback")
    chk("6G rsi leases", next(r for r in p6["classes"] if r["key"] == "rsi")["verdict"] == "lease")
    p12 = plan("12G", 11000, 22.5)
    chk("12G w23 slice allowed", next(r for r in p12["classes"] if r["key"] == "w23")["verdict"] == "run_slice")
    p24 = plan("24G", 23000, 14.0)
    chk("24G daytime w23 deferred", next(r for r in p24["classes"] if r["key"] == "w23")["verdict"] == "defer_window")
    w = Wdrr()
    for _ in range(100):
        w.tick(0.1)
    chk("wdrr credits track shipped weights (GPU sum 0.85)",
        abs(w.credit["rsi"] / w.credit["w7"] - 0.68 / 0.17) < 1e-9 and
        abs(sum(c.weight for c in CLASSES if c.mode == "lease") - 0.85) < 1e-9)
    print("\nSELFTEST", "OK" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("detect")
    pp = sub.add_parser("plan")
    pp.add_argument("--tier", default="auto")
    pp.add_argument("--free", default="auto")
    pp.add_argument("--at", default="now")
    pp.add_argument("--tier-json", default="results/tier.json")
    sub.add_parser("selftest")

    a = ap.parse_args()
    if a.cmd == "selftest":
        return _selftest()

    det = detect()
    tier = det["tier"] if a.tier == "auto" else a.tier
    free = det["free_mib"] if a.free == "auto" else int(a.free)
    hour = (time.localtime().tm_hour + time.localtime().tm_min / 60.0) if a.at == "now" else float(a.at)

    if a.cmd == "detect":
        print(json.dumps(det, indent=2))
        return 0

    p = plan(tier, free, hour)
    print(json.dumps(p, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
