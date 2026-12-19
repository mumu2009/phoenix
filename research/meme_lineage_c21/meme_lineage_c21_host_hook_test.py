#!/usr/bin/env python3
"""C21 real-data integration test for the default-off host hook.

Uses only real C13/C17/C18 data.  It does not create fixtures, does not use
C19, does not call APIs or A/B, and does not write to the production
runtime_store.  It proves:

  * the hook is inert when the config flag is absent/false: no side-table load,
    no output file;
  * when enabled it emits carrier-evidence/2 for three real C18 new artifacts,
    and the unchanged C20 verifier counts them as 3 full verified
    research-producer artifacts;
  * a real unbound (label-only) artifact is not given inferred lineage;
  * an output dir under runtime_store is refused unless explicitly allowed;
  * the real artifact and side table are byte-unchanged;
  * MemeHit / FrameMemeSet / generator / replica_trace sources are unchanged;
  * the human-verification gate and production-observed boundary stay open.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Report:
    def __init__(self) -> None:
        self.checks: List[Dict[str, Any]] = []

    def check(self, name: str, ok: bool, detail: Any = None) -> None:
        row: Dict[str, Any] = {"name": name, "ok": bool(ok)}
        if detail is not None:
            row["detail"] = detail
        self.checks.append(row)

    def ok(self) -> bool:
        return all(c["ok"] for c in self.checks)


def run(cmd: List[str], cwd: Path, log: Path,
        env: Dict[str, str] | None = None) -> str:
    log.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        cmd, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", env=env,
    )
    log.write_text(proc.stdout, encoding="utf-8")
    if proc.returncode != 0:
        raise RuntimeError(
            f"command failed ({proc.returncode}): {' '.join(cmd)}\n"
            f"{proc.stdout[-4000:]}"
        )
    return proc.stdout


def clean_env() -> Dict[str, str]:
    env = dict(os.environ)
    for key in list(env):
        if key.startswith("AI_LINEAGE_HOST_HOOK_"):
            env.pop(key, None)
    return env


def find_nlohmann(repo: Path) -> Path | None:
    matches = list((repo / "build" / "conan_home").glob("**/nlohmann/json.hpp"))
    return matches[0].parent.parent if matches else None


def scan_runtime(root: Path) -> Dict[str, Any]:
    carrier_fields = {"event_id", "parent_event_id", "carrier_id",
                      "carrier_digest", "lineage_identity"}
    result: Dict[str, Any] = {
        "jsonl_files": 0, "lines": 0, "artifact_lines": 0, "hits": 0,
        "lines_with_any_carrier_evidence_field": 0,
        "hits_with_lineage_or_carrier_fields": 0,
    }
    if not root.exists():
        return result
    for path in sorted(root.rglob("*.jsonl")):
        result["jsonl_files"] += 1
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not raw.strip():
                continue
            result["lines"] += 1
            try:
                obj = json.loads(raw)
            except Exception:
                continue
            if not isinstance(obj, dict) or not isinstance(obj.get("hits"), list):
                continue
            result["artifact_lines"] += 1
            if any(k in obj for k in carrier_fields):
                result["lines_with_any_carrier_evidence_field"] += 1
            for hit in obj.get("hits", []):
                result["hits"] += 1
                if isinstance(hit, dict) and any(k in hit for k in carrier_fields):
                    result["hits_with_lineage_or_carrier_fields"] += 1
    return result


def main(argv: List[str] | None = None) -> int:
    repo = Path(__file__).resolve().parents[2]
    research_dir = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-dir", default=str(repo / "build" / "tmp" / "c21" / "test_out"))
    ap.add_argument("--core", default=r"E:\phx_data\research\meme_ai_core_20261219")
    ap.add_argument(
        "--app-artifacts-dir",
        default=r"E:\079\v6.0Alixander\phoenix\runtime_store\memetic_eval",
    )
    ap.add_argument("--skip-build", action="store_true")
    ap.add_argument("--c20-exe", default=str(repo / "build" / "tmp" / "c20" / "meme_lineage_application_side_table.exe"))
    ap.add_argument("--probe-exe", default=str(repo / "build" / "tmp" / "c21" / "c21_hook_probe.exe"))
    args = ap.parse_args(argv)

    core = Path(args.core)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for name in ("lazy_inert", "explicit_inert", "enabled", "unbound", "guard"):
        stale = out / name
        if stale.exists():
            shutil.rmtree(stale)
    report = Report()
    env = clean_env()

    side_table = core / "c17" / "full_graph_side_table.jsonl"
    c18_root = core / "c18" / "producer"
    c18_artifact = c18_root / "artifacts" / "research_producer_frame_meme_sets.jsonl"
    c18_unbound = c18_root / "artifacts" / "label_only_unbound_frame_meme_sets.jsonl"
    c18_bundle = c18_root / "carrier_bundle_verification.json"
    app_artifacts = Path(args.app_artifacts_dir)
    c20_exe = Path(args.c20_exe)
    probe_exe = Path(args.probe_exe)

    # 0. Real inputs only.
    report.check("real_c17_side_table_present", side_table.exists(), str(side_table))
    report.check("real_c18_artifacts_present", c18_artifact.exists() and c18_unbound.exists() and c18_bundle.exists(), str(c18_root))
    report.check(
        "no_c19_or_fixture_inputs",
        all("c19" not in str(p).lower() and "fixture" not in str(p).lower()
            for p in (side_table, c18_artifact, c18_unbound, c18_bundle)),
        "C13/C17/C18 real paths only",
    )

    # 1. Build the probe and (if needed) the C20 verifier.
    if not args.skip_build:
        build_log = out / "probe_build.log"
        nlohmann = find_nlohmann(repo)
        if nlohmann is None:
            report.check("probe_build", False, "nlohmann/json.hpp not found in build/conan_home")
        else:
            try:
                run([
                    "g++", "-std=c++20", "-O2", "-Wall", "-Wextra",
                    "-I", str(repo), "-I", str(nlohmann),
                    "-o", str(probe_exe),
                    str(research_dir / "c21_hook_probe.cpp"),
                    "meme_lineage_host_hook.cpp",
                ], repo, build_log)
                report.check("probe_build", probe_exe.exists(), str(probe_exe))
            except Exception as exc:  # noqa: BLE001
                report.check("probe_build", False, str(exc))
        if not c20_exe.exists():
            c20_log = out / "c20_build.log"
            try:
                run([
                    "g++", "-std=c++20", "-O2", "-Wall", "-Wextra",
                    "-Wno-unused-function", "-I", str(repo),
                    "-o", str(c20_exe),
                    "research/meme_lineage_c20/meme_lineage_application_side_table.cpp",
                    "memetic_frame.cpp", "memetic_generator.cpp",
                ], repo, c20_log)
                report.check("c20_verifier_build", c20_exe.exists(), str(c20_exe))
            except Exception as exc:  # noqa: BLE001
                report.check("c20_verifier_build", False, str(exc))
        else:
            report.check("c20_verifier_available", True, str(c20_exe))
    else:
        report.check("probe_build", probe_exe.exists(), "skipped; probe exists")
        report.check("c20_verifier_available", c20_exe.exists(), "skipped; c20 exe exists")

    if not probe_exe.exists() or not c20_exe.exists():
        (out / "test_report.json").write_text(json.dumps(
            {"ok": False, "checks": report.checks}, indent=2), encoding="utf-8")
        print("probe or c20 verifier missing")
        return 1

    # 2. Default-off proof: config default and lazy path (no explicit configure).
    show = json.loads(run(
        [str(probe_exe), "--show-config"], repo, out / "show_config.log", env=env))
    report.check(
        "config_default_enabled_false",
        show["enabled"] is False and show["sideTablePath"] == "" and
        show["outputDir"] == "" and show["observedInApplication"] is False and
        show["allowRuntimeStoreWrites"] is False,
        show,
    )
    lazy_out = out / "lazy_inert"
    lazy = json.loads(run([
        str(probe_exe), "--lazy", "--artifact", str(c18_artifact),
        "--line", "0", "--output-dir", str(lazy_out),
    ], repo, out / "lazy_inert.log", env=env))
    report.check(
        "lazy_default_off_inert",
        lazy["emitted"] is False and lazy["status"]["enabled"] is False and
        lazy["status"]["side_table_loaded"] is False and
        lazy["status"]["evidence_emissions"] == 0 and not lazy_out.exists(),
        lazy,
    )

    # 3. Explicit false with a missing side table proves no load/write.
    inert_out = out / "explicit_inert"
    inert = json.loads(run([
        str(probe_exe), "--enabled", "0",
        "--side-table", str(core / "DOES_NOT_EXIST_SIDE_TABLE.jsonl"),
        "--output-dir", str(inert_out), "--artifact", str(c18_artifact),
        "--line", "0",
    ], repo, out / "explicit_inert.log", env=env))
    report.check(
        "flag_false_inert_no_side_table_load",
        inert["emitted"] is False and inert["status"]["enabled"] is False and
        inert["status"]["side_table_loaded"] is False and
        inert["side_table_entries"] == 0 and not inert_out.exists(),
        inert,
    )

    # 4. Enabled: emit evidence for the three real C18 new artifacts.
    side_before = sha256_file(side_table)
    artifact_before = sha256_file(c18_artifact)
    evidence_dir = out / "enabled"
    evidence_file = evidence_dir / "evidence" / "lineage_host_hook_carrier_evidence.jsonl"
    enabled_rows = []
    for line in (0, 1, 2):
        row = json.loads(run([
            str(probe_exe), "--enabled", "1",
            "--side-table", str(side_table), "--output-dir", str(evidence_dir),
            "--artifact", str(c18_artifact), "--line", str(line),
        ], repo, out / f"enabled_{line}.log", env=env))
        enabled_rows.append(row)
    report.check(
        "enabled_emits_three_real_artifacts",
        all(r["emitted"] is True and r["status"]["side_table_loaded"] is True and
            r["side_table_entries"] == 1576 for r in enabled_rows),
        enabled_rows,
    )
    evidence_lines = (evidence_file.read_text(encoding="utf-8").splitlines()
                      if evidence_file.exists() else [])
    records = [json.loads(x) for x in evidence_lines if x.strip()]
    report.check("hook_evidence_records_3", len(records) == 3, len(records))
    report.check(
        "hook_evidence_schema_and_flags",
        all(r.get("schema_version") == "carrier-evidence/2" and
            r.get("evidence_kind") == "research_producer_artifact" and
            r.get("observed_in_application") is False and
            r.get("fixture_only") is False and
            r.get("research_only") is True and r.get("read_only") is True and
            r.get("carrier_evidence_is_not_lineage_identity") is True and
            r.get("lineage_identity_derived_from_this_evidence") is False
            for r in records),
        records[:1],
    )
    report.check("side_table_unchanged", sha256_file(side_table) == side_before, side_before)
    report.check("c18_artifact_unchanged", sha256_file(c18_artifact) == artifact_before, artifact_before)

    # 5. C20 verifier accepts the hook-emitted evidence for the real artifacts.
    verify_audit = out / "hook_verify_audit.json"
    verify_details = out / "hook_verify_details.jsonl"
    run([
        str(c20_exe), "verify",
        "--side-table", str(side_table),
        "--carrier-evidence", str(evidence_file),
        "--bundle-verification", str(c18_bundle),
        "--artifact-root", str(c18_root),
        "--app-artifacts-dir", str(app_artifacts),
        "--audit-out", str(verify_audit),
        "--details-out", str(verify_details),
    ], repo, out / "hook_verify.log", env=env)
    audit = json.loads(verify_audit.read_text(encoding="utf-8"))
    jr = audit["join_results"]
    report.check(
        "hook_evidence_c20_join_full_verified_3",
        jr["records"] == 3 and jr["joined"] == 3 and
        jr["joined_research_producer_artifacts"] == 3 and
        jr["binding_verified"] == 3 and jr["full_verified"] == 3 and
        jr["full_verified_research_producer_artifacts"] == 3 and
        jr["joined_observed_application"] == 0 and jr["joined_fixture_only"] == 0 and
        jr["joined_but_binding_failed"] == 0,
        jr,
    )
    report.check(
        "production_observed_boundary_stays_open",
        audit["carrier_evidence_gap"]["production_observed_boundary_closed"] is False and
        audit["carrier_evidence_gap"]["real_application_carrier_evidence_gap_closed"] is False,
        audit["carrier_evidence_gap"],
    )
    hg = audit["human_verification_gate"]
    report.check(
        "human_verification_gate_preserved",
        hg["manifest_human_verification_required"] is True and
        hg["manifest_human_verification_verified"] is False and
        hg["promotion_allowed_events"] == 0 and hg["human_verified_events"] == 0,
        hg,
    )

    # 6. Real unbound label-only control stays unjoined (no inferred lineage).
    unbound_out = out / "unbound"
    unbound = json.loads(run([
        str(probe_exe), "--enabled", "1", "--side-table", str(side_table),
        "--output-dir", str(unbound_out), "--artifact", str(c18_unbound),
        "--line", "0",
    ], repo, out / "unbound.log", env=env))
    report.check(
        "unbound_real_artifact_not_inferred",
        unbound["emitted"] is False and not unbound_out.exists(),
        unbound,
    )

    # 7. runtime_store output is refused by default even with the hook enabled.
    guard_dir = out / "guard" / "runtime_store" / "out"
    guard = json.loads(run([
        str(probe_exe), "--enabled", "1", "--side-table", str(side_table),
        "--output-dir", str(guard_dir), "--artifact", str(c18_artifact),
        "--line", "0",
    ], repo, out / "guard.log", env=env))
    report.check(
        "runtime_store_output_refused_by_default",
        guard["emitted"] is False and guard["status"]["output_guard"] == "refused_runtime_store"
        and not guard_dir.exists(),
        guard,
    )

    # 8. No retroactive lineage in production runtime artifacts (read-only).
    scan = scan_runtime(app_artifacts)
    report.check(
        "production_runtime_still_lineage_blind",
        scan["lines_with_any_carrier_evidence_field"] == 0 and
        scan["hits_with_lineage_or_carrier_fields"] == 0,
        scan,
    )
    report.check(
        "known_production_runtime_counts",
        scan["jsonl_files"] == 44 and scan["artifact_lines"] == 608 and scan["hits"] == 4434,
        scan,
    )

    # 9. MemeHit / FrameMemeSet / generator / replica_trace sources unchanged.
    key_files = [
        "memetic_frame.hpp", "memetic_frame.cpp", "memetic_generator.hpp",
        "memetic_generator.cpp", "meme_producer.hpp", "replica_trace.hpp",
        "memetic_existence.hpp",
    ]
    kd = subprocess.run(
        ["git", "-C", str(repo), "diff", "--quiet", "64cde8b", "--", *key_files],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    report.check("meme_hit_and_data_layer_unchanged", kd.returncode == 0, key_files)

    # 10. Config example gates the hook off by default.
    cfg = json.loads((repo / "config" / "phoenix.example.json").read_text(encoding="utf-8"))
    hook_cfg = (((cfg.get("io") or {}).get("lineageHostHook")) or {})
    report.check(
        "config_example_default_off",
        hook_cfg.get("enabled") is False and
        hook_cfg.get("observedInApplication") is False and
        hook_cfg.get("allowRuntimeStoreWrites") is False and
        hook_cfg.get("sideTablePath") == "" and hook_cfg.get("outputDir") == "",
        hook_cfg,
    )

    summary = {
        "schema_version": "meme-lineage-host-hook/c21-test-report",
        "research_only": True,
        "read_only": True,
        "repo": str(repo),
        "side_table_sha256": sha256_file(side_table),
        "c18_artifact_sha256": sha256_file(c18_artifact),
        "hook_evidence_sha256": sha256_file(evidence_file) if evidence_file.exists() else "",
        "probe_exe_sha256": sha256_file(probe_exe),
        "c20_exe_sha256": sha256_file(c20_exe),
        "checks": report.checks,
        "ok": report.ok(),
    }
    (out / "test_report.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({
        "ok": report.ok(),
        "checks": len(report.checks),
        "failed": [c for c in report.checks if not c["ok"]],
        "hook_evidence_sha256": summary["hook_evidence_sha256"],
        "report": str(out / "test_report.json"),
    }, indent=2))
    return 0 if report.ok() else 1


if __name__ == "__main__":
    sys.exit(main())
