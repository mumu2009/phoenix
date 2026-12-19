#!/usr/bin/env python3
"""C20 real-data integration test for the merged C17+C18 application path.

This test uses only real C13 graph data and the real C18 research-producer
artifacts. It does not create fixtures, does not ingest C19 synthetic data, and
does not touch host startup, production defaults or promotion state.

What it proves:

  * the merged C++ tool reproduces the C17 side table byte-identically from the
    real C13 full-graph sidecar;
  * the unchanged C18 producer re-emits byte-identical real artifacts and
    carrier-evidence records from the real C13 side table and real C13 git
    repository;
  * the merged C++ verifier joins the C18 carrier-evidence/2 records to the
    read-only side table, checks the lineage-identity mirror, and verifies the
    C13 carrier-bundle hash against the producer's git reconstruction report;
  * the C18 negative controls still fail the right checks;
  * the production runtime artifacts remain lineage-blind;
  * no non-tools file in the research clone differs from a5a1036.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

KNOWN = {
    "c14_sidecar_sha256": "e2b36bd1491b79252a65a9ad3cf0749c478459833f644ebeb398c201ffde55fc",
    "c17_side_table_sha256": "bd7c6015240dc757f656e3721eef46905617274c128339fecf8ebf6bae58bd64",
    "c18_artifact_sha256": "a404102be05bec39f3d769df898a26fa3429343fdf7a15055981d17bd5b29573",
    "c18_evidence_sha256": "fd19d6a932f6b1b353d2d1a65057166134e3abf22f68203dda79f7ca6979a477",
    "c18_bundle_verification_sha256": "fa44a880eeae1938ab584fc76524166c9e957ce62648fc782ac46c94e9a2b7b6",
    "c18_negative_evidence_sha256": "db3372616ea38cec7c2a4f936838f85c3e2651cf4237b5a77743fda108d71131",
}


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


def run(cmd: List[str], cwd: Path, log: Path, env: Dict[str, str] | None = None) -> str:
    log.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        cmd, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", env=env,
    )
    log.write_text(proc.stdout, encoding="utf-8")
    if proc.returncode != 0:
        raise RuntimeError(
            f"command failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stdout[-4000:]}"
        )
    return proc.stdout


def main(argv: List[str] | None = None) -> int:
    repo = Path(__file__).resolve().parents[2]
    research_dir = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-dir", default=str(repo / "build" / "tmp" / "c20" / "test_out"))
    ap.add_argument("--core", default=r"E:\phx_data\research\meme_ai_core_20261219")
    ap.add_argument("--git-repo", default=r"E:\phx_data\rsi_prompt_evolve5\repo")
    ap.add_argument(
        "--app-artifacts-dir",
        default=r"E:\079\v6.0Alixander\phoenix\runtime_store\memetic_eval",
    )
    ap.add_argument(
        "--exe",
        default=str(repo / "build" / "tmp" / "c20" / "meme_lineage_application_side_table.exe"),
    )
    ap.add_argument("--skip-build", action="store_true")
    ap.add_argument("--skip-rebuild", action="store_true")
    args = ap.parse_args(argv)

    core = Path(args.core)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    exe = Path(args.exe)
    report = Report()

    c14_sidecar = core / "c14" / "full_graph_sidecar.json"
    c17_side_table = core / "c17" / "full_graph_side_table.jsonl"
    c18_producer = core / "c18" / "producer"
    c18_artifact = c18_producer / "artifacts" / "research_producer_frame_meme_sets.jsonl"
    c18_evidence = c18_producer / "evidence" / "research_producer_carrier_evidence.jsonl"
    c18_bundle = c18_producer / "carrier_bundle_verification.json"
    c18_negative_evidence = c18_producer / "evidence" / "negative_carrier_evidence.jsonl"
    producer_script = research_dir / "meme_lineage_research_producer.py"
    git_repo = Path(args.git_repo)
    app_artifacts = Path(args.app_artifacts_dir)

    # 0. Inputs are the real C13/C18 data, not C19 quarantine or C17 fixtures.
    report.check(
        "side_table_sha256_matches_c17",
        sha256_file(c17_side_table) == KNOWN["c17_side_table_sha256"],
        sha256_file(c17_side_table),
    )
    report.check(
        "c14_sidecar_sha256_matches_c13",
        sha256_file(c14_sidecar) == KNOWN["c14_sidecar_sha256"],
        sha256_file(c14_sidecar),
    )
    report.check(
        "c18_artifact_sha256_matches_c18",
        sha256_file(c18_artifact) == KNOWN["c18_artifact_sha256"],
        sha256_file(c18_artifact),
    )
    report.check(
        "c18_evidence_sha256_matches_c18",
        sha256_file(c18_evidence) == KNOWN["c18_evidence_sha256"],
        sha256_file(c18_evidence),
    )
    report.check(
        "c18_bundle_verification_sha256_matches_c18",
        sha256_file(c18_bundle) == KNOWN["c18_bundle_verification_sha256"],
        sha256_file(c18_bundle),
    )
    report.check(
        "no_c19_or_fixture_inputs",
        all("c19" not in str(p).lower() and "fixture" not in str(p).lower()
            for p in (c14_sidecar, c17_side_table, c18_artifact, c18_evidence)),
        "uses C13 sidecar + C17 side table + C18 real producer outputs only",
    )

    # 1. Build the merged C++ tool.
    build_log = out / "build.log"
    if not args.skip_build:
        build_cmd = [
            "g++", "-std=c++20", "-O2", "-Wall", "-Wextra",
            "-Wno-unused-function", "-I", str(repo),
            "-o", str(exe),
            "research/meme_lineage_c20/meme_lineage_application_side_table.cpp",
            "memetic_frame.cpp", "memetic_generator.cpp",
        ]
        try:
            run(build_cmd, repo, build_log)
            report.check("merged_cpp_build", exe.exists(), str(exe))
        except Exception as exc:  # noqa: BLE001
            report.check("merged_cpp_build", False, str(exc))
    else:
        report.check("merged_cpp_build", exe.exists(), "skipped rebuild; exe exists")

    if not exe.exists():
        (out / "test_report.json").write_text(
            json.dumps({"ok": False, "checks": report.checks}, indent=2), encoding="utf-8"
        )
        print("merged exe missing")
        return 1

    # 2. Positive real C18 producer joins through the merged C++ verifier.
    pos_audit = out / "positive_audit.json"
    pos_details = out / "positive_details.jsonl"
    verify_cmd = [
        str(exe), "verify",
        "--side-table", str(c17_side_table),
        "--carrier-evidence", str(c18_evidence),
        "--bundle-verification", str(c18_bundle),
        "--artifact-root", str(c18_producer),
        "--app-artifacts-dir", str(app_artifacts),
        "--audit-out", str(pos_audit),
        "--details-out", str(pos_details),
    ]
    run(verify_cmd, repo, out / "verify_positive.log")
    pos = json.loads(pos_audit.read_text(encoding="utf-8"))
    jr = pos["join_results"]
    gap = pos["carrier_evidence_gap"]
    report.check("positive_records_3", jr["records"] == 3, jr["records"])
    report.check("positive_joined_3", jr["joined"] == 3, jr["joined"])
    report.check("positive_joined_producer_3", jr["joined_research_producer_artifacts"] == 3, jr["joined_research_producer_artifacts"])
    report.check("positive_binding_verified_3", jr["binding_verified"] == 3, jr["binding_verified"])
    report.check("positive_full_verified_3", jr["full_verified"] == 3, jr["full_verified"])
    report.check("positive_full_verified_producer_3", jr["full_verified_research_producer_artifacts"] == 3, jr["full_verified_research_producer_artifacts"])
    report.check("positive_zero_fixture_joins", jr["joined_fixture_only"] == 0, jr["joined_fixture_only"])
    report.check("positive_zero_observed_joins", jr["joined_observed_application"] == 0, jr["joined_observed_application"])
    report.check("positive_zero_binding_failures", jr["joined_but_binding_failed"] == 0, jr["joined_but_binding_failed"])
    report.check("positive_supplied_producer_3", pos["carrier_evidence"]["supplied_research_producer_records"] == 3, pos["carrier_evidence"]["supplied_research_producer_records"])
    report.check("positive_supplied_fixture_0", pos["carrier_evidence"]["supplied_fixture_only_records"] == 0, pos["carrier_evidence"]["supplied_fixture_only_records"])
    report.check("positive_schema_v2_only", pos["carrier_evidence"]["by_schema_version"] == {"carrier-evidence/2": 3}, pos["carrier_evidence"]["by_schema_version"])
    report.check("positive_bundle_git_verified", pos["bundle_verification"]["all_hashes_verified"] is True, pos["bundle_verification"])
    report.check("research_producer_boundary_closed", gap["research_producer_boundary_closed"] is True, gap)
    report.check("production_observed_boundary_open", gap["production_observed_boundary_closed"] is False, gap)
    report.check("real_application_gap_open", gap["real_application_carrier_evidence_gap_closed"] is False, gap)
    report.check("naming_separation_ok", pos["naming_separation"]["recorded_lineage_identity_construct"] == "c13_recorded_lineage_identity" and pos["naming_separation"]["copy_evidence_lineage_construct"] == "replica_trace_copy_evidence_lineage" and pos["naming_separation"]["copy_evidence_lineage_used_as_identity"] is False and pos["naming_separation"]["fixture_or_synthetic_mixed"] is False, pos["naming_separation"])
    report.check("human_gate_preserved", pos["human_verification_gate"]["manifest_human_verification_required"] is True and pos["human_verification_gate"]["manifest_human_verification_verified"] is False and pos["human_verification_gate"]["promotion_allowed_events"] == 0 and pos["human_verification_gate"]["human_verified_events"] == 0, pos["human_verification_gate"])

    new_scan = pos["merged_artifact_scan"]
    report.check("new_artifact_lines_5", new_scan["artifact_lines"] == 5, new_scan["artifact_lines"])
    report.check("new_artifact_lines_with_binding_4", new_scan["lines_with_any_carrier_evidence_field"] == 4, new_scan["lines_with_any_carrier_evidence_field"])
    report.check("new_artifact_hits_lineage_blind", new_scan["hits_with_lineage_or_carrier_fields"] == 0 and new_scan["hits_with_event_id"] == 0 and new_scan["hits_with_carrier_id"] == 0, new_scan)
    report.check("new_artifact_label_matches_5", new_scan["hits_whose_meme_id_equals_a_c13_frame_label"] == 5, new_scan["hits_whose_meme_id_equals_a_c13_frame_label"])

    real_scan = pos["real_application_artifacts"]
    report.check("real_scan_files_44", real_scan["jsonl_files_scanned"] == 44, real_scan["jsonl_files_scanned"])
    report.check("real_scan_artifact_lines_608", real_scan["artifact_lines"] == 608, real_scan["artifact_lines"])
    report.check("real_scan_hits_4434", real_scan["hit_objects"] == 4434, real_scan["hit_objects"])
    report.check("real_scan_zero_carrier_fields", real_scan["lines_with_any_carrier_evidence_field"] == 0 and real_scan["hits_with_lineage_or_carrier_fields"] == 0, real_scan)

    # 3. C18 negative controls must still fail the right checks.
    neg_audit = out / "negative_audit.json"
    neg_cmd = [
        str(exe), "verify",
        "--side-table", str(c17_side_table),
        "--carrier-evidence", str(c18_negative_evidence),
        "--bundle-verification", str(c18_bundle),
        "--artifact-root", str(c18_producer),
        "--audit-out", str(neg_audit),
    ]
    run(neg_cmd, repo, out / "verify_negative.log")
    neg = json.loads(neg_audit.read_text(encoding="utf-8"))
    njr = neg["join_results"]
    expected_status = {
        "joined": 1,
        "carrier_digest_mismatch": 2,
        "carrier_id_mismatch": 1,
        "event_not_found": 1,
        "invalid_evidence": 3,
        "artifact_file_digest_mismatch": 1,
        "artifact_record_missing": 1,
    }
    report.check("negative_status_distribution", njr["by_status"] == expected_status, njr["by_status"])
    report.check("negative_joined_1_binding_failed_1", njr["joined"] == 1 and njr["joined_but_binding_failed"] == 1, njr)
    report.check("negative_full_verified_0", njr["full_verified"] == 0 and njr["binding_verified"] == 0, njr)

    # 4. Re-run the unchanged C18 producer from this clone on real data and
    #    verify its new output end-to-end through the merged C++ verifier.
    fresh_dir = out / "producer_fresh"
    manifest = json.loads((c18_producer / "producer_manifest.json").read_text(encoding="utf-8"))
    events = ",".join(manifest["selected_events"])
    produce_cmd = [
        sys.executable, str(producer_script), "produce",
        "--side-table", str(c17_side_table),
        "--events", events,
        "--git-repo", str(git_repo),
        "--out-dir", str(fresh_dir),
    ]
    run(produce_cmd, repo, out / "producer_fresh.log")
    fresh_artifact = fresh_dir / "artifacts" / "research_producer_frame_meme_sets.jsonl"
    fresh_evidence = fresh_dir / "evidence" / "research_producer_carrier_evidence.jsonl"
    fresh_bundle = fresh_dir / "carrier_bundle_verification.json"
    report.check("fresh_artifact_matches_c18", sha256_file(fresh_artifact) == KNOWN["c18_artifact_sha256"], sha256_file(fresh_artifact))
    report.check("fresh_evidence_matches_c18", sha256_file(fresh_evidence) == KNOWN["c18_evidence_sha256"], sha256_file(fresh_evidence))
    fresh_audit = out / "fresh_producer_audit.json"
    fresh_cmd = [
        str(exe), "verify",
        "--side-table", str(c17_side_table),
        "--carrier-evidence", str(fresh_evidence),
        "--bundle-verification", str(fresh_bundle),
        "--artifact-root", str(fresh_dir),
        "--audit-out", str(fresh_audit),
    ]
    run(fresh_cmd, repo, out / "verify_fresh.log")
    fresh = json.loads(fresh_audit.read_text(encoding="utf-8"))
    fjr = fresh["join_results"]
    report.check("fresh_producer_full_verified_3", fjr["full_verified_research_producer_artifacts"] == 3 and fjr["joined_but_binding_failed"] == 0, fjr)

    # 5. Rebuild the side table from the real C13 full-graph sidecar through
    #    the merged tool and require byte-identical C17 output.
    if not args.skip_rebuild:
        rebuilt = out / "rebuilt_full_graph_side_table.jsonl"
        rebuild_audit = out / "rebuilt_full_graph_audit.json"
        rebuild_cmd = [
            str(exe), "build",
            "--sidecar", str(c14_sidecar),
            "--side-table-out", str(rebuilt),
            "--audit-out", str(rebuild_audit),
            "--generator-out", str(out / "rebuilt_generator_control.json"),
            "--app-artifacts-dir", str(app_artifacts),
        ]
        run(rebuild_cmd, repo, out / "rebuild.log")
        report.check(
            "c13_rebuild_byte_identical",
            sha256_file(rebuilt) == KNOWN["c17_side_table_sha256"],
            sha256_file(rebuilt),
        )
        rib = json.loads(rebuild_audit.read_text(encoding="utf-8"))
        counts = {
            "events": rib["event_counts"]["total_events"],
            "identity_copies": rib["event_counts"]["identity_admitted_copy_events"],
            "fidelity_gate_loss": rib["fidelity_gate_comparison"]["fidelity_gate_would_exclude_identity_copies"],
            "selection_gate_loss": rib["selection_gate_comparison"]["selection_gate_would_exclude_identity_copies"],
            "frame_labels": rib["frame_label_accounting"]["unique_frame_labels"],
            "side_table_entries": rib["side_table"]["entry_count"],
            "side_table_sha256": rib["side_table"]["sha256"],
        }
        report.check(
            "c13_rebuild_counts",
            counts["events"] == 1576
            and counts["identity_copies"] == 1575
            and counts["fidelity_gate_loss"] == 602
            and counts["selection_gate_loss"] == 150
            and counts["frame_labels"] == 1
            and counts["side_table_entries"] == 1576
            and counts["side_table_sha256"] == KNOWN["c17_side_table_sha256"],
            counts,
        )

    # 6. No host startup or production source changed relative to a5a1036.
    diff = subprocess.run(
        ["git", "-C", str(repo), "diff", "--name-only", "a5a1036", "--", ".", ":(exclude)tools"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    changed = [line for line in diff.stdout.splitlines() if line.strip()]
    allowed_prefix = "research/meme_lineage_c20/"
    report.check(
        "only_research_c20_files_changed_vs_a5a1036",
        diff.returncode == 0 and all(p.startswith(allowed_prefix) for p in changed),
        changed or "clean",
    )
    key_files = [
        "main.cpp", "compile.bat", "compile_gtest.bat",
        "memetic_frame.hpp", "memetic_frame.cpp",
        "memetic_generator.hpp", "memetic_generator.cpp",
        "meme_producer.hpp", "meme_producer.cpp",
        "replica_trace.hpp", "memetic_existence.hpp",
    ]
    key_diff = subprocess.run(
        ["git", "-C", str(repo), "diff", "--quiet", "a5a1036", "--", *key_files],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    report.check("host_and_data_layer_unchanged", key_diff.returncode == 0, key_files)

    # 7. No fixture or synthetic records are mixed into the merged path.
    report.check(
        "no_fixture_kind_in_positive_evidence",
        "research_fixture_artifact" not in c18_evidence.read_text(encoding="utf-8")
        and "research_fixture_artifact" not in c18_artifact.read_text(encoding="utf-8"),
        "C18 real producer outputs contain no fixture kind",
    )
    report.check(
        "no_c19_in_merged_inputs",
        all("c19" not in str(p).lower() for p in (c17_side_table, c18_producer, c14_sidecar)),
        "C19 quarantine not referenced",
    )

    summary = {
        "schema_version": "meme-lineage-merged-application/c20-test-report",
        "research_only": True,
        "read_only": True,
        "repo": str(repo),
        "side_table_sha256": sha256_file(c17_side_table),
        "c18_artifact_sha256": sha256_file(c18_artifact),
        "c18_evidence_sha256": sha256_file(c18_evidence),
        "merged_exe_sha256": sha256_file(exe),
        "build_command": [
            "g++", "-std=c++20", "-O2", "-Wall", "-Wextra",
            "-Wno-unused-function", "-I", str(repo), "-o", str(exe),
            "research/meme_lineage_c20/meme_lineage_application_side_table.cpp",
            "memetic_frame.cpp", "memetic_generator.cpp",
        ],
        "real_join_counts": {
            "positive_records": jr["records"],
            "positive_joined": jr["joined"],
            "positive_full_verified_research_producer_artifacts": jr["full_verified_research_producer_artifacts"],
            "positive_fixture_joins": jr["joined_fixture_only"],
            "positive_observed_application_joins": jr["joined_observed_application"],
            "negative_controls": njr["by_status"],
            "negative_full_verified": njr["full_verified"],
            "fresh_producer_full_verified": fjr["full_verified_research_producer_artifacts"],
        },
        "checks": report.checks,
        "ok": report.ok(),
    }
    (out / "test_report.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({
        "ok": report.ok(),
        "checks": len(report.checks),
        "failed": [c for c in report.checks if not c["ok"]],
        "real_join_counts": summary["real_join_counts"],
        "report": str(out / "test_report.json"),
    }, indent=2))
    return 0 if report.ok() else 1


if __name__ == "__main__":
    sys.exit(main())
