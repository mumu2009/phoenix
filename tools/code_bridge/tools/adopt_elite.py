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
import os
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


def _as_int(value, default=0):
    try:
        return int(value)
    except Exception:
        return default


def load(path: Path):
    if not path or not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return None


def _parse_choice(content: str):
    if not content:
        return None
    try:
        c = str(json.loads(content).get("choice", "")).strip().upper()
        if c in ("A", "B"):
            return c
    except Exception:
        pass
    return None


def _read_jsonl(path: Path):
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        rows.append(json.loads(line))
    return rows


def _validate_evidence_bundle(b, target_pairs: int, reasons: list):
    """Verify the pair/raw files claimed by B actually exist, match their
    manifest hashes, and are internally consistent.  A hand-written
    `{"evidence_files":["fixture"]}` must never be enough to adopt."""
    files = b.get("evidence_files")
    if not isinstance(files, list) or not files:
        reasons.append("B_EVIDENCE_FILES_MISSING")
        return
    manifest = b.get("evidence_manifest")
    if not isinstance(manifest, list) or not manifest:
        reasons.append("B_EVIDENCE_MANIFEST_MISSING")
        return
    by_path = {}
    for item in manifest:
        if isinstance(item, dict) and item.get("path"):
            by_path[str(Path(str(item["path"])).resolve())] = item

    existing = []
    for entry in files:
        p = Path(str(entry))
        if _is_under(p, PRODUCTION_ROOT):
            reasons.append("B_EVIDENCE_PRODUCTION_PATH")
            continue
        if not p.is_file():
            reasons.append("B_EVIDENCE_FILE_MISSING")
            continue
        meta = by_path.get(str(p.resolve()))
        if meta is None:
            reasons.append("B_EVIDENCE_MANIFEST_MISSING")
            continue
        if meta.get("sha256") != sha256(p):
            reasons.append("B_EVIDENCE_HASH_MISMATCH")
        else:
            try:
                if int(meta.get("bytes")) != p.stat().st_size:
                    reasons.append("B_EVIDENCE_HASH_MISMATCH")
            except Exception:
                reasons.append("B_EVIDENCE_HASH_MISMATCH")
        existing.append(p)

    pair_files = [p for p in existing if p.name.endswith("_pairs.jsonl")]
    raw_files = [p for p in existing if p.name.endswith("_raw.jsonl")]
    if not pair_files:
        reasons.append("B_PAIR_EVIDENCE_MISSING")
    if not raw_files:
        reasons.append("B_RAW_EVIDENCE_MISSING")

    pair_rows = []
    if pair_files:
        try:
            pair_rows = _read_jsonl(pair_files[0])
        except Exception:
            reasons.append("B_PAIR_EVIDENCE_INVALID")
    if pair_files and len(pair_rows) != target_pairs:
        reasons.append("B_PAIR_EVIDENCE_COUNT_MISMATCH")

    valid_rows = wins = 0
    positions = set()
    orders = set()
    pair_by_no = {}
    for idx, rec in enumerate(pair_rows):
        if not isinstance(rec, dict):
            reasons.append("B_PAIR_EVIDENCE_INVALID")
            continue
        pair_by_no[rec.get("pair")] = rec
        order = rec.get("order")
        pos = rec.get("candidate_position")
        orders.add(order)
        positions.add(pos)
        expected_pos = {"candidate_first": "A", "baseline_first": "B"}.get(order)
        if rec.get("pair") != idx + 1 or pos != expected_pos or pos not in ("A", "B"):
            reasons.append("B_PAIR_EVIDENCE_INCONSISTENT")
        if rec.get("ok"):
            valid_rows += 1
            choice = rec.get("choice")
            if choice not in ("A", "B") or rec.get("response_model") != MODEL:
                reasons.append("B_PAIR_EVIDENCE_INCONSISTENT")
            if bool(rec.get("candidate_win")) != (choice == pos):
                reasons.append("B_PAIR_EVIDENCE_INCONSISTENT")
            if rec.get("candidate_win"):
                wins += 1
    if pair_rows:
        if orders != {"candidate_first", "baseline_first"}:
            reasons.append("B_ORDER_CONTROL_EVIDENCE_MISSING")
        if valid_rows != _as_int(b.get("valid_pairs"), -1):
            reasons.append("B_VALID_PAIRS_COUNT_MISMATCH")
        if wins != _as_int(b.get("candidate_wins"), -1):
            reasons.append("B_CANDIDATE_WINS_COUNT_MISMATCH")

    raw_rows = []
    if raw_files:
        try:
            raw_rows = _read_jsonl(raw_files[0])
        except Exception:
            reasons.append("B_RAW_EVIDENCE_INVALID")
    if raw_files:
        raw_by_no = {}
        for rec in raw_rows:
            if isinstance(rec, dict):
                raw_by_no[rec.get("pair")] = rec
        if len(raw_rows) != target_pairs:
            reasons.append("B_RAW_EVIDENCE_COUNT_MISMATCH")
        for pair_no, pair_rec in pair_by_no.items():
            raw = raw_by_no.get(pair_no)
            if not raw:
                reasons.append("B_RAW_EVIDENCE_MISSING_PAIR")
                continue
            if pair_rec.get("ok"):
                raw_text = raw.get("raw_response")
                if not raw_text:
                    reasons.append("B_RAW_RESPONSE_MISSING")
                    continue
                try:
                    raw_obj = json.loads(raw_text)
                except Exception:
                    reasons.append("B_RAW_RESPONSE_INVALID_JSON")
                    continue
                if raw_obj.get("model") != MODEL:
                    reasons.append("B_RAW_MODEL_MISMATCH")
                content = str((((raw_obj.get("choices") or [{}])[0].get("message") or {})
                               .get("content")) or "")
                if _parse_choice(content) != pair_rec.get("choice"):
                    reasons.append("B_RAW_CHOICE_MISMATCH")
            elif not raw.get("error"):
                reasons.append("B_RAW_ERROR_MISSING")


def evaluate(build_path: Path, b_path: Path | None):
    reasons = []
    allow_prod = os.environ.get("BRIDGE_ALLOW_PRODUCTION") == "1"
    build = None
    if build_path and _is_under(Path(build_path), PRODUCTION_ROOT) and not allow_prod:
        reasons.append("BUILD_EVIDENCE_IS_PRODUCTION_PATH")
    else:
        build = load(build_path)
    b = None
    if b_path and _is_under(Path(b_path), PRODUCTION_ROOT) and not allow_prod:
        reasons.append("B_EVIDENCE_IS_PRODUCTION_PATH")
    else:
        b = load(b_path)
    build_ok = False
    b_ok = False

    if not build:
        reasons.append("BUILD_EVIDENCE_MISSING_OR_INVALID")
    else:
        if build.get("kind") != "code_bridge_candidate_build":
            reasons.append("BUILD_EVIDENCE_WRONG_KIND")
        if not build.get("run_id"):
            reasons.append("BUILD_RUN_ID_MISSING")
        if not build.get("ok") or _as_int(build.get("rc", 1), 1) != 0:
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
        target = _as_int(b.get("target_pairs"), 0)
        valid = _as_int(b.get("valid_pairs"), 0)
        if target < 4 or valid < 4 or valid < target:
            reasons.append("B_VALID_PAIRS_BELOW_4")
        if not b.get("order_control"):
            reasons.append("B_ORDER_CONTROL_MISSING")
        if not b.get("no_a_calls_during_b"):
            reasons.append("B_A_CALLS_DURING_B")
        if not b.get("shim_log_observed"):
            reasons.append("B_SHIM_LOG_NOT_OBSERVED")
        if _as_int(b.get("shim_log_delta"), -1) != target:
            reasons.append("B_SHIM_LOG_COUNT_MISMATCH")
        if not b.get("no_provider_error"):
            reasons.append("B_PROVIDER_ERROR_PRESENT")
        if not b.get("no_model_violation"):
            reasons.append("B_MODEL_VIOLATION")
        if not b.get("passed") or b.get("verdict") != "KEEP":
            reasons.append("B_NOT_KEEP")
        if b.get("preflight_reasons"):
            reasons.append("B_PREFLIGHT_REJECTED")
        if build and b.get("candidate_build_sha256") != build.get("exe_sha256"):
            reasons.append("B_BUILD_HASH_MISMATCH")
        expected_build_sha = sha256(build_path) if build_path and Path(build_path).is_file() else None
        if not b.get("build_evidence_sha256") or b.get("build_evidence_sha256") != expected_build_sha:
            reasons.append("B_BUILD_EVIDENCE_HASH_MISMATCH")
        if not b.get("run_id"):
            reasons.append("B_RUN_ID_MISSING")
        elif build and str(b.get("run_id")) != str(build.get("run_id")):
            reasons.append("B_RUN_ID_MISMATCH")
        _validate_evidence_bundle(b, target, reasons)
        b_ok = not any(r.startswith("B_") for r in reasons)

    reasons = list(dict.fromkeys(reasons))
    build_ok = not any(r.startswith("BUILD_") for r in reasons)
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
            "run_id": "selftest", "exe": str(exe), "exe_sha256": sha256(exe),
            "log": str(log),
        }
        bad_build = dict(good_build, ok=False, rc=1)

        def make_bundle(name, build_obj, bp, override=None):
            pairs = d / f"{name}_pairs.jsonl"
            raw = d / f"{name}_raw.jsonl"
            pair_rows = []
            raw_rows = []
            for i in range(4):
                order = "candidate_first" if i % 2 == 0 else "baseline_first"
                pos = "A" if order == "candidate_first" else "B"
                content = json.dumps({"choice": pos})
                pair_rows.append({
                    "pair": i + 1, "order": order, "candidate_position": pos,
                    "ok": True, "choice": pos, "candidate_win": True,
                    "response_model": MODEL, "response_content": content,
                })
                raw_rows.append({
                    "pair": i + 1, "order": order, "candidate_position": pos,
                    "raw_response": json.dumps({
                        "model": MODEL,
                        "choices": [{"message": {"content": content}}],
                    }),
                })
            pairs.write_text("".join(json.dumps(r) + "\n" for r in pair_rows),
                             encoding="utf-8")
            raw.write_text("".join(json.dumps(r) + "\n" for r in raw_rows),
                           encoding="utf-8")
            b = {
                "kind": "B_EVALUATION", "model": MODEL, "model_pin": MODEL,
                "run_id": build_obj.get("run_id"),
                "target_pairs": 4, "valid_pairs": 4, "candidate_wins": 4,
                "order_control": True, "no_a_calls_during_b": True,
                "shim_log_observed": True, "shim_log_delta": 4,
                "no_provider_error": True, "no_model_violation": True,
                "passed": True, "verdict": "KEEP",
                "candidate_build_sha256": build_obj["exe_sha256"],
                "build_evidence_sha256": sha256(bp),
                "evidence_files": [str(pairs), str(raw)],
                "evidence_manifest": [
                    {"path": str(p), "sha256": sha256(p), "bytes": p.stat().st_size}
                    for p in (pairs, raw)
                ],
            }
            if override:
                b.update(override)
            ep = d / f"{name}_b.json"
            ep.write_text(json.dumps(b), encoding="utf-8")
            return ep

        cases = [
            ("build_ok_no_b", good_build, False, None, False),
            ("build_fail_b_pass", bad_build, True, None, False),
            ("build_ok_b_pass", good_build, True, None, True),
            ("b_hash_mismatch", good_build, True, {"candidate_build_sha256": "0" * 64}, False),
            ("b_fake_manifest", good_build, True, {"evidence_files": ["fixture-only"],
                                                   "evidence_manifest": []}, False),
        ]
        for name, bu, want_b, override, expect in cases:
            bp = d / f"{name}_build.json"
            bp.write_text(json.dumps(bu), encoding="utf-8")
            ep = make_bundle(name, bu, bp, override) if want_b else d / "missing_b.json"
            dec = evaluate(bp, ep)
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
    if _is_under(out, PRODUCTION_ROOT) and os.environ.get("BRIDGE_ALLOW_PRODUCTION") != "1":
        raise SystemExit("refusing production output path: " + str(out))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(dec, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(json.dumps(dec, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
