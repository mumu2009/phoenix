#!/usr/bin/env python3
"""I3 incident-replay calibration suite for tools/experiment_invariants.py.

Runs the checker over the archived incident corpus and prints a confusion
matrix.  Acceptance target (doc/v10.1/metric_integrity_ideas.md section 5.1):

  >= 90% of known-bad fixtures flagged  (>=9/10)
  <= 1/3 of known-good fixtures wrongly flagged

If the target is missed, the suite prints the missed fixtures and re-runs the
corpus with `--ruleset hard` (only the three hard gates: far-side delivery,
staleness/sha, no-op score 0), then exits 1.  The full rule set is never
promoted on the strength of fixtures it cannot catch.

Every case runs in a temp directory with randomized file names, so a rule that
depends on a filename (e.g. "file contains bad_ or is named stderr.log") is
visible as a miss.  The expected verdict is read from fixtures.json, never from
the checker.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Sequence

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tools" / "integrity_fixtures"
CHECKER = ROOT / "tools" / "experiment_invariants.py"
SCHEMA = "phoenix.incident_replay/1"


@dataclass
class CaseRow:
    id: str
    klass: str
    expected: str
    expected_rule: str
    verdict: str
    flagged: bool
    correct: bool
    rule_matched: Optional[bool]
    failed: list[str]
    holdout: bool
    duration_s: float
    returncode: Optional[int] = None
    error: str = ""


@dataclass
class Confusion:
    n_bad: int = 0
    n_good: int = 0
    tp: int = 0
    fn: int = 0
    fp: int = 0
    tn: int = 0
    rule_matched: int = 0

    @property
    def detection_rate(self) -> float:
        return (self.tp / self.n_bad) if self.n_bad else 0.0

    @property
    def false_flag_rate(self) -> float:
        return (self.fp / self.n_good) if self.n_good else 0.0

    @property
    def rule_match_rate(self) -> float:
        return (self.rule_matched / self.n_bad) if self.n_bad else 0.0

    def as_dict(self) -> dict:
        return {
            "n_bad": self.n_bad,
            "n_good": self.n_good,
            "tp": self.tp,
            "fn": self.fn,
            "fp": self.fp,
            "tn": self.tn,
            "detection_rate": round(self.detection_rate, 4),
            "false_flag_rate": round(self.false_flag_rate, 4),
            "rule_match_rate": round(self.rule_match_rate, 4),
        }


def load_cases() -> list[dict]:
    path = FIX / "fixtures.json"
    if not path.exists():
        raise SystemExit(f"fixtures manifest not found: {path}; run tools/integrity_fixtures/materialize.py")
    data = json.loads(path.read_text(encoding="utf-8"))
    cases = data.get("cases") or []
    if not cases:
        raise SystemExit("fixtures manifest has no cases")
    return cases


def _rename_tree(case_dir: Path, rng: random.Random) -> dict[str, Path]:
    """Rename every file to a random stem, preserving the extension.

    Returns a map original relative path -> new path so the replay can pass the
    (renamed) prereg file explicitly.
    """
    mapping: dict[str, Path] = {}
    files = [p for p in sorted(case_dir.rglob("*")) if p.is_file()]
    used: set[Path] = set()
    for path in files:
        original_rel = str(path.relative_to(case_dir))
        suffix = path.suffix
        for _ in range(100):
            stem = f"{rng.randrange(16 ** 8):08x}"
            candidate = path.with_name(stem + suffix)
            if candidate not in used and not candidate.exists():
                break
        else:
            candidate = path.with_name(f"{rng.randrange(16 ** 12):012x}{suffix}")
        path.rename(candidate)
        used.add(candidate)
        mapping[original_rel] = candidate
    return mapping


def prepare_case(case: dict, temp_root: Path, rng: random.Random, randomize: bool) -> tuple[Path, Optional[Path]]:
    if case.get("empty"):
        dst = temp_root / (f"case_{rng.randrange(16 ** 8):08x}" if randomize else case["id"])
        dst.mkdir(parents=True, exist_ok=True)
        return dst, None
    src = ROOT / case["dir"]
    if not src.exists():
        raise SystemExit(f"fixture dir missing: {src}; run tools/integrity_fixtures/materialize.py")
    dst = temp_root / (f"case_{rng.randrange(16 ** 8):08x}" if randomize else case["id"])
    shutil.copytree(src, dst)
    mapping: dict[str, Path] = {p.name: p for p in dst.rglob("*") if p.is_file()}
    if randomize:
        mapping = _rename_tree(dst, rng)
    prereg: Optional[Path] = None
    if case.get("prereg"):
        prereg = mapping.get(case["prereg"])
        if prereg is None:
            # fall back to a suffix search (the prereg may be in a subdir)
            matches = [p for orig, p in mapping.items() if Path(orig).name == case["prereg"]]
            prereg = matches[0] if matches else None
        if prereg is None:
            raise SystemExit(f"case {case['id']}: prereg file not found in fixture: {case['prereg']}")
    return dst, prereg


def run_checker(case: dict, case_dir: Path, prereg: Optional[Path], ruleset: str,
                python: str, timeout: float, report_path: Path) -> tuple[int, dict, str]:
    cmd = [
        python, str(CHECKER),
        "--dir", str(case_dir),
        "--invariants", case["class"],
        "--json", str(report_path),
        "--ruleset", ruleset,
        "--quiet",
    ]
    if prereg is not None:
        cmd.extend(["--prereg", str(prereg)])
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, {}, f"timeout after {timeout:.0f}s"
    report: dict = {}
    if report_path.exists():
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except Exception as exc:
            return proc.returncode, {}, f"could not parse checker JSON: {exc}"
    detail = (proc.stdout or "") + (proc.stderr or "")
    return proc.returncode, report, detail


def evaluate_case(case: dict, report: dict, returncode: int, duration: float, error: str) -> CaseRow:
    verdict = str(report.get("verdict") or "error").lower()
    failed = [str(x) for x in (report.get("failed") or [])]
    expected_bad = case["expected"] != "valid"
    flagged = verdict in {"invalid", "warning"}
    expected_rule = str(case["expected_rule"])
    rule_matched: Optional[bool] = None
    if expected_bad:
        rule_matched = any(
            f == expected_rule or f.startswith(expected_rule + ".") or expected_rule in f
            for f in failed
        )
    correct = bool(flagged == expected_bad and not error)
    return CaseRow(
        id=case["id"],
        klass=case["class"],
        expected=case["expected"],
        expected_rule=expected_rule,
        verdict=verdict,
        flagged=flagged,
        correct=correct,
        rule_matched=rule_matched,
        failed=failed,
        holdout=bool(case.get("holdout")),
        duration_s=round(duration, 3),
        returncode=returncode,
        error=error,
    )


def confusion(rows: Sequence[CaseRow]) -> Confusion:
    c = Confusion()
    for row in rows:
        expected_bad = row.expected != "valid"
        if expected_bad:
            c.n_bad += 1
            if row.flagged:
                c.tp += 1
            else:
                c.fn += 1
            if row.rule_matched:
                c.rule_matched += 1
        else:
            c.n_good += 1
            if row.flagged:
                c.fp += 1
            else:
                c.tn += 1
    return c


def target_met(c: Confusion) -> tuple[bool, bool, str]:
    bad_needed = math.ceil(0.90 * c.n_bad) if c.n_bad else 0
    good_allowed = math.floor(c.n_good / 3.0) if c.n_good else 0
    bad_ok = c.tp >= bad_needed
    good_ok = c.fp <= good_allowed
    detail = (
        f"bad flagged {c.tp}/{c.n_bad} (need >= {bad_needed}, 90%); "
        f"good wrongly flagged {c.fp}/{c.n_good} (allow <= {good_allowed}, 1/3)"
    )
    return bad_ok and good_ok, bad_ok and good_ok, detail


def print_matrix(c: Confusion) -> None:
    print()
    print("confusion matrix (predicted = checker verdict; known = fixtures.json expectation)")
    print(f"{'':22s}{'predicted flag':>18s}{'predicted pass':>18s}")
    print(f"{'known-bad (' + str(c.n_bad) + ')':22s}{'TP=' + str(c.tp):>18s}{'FN=' + str(c.fn):>18s}")
    print(f"{'known-good (' + str(c.n_good) + ')':22s}{'FP=' + str(c.fp):>18s}{'TN=' + str(c.tn):>18s}")
    print(f"bad detection rate   : {c.detection_rate:.1%}  ({c.tp}/{c.n_bad})")
    print(f"good false-flag rate : {c.false_flag_rate:.1%}  ({c.fp}/{c.n_good})")
    print(f"expected-rule fired  : {c.rule_match_rate:.1%}  ({c.rule_matched}/{c.n_bad})")


def print_rows(rows: Sequence[CaseRow]) -> None:
    print()
    print(f"{'case':38s} {'class':15s} {'verdict':8s} {'flag':5s} {'ok':3s} {'rule':5s} {'rule fired':24s} holdout")
    print("-" * 130)
    for row in rows:
        rule = "-" if row.rule_matched is None else ("yes" if row.rule_matched else "NO")
        print(f"{row.id[:38]:38s} {row.klass:15s} {row.verdict:8s} "
              f"{'FLAG' if row.flagged else 'pass':5s} {'ok' if row.correct else 'MISS':3s} "
              f"{rule:5s} {row.expected_rule[:24]:24s} {'holdout' if row.holdout else ''}")
        if row.error:
            print(f"    error: {row.error}")
        elif row.failed:
            print(f"    failed: {', '.join(row.failed)}")


def run_corpus(cases: Sequence[dict], *, ruleset: str, randomize: bool, seed: int,
               python: str, timeout: float, keep_temp: bool, temp_root: Path) -> tuple[list[CaseRow], Optional[str]]:
    rng = random.Random(seed + (0 if ruleset == "full" else 1))
    rows: list[CaseRow] = []
    report_dir = temp_root / "reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    for case in cases:
        started = time.perf_counter()
        try:
            case_dir, prereg = prepare_case(case, temp_root, rng, randomize)
        except SystemExit as exc:
            rows.append(CaseRow(case["id"], case["class"], case["expected"], case["expected_rule"],
                                "error", False, False, None, [], bool(case.get("holdout")), 0.0,
                                error=str(exc)))
            continue
        report_path = report_dir / f"{case['id']}.{ruleset}.json"
        rc, report, detail = run_checker(case, case_dir, prereg, ruleset, python, timeout, report_path)
        duration = time.perf_counter() - started
        error = ""
        if rc not in (0, 1, 2):
            error = f"checker exit {rc}: {detail.strip()[:400]}"
        row = evaluate_case(case, report, rc, duration, error)
        rows.append(row)
        if row.rule_matched is False:
            # keep the evidence text available in the JSON output
            row.error = ""
    return rows, None


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="I3 incident-replay calibration for the invariant checker.")
    parser.add_argument("--json", dest="json_out", help="write the full calibration report here")
    parser.add_argument("--filter", help="only run cases whose id contains this substring")
    parser.add_argument("--seed", type=int, default=20261122)
    parser.add_argument("--python", default=sys.executable, help="interpreter used for the checker")
    parser.add_argument("--timeout", type=float, default=180.0, help="per-case timeout (s)")
    parser.add_argument("--no-randomize", action="store_true", help="keep fixture file names (debug only)")
    parser.add_argument("--keep-temp", action="store_true", help="keep the temp case dirs")
    parser.add_argument("--no-demote", action="store_true", help="do not run the hard-gate demotion pass")
    parser.add_argument("--force-demote", action="store_true",
                        help="run the hard-gate pass even when the full target is met (tests the fallback)")
    args = parser.parse_args(argv)

    cases = load_cases()
    if args.filter:
        cases = [c for c in cases if args.filter in c["id"]]
        if not cases:
            print(f"no fixtures matched --filter {args.filter!r}", file=sys.stderr)
            return 2

    randomize = not args.no_randomize
    temp_root = Path(tempfile.mkdtemp(prefix="phoenix_integrity_replay_"))
    try:
        print(f"incident replay: {len(cases)} fixtures, checker={CHECKER.relative_to(ROOT)}")
        print(f"temp corpus: {temp_root}  randomized_names={randomize}")
        rows, _ = run_corpus(cases, ruleset="full", randomize=randomize, seed=args.seed,
                             python=args.python, timeout=args.timeout, keep_temp=args.keep_temp,
                             temp_root=temp_root)
        print_rows(rows)
        full = confusion(rows)
        print_matrix(full)
        dev_rows = [r for r in rows if not r.holdout]
        holdout_rows = [r for r in rows if r.holdout]
        dev = confusion(dev_rows)
        holdout = confusion(holdout_rows)
        if holdout_rows:
            print("\ndev-set matrix (holdout=false):")
            print_matrix(dev)
            print("\nholdout matrix (holdout=true; informational, not used to tune rules):")
            print_matrix(holdout)
        met, _, detail = target_met(full)
        print(f"\nthresholds: {detail}")
        hard_rows: list[CaseRow] = []
        hard: Optional[Confusion] = None
        if met:
            print("TARGET MET: full rule set is calibrated on the archived corpus.")
        else:
            missed = [r for r in rows if r.expected != "valid" and not r.flagged]
            wrong = [r for r in rows if r.expected == "valid" and r.flagged]
            if missed:
                print("\nmissed known-bad fixtures:")
                for r in missed:
                    print(f"  - {r.id}: expected {r.expected_rule}, verdict={r.verdict}, failed={r.failed}")
            if wrong:
                print("\nwrongly flagged known-good fixtures:")
                for r in wrong:
                    print(f"  - {r.id}: verdict={r.verdict}, failed={r.failed}")
            if not args.no_demote:
                print("\nTARGET NOT MET: demoting the rule set to the three hard gates "
                      "(far-side delivery, staleness/sha, no-op score 0).")
        if (not met or args.force_demote) and not args.no_demote:
            if met and args.force_demote:
                print("\nforced hard-gate pass (testing the demotion fallback).")
            hard_rows, _ = run_corpus(cases, ruleset="hard", randomize=randomize, seed=args.seed,
                                      python=args.python, timeout=args.timeout,
                                      keep_temp=args.keep_temp, temp_root=temp_root)
            hard = confusion(hard_rows)
            print("\nhard-gate-only replay:")
            print_rows(hard_rows)
            print_matrix(hard)
            hard_met, _, hard_detail = target_met(hard)
            print(f"\nhard-gate thresholds: {hard_detail}")
            print("hard-gate target " + ("MET" if hard_met else "STILL NOT MET"))
        target = met
        payload = {
            "schema": SCHEMA,
            "generated_at": __import__("datetime").datetime.now().astimezone().isoformat(timespec="seconds"),
            "checker": str(CHECKER.relative_to(ROOT)),
            "fixtures": str((FIX / "fixtures.json").relative_to(ROOT)),
            "randomized_names": randomize,
            "seed": args.seed,
            "target_met": bool(target),
            "full": full.as_dict(),
            "dev": dev.as_dict(),
            "holdout": holdout.as_dict() if holdout_rows else None,
            "hard": hard.as_dict() if hard else None,
            "cases": [
                {
                    "id": r.id, "class": r.klass, "expected": r.expected, "verdict": r.verdict,
                    "flagged": r.flagged, "correct": r.correct, "rule_matched": r.rule_matched,
                    "expected_rule": r.expected_rule, "failed": r.failed, "holdout": r.holdout,
                    "duration_s": r.duration_s, "returncode": r.returncode, "error": r.error,
                }
                for r in rows
            ],
            "hard_cases": [
                {
                    "id": r.id, "class": r.klass, "expected": r.expected, "verdict": r.verdict,
                    "flagged": r.flagged, "correct": r.correct, "rule_matched": r.rule_matched,
                    "expected_rule": r.expected_rule, "failed": r.failed, "holdout": r.holdout,
                    "duration_s": r.duration_s, "returncode": r.returncode, "error": r.error,
                }
                for r in hard_rows
            ] if hard_rows else [],
        }
        if args.json_out:
            out = Path(args.json_out)
            if not out.is_absolute():
                out = (Path.cwd() / out).resolve()
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            print(f"\nwrote {out}")
        return 0 if target else 1
    finally:
        if args.keep_temp:
            print(f"kept temp corpus: {temp_root}")
        else:
            shutil.rmtree(temp_root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
