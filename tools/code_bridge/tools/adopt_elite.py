#!/usr/bin/env python3
"""adoptElite gate for the ShortGoal code bridge.

Only a candidate whose FULL build passes AND whose independent A1-style B
evaluation passes may be adopted. Everything else is retained as an experiment.
Adoption here means "eligible for a future merge review"; it never writes to the
live production tree. This replaces the comment-only adoptElite reference.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path

# This file lives at <bridge_root>/tools/adopt_elite.py; never hardcode a
# bridge root here.  PRODUCTION_ROOT is only a refusal guard: evidence pointing
# into the production tree is rejected, never read as a candidate.
ROOT = Path(__file__).resolve().parents[1]
MODEL = "deepseek-v4.1-flash-1214"
PRODUCTION_ROOT = Path(r"E:\079\v6.0Alixander")


def _is_under(p: Path, root: Path) -> bool:
    try:
        Path(p).resolve().relative_to(Path(root).resolve())
        return True
    except Exception:
        return False


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load(path: Path):
    if not path or not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return None


def evaluate(build_path: Path, b_path: Path | None):
    reasons = []
    build = load(build_path)
    b = load(b_path)
    build_ok = False
    b_ok = False

    if not build:
        reasons.append("BUILD_EVIDENCE_MISSING_OR_INVALID")
    else:
        if build.get("kind") != "code_bridge_candidate_build":
            reasons.append("BUILD_EVIDENCE_WRONG_KIND")
        if not build.get("ok") or int(build.get("rc", 1)) != 0:
            reasons.append("BUILD_NOT_OK")
        exe = Path(str(build.get("exe", "")))
        if not exe.is_file():
            reasons.append("BUILD_EXE_MISSING")
        else:
            if build.get("exe_sha256") != sha256(exe):
                reasons.append("BUILD_EXE_HASH_MISMATCH")
        if not build.get("log") or not Path(build["log"]).is_file():
            reasons.append("BUILD_LOG_MISSING")
        if str(build.get("exe", "")).lower().startswith(
                r"e:\079\v6.0alixander\phoenix"):
            reasons.append("BUILD_EXE_IS_PRODUCTION_PATH")
        if build.get("exe") and _is_under(Path(str(build["exe"])), PRODUCTION_ROOT):
            reasons.append("BUILD_EXE_IS_PRODUCTION_PATH")
        if build.get("workspace") and _is_under(
                Path(str(build["workspace"])), PRODUCTION_ROOT):
            reasons.append("BUILD_WORKSPACE_IS_PRODUCTION_PATH")
        build_ok = not any(r.startswith("BUILD_") for r in reasons)

    if not b:
        reasons.append("B_EVIDENCE_NOT_RUN")
    else:
        if b.get("kind") != "B_EVALUATION":
            reasons.append("B_EVIDENCE_WRONG_KIND")
        if b.get("model") != MODEL or b.get("model_pin") != MODEL:
            reasons.append("B_MODEL_PIN_NOT_1214")
        target = int(b.get("target_pairs") or 0)
        valid = int(b.get("valid_pairs") or 0)
        if target < 4 or valid < 4 or valid < target:
            reasons.append("B_VALID_PAIRS_BELOW_4")
        if not b.get("order_control"):
            reasons.append("B_ORDER_CONTROL_MISSING")
        if not b.get("no_a_calls_during_b"):
            reasons.append("B_A_CALLS_DURING_B")
        if not b.get("no_provider_error"):
            reasons.append("B_PROVIDER_ERROR_PRESENT")
        if not b.get("no_model_violation"):
            reasons.append("B_MODEL_VIOLATION")
        if not b.get("passed") or b.get("verdict") != "KEEP":
            reasons.append("B_NOT_KEEP")
        if build and b.get("candidate_build_sha256") != build.get("exe_sha256"):
            reasons.append("B_BUILD_HASH_MISMATCH")
        if not b.get("evidence_files"):
            reasons.append("B_EVIDENCE_FILES_MISSING")
        b_ok = not any(r.startswith("B_") for r in reasons)

    adopted = build_ok and b_ok
    return {
        "kind": "adoptElite_decision",
        "evaluated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "build_ok": build_ok,
        "b_ok": b_ok,
        "adopted": adopted,
        "status": "adopted_for_merge_review" if adopted else "experiment",
        "reasons": reasons,
        "production_merge": False,
        "production_path_touched": False,
        "build_evidence": str(build_path) if build_path else None,
        "b_evidence": str(b_path) if b_path else None,
        "build_exe_sha256": (build or {}).get("exe_sha256"),
    }


def self_test():
    """Gate logic fixtures only; never a candidate and never a mainline."""
    results = []
    with tempfile.TemporaryDirectory(prefix="adoptelite_") as td:
        d = Path(td)
        exe = d / "phoenix_main.exe"
        exe.write_bytes(b"fixture-binary-not-phoenix")
        log = d / "build.log"
        log.write_text("fixture build log\n", encoding="utf-8")
        good_build = {
            "kind": "code_bridge_candidate_build", "ok": True, "rc": 0,
            "exe": str(exe), "exe_sha256": sha256(exe), "log": str(log),
        }
        bad_build = dict(good_build, ok=False, rc=1)
        good_b = {
            "kind": "B_EVALUATION", "model": MODEL, "model_pin": MODEL,
            "target_pairs": 4, "valid_pairs": 4, "order_control": True,
            "no_a_calls_during_b": True, "no_provider_error": True,
            "no_model_violation": True, "passed": True, "verdict": "KEEP",
            "candidate_build_sha256": sha256(exe),
            "evidence_files": ["fixture-only"],
        }
        bad_b = dict(good_b, candidate_build_sha256="0" * 64)
        cases = [
            ("build_ok_no_b", good_build, None, False),
            ("build_fail_b_pass", bad_build, good_b, False),
            ("build_ok_b_pass", good_build, good_b, True),
            ("b_hash_mismatch", good_build, bad_b, False),
        ]
        for name, bu, be, expect in cases:
            bp = d / f"{name}_build.json"
            ep = d / f"{name}_b.json"
            bp.write_text(json.dumps(bu), encoding="utf-8")
            if be is not None:
                ep.write_text(json.dumps(be), encoding="utf-8")
            dec = evaluate(bp, ep if be is not None else d / "missing_b.json")
            ok = dec["adopted"] == expect
            results.append({"case": name, "expected_adopted": expect,
                            "got_adopted": dec["adopted"], "status": dec["status"],
                            "reasons": dec["reasons"], "ok": ok})
    return {"kind": "adoptElite_self_test", "ok": all(r["ok"] for r in results),
            "cases": results, "note": "fixtures only; not a candidate or B result"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", default=str(ROOT / "evidence" / "mvp_candidate_build.json"))
    ap.add_argument("--b-eval", default="")
    ap.add_argument("--out", default=str(ROOT / "evidence" / "mvp_adoption.json"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        res = self_test()
        out = (ROOT / "evidence" / "adoptelite_self_test.json")
        out.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n",
                       encoding="utf-8")
        print(json.dumps(res, ensure_ascii=False), flush=True)
        return 0 if res["ok"] else 1
    dec = evaluate(Path(a.build), Path(a.b_eval) if a.b_eval else None)
    dec["mode"] = "B_gate"
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(dec, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(json.dumps(dec, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
