#!/usr/bin/env python3
"""Materialize the I3 incident-replay corpus from archived Phoenix evidence.

Every fixture directory is built from an archived artifact (copied verbatim) or
from a small, explicitly labelled transcription of an archived document.  The
builder records the source path in tools/integrity_fixtures/fixtures.json so a
reviewer can re-derive every fixture.

This script only reads archived files and writes under tools/integrity_fixtures.
It does not touch :5096, llama-servers, the build tree, or git.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tools" / "integrity_fixtures"
CASES = FIX / "cases"
EMPTY_SHA = hashlib.sha256(b"").hexdigest()
META: list[dict] = []


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def rel(path: Path) -> str:
    return path.resolve().relative_to(ROOT).as_posix()


def reset_case(case_id: str) -> Path:
    dst = CASES / case_id
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True, exist_ok=True)
    return dst


def copy(case: Path, src_rel: str, name: str | None = None) -> Path:
    src = ROOT / src_rel
    if not src.exists():
        raise FileNotFoundError(f"archived artifact not found: {src}")
    dst = case / (name or src.name)
    shutil.copy2(src, dst)
    return dst


def write_json(case: Path, name: str, obj: object) -> Path:
    dst = case / name
    dst.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return dst


def binary_entry(path_rel: str) -> dict:
    p = ROOT / path_rel
    if not p.exists():
        raise FileNotFoundError(f"binary not found: {p}")
    return {"path": path_rel, "sha256": sha(p), "bytes": p.stat().st_size}


def config_entry(path_rel: str | None, descriptor: str | None = None) -> dict:
    if path_rel:
        p = ROOT / path_rel
        if not p.exists():
            raise FileNotFoundError(f"config not found: {p}")
        return {"path": path_rel, "sha256": sha(p)}
    return {"descriptor": descriptor or "inline-effective-config", "sha256": hashlib.sha256((descriptor or "inline-effective-config").encode()).hexdigest()}


def snapshot_config(case: Path, src_rel: str, name: str = "config_snapshot.json") -> dict:
    """Copy the config into the fixture before hashing it.

    config/phoenix.json is a live file (the gateway/runtime can rewrite it), so
    hashing it in place makes a fixture rot.  A provenance check should pin the
    *bytes the run used*, which is what this snapshot is.
    """
    src = ROOT / src_rel
    if not src.exists():
        raise FileNotFoundError(f"config not found: {src}")
    dst = case / name
    shutil.copy2(src, dst)
    return {"path": rel(dst), "sha256": sha(dst)}


def item_manifest(case: Path, label: str, entries: list, name: str = "item_set_manifest.json") -> dict:
    dst = case / name
    obj = {"schema": "phoenix.item_set/1", "label": label, "entries": entries}
    dst.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"path": rel(dst), "sha256": sha(dst)}


def file_item_manifest(case: Path, label: str, paths_rel: list[str], name: str = "item_set_manifest.json") -> dict:
    entries = []
    for p_rel in paths_rel:
        p = ROOT / p_rel
        if not p.exists():
            raise FileNotFoundError(f"item-set file not found: {p}")
        entries.append({"path": p_rel, "sha256": sha(p), "bytes": p.stat().st_size})
    return item_manifest(case, label, entries, name)


def provenance(case: Path, *, binary: dict | None, config: dict, item_set: dict,
               sources: list[str] | None = None, patch: dict | None = None,
               process_image: bool = True, extra: dict | None = None) -> None:
    obj = {
        "schema": "phoenix.provenance/1",
        "recorded_by": "tools/integrity_fixtures/materialize.py",
        "binary": binary or {"path": None, "sha256": None, "note": "archive does not record a runnable image"},
        "patch": patch or {"path": None, "sha256": EMPTY_SHA, "note": "base build; no patch"},
        "config": config,
        "item_set": item_set,
        "sources": [{"path": s} for s in (sources or [])],
    }
    if binary and process_image:
        obj["process_image"] = {"path": binary["path"], "sha256": binary["sha256"]}
    if extra:
        obj.update(extra)
    write_json(case, "provenance.json", obj)


def add_meta(case_id: str, klass: str, expected: str, rule: str, *, source: str,
             holdout: bool = False, notes: str = "", empty: bool = False,
             prereg: str | None = None) -> None:
    META.append({
        "id": case_id,
        "class": klass,
        "dir": f"tools/integrity_fixtures/cases/{case_id}",
        "expected": expected,
        "expected_rule": rule,
        "holdout": holdout,
        "source": source,
        "notes": notes,
        "empty": empty,
        "prereg": prereg,
    })


# ---------------------------------------------------------------------------
# Known-bad fixtures
# ---------------------------------------------------------------------------

def build_bad_delivery_text_path_only() -> None:
    case = reset_case("delivery_text_path_only")
    copy(case, "runtime_store/memetic_eval/20261121T1840_clean/ON-r1/logs/stderr.log")
    copy(case, "runtime_store/memetic_eval/20261121T1840_clean/ON-r1/logs/run_meta.txt")
    copy(case, "runtime_store/memetic_eval/20261121T1840_clean/ON-r1/arm_verify.json")
    sets = sorted((ROOT / "runtime_store/memetic_eval/20261121T1840_clean/ON-r1/meme_sets").glob("*.jsonl"))
    item = file_item_manifest(case, "ON-r1 meme_sets (8 missions)", [rel(p) for p in sets])
    provenance(
        case,
        binary=binary_entry("runtime_store/memetic_eval/20261121T1840_clean/ON-r1/cwd/phoenix_ab.exe"),
        config=config_entry(None, "AI_IO_DECOMP_ENABLED=1 | AI_IO_MEME_PRODUCER_ENABLED=1 | AI_IO_MEME_PRODUCER_DEBUG=1 (arm_verify.env_proof)"),
        item_set=item,
    )
    add_meta("delivery_text_path_only", "delivery", "invalid", "delivery.far_side_zero",
             source="runtime_store/memetic_eval/20261121T1840_clean/ON-r1/logs/stderr.log",
             notes="D2: 160 unit rows produced, 67 text_path=completion calls, 0 context_units_used. arm_verify says valid=true.")


def build_bad_quality_ab_empty_arm() -> None:
    case = reset_case("quality_ab_empty_arm")
    copy(case, "runtime_store/memetic_eval/20261121T1228/summary.json")
    copy(case, "runtime_store/memetic_eval/20261121T1228/per_mission.csv")
    item = item_manifest(case, "memetic A/B missions mab-00..07", [f"mab-{i:02d}" for i in range(8)])
    provenance(
        case,
        binary=binary_entry("runtime_store/memetic_eval/20261121T1228/ON-r1/cwd/phoenix_ab.exe"),
        config=config_entry(None, "20261121T1228 ON-r2 env_proof: AI_IO_DECOMP_ENABLED=1 | AI_IO_MEME_PRODUCER_ENABLED=1"),
        item_set=item,
    )
    add_meta("quality_ab_empty_arm", "quality_ab", "invalid", "quality_ab.empty_arm",
             source="runtime_store/memetic_eval/20261121T1228/summary.json",
             holdout=True,
             notes="D1/D3: OFF verify is derived/imputed; producer_coverage=0.375; missions_with_rows=1 of 3. The quality table was still computed.")


def build_bad_selfmod_noop() -> None:
    case = reset_case("selfmod_noop_score")
    copy(case, "runtime_store/selfmod/tree.json")
    item = item_manifest(case, "selfmod policy", [{
        "k": 3, "minScore": 0.75, "weights": {"pass": 0.5, "soak": 0.3, "target": 0.2},
        "note": "scorer arithmetic from tree.policy",
    }])
    provenance(
        case,
        binary=binary_entry("gtest_runner.exe"),
        patch={"path": "runtime_store/selfmod/dryrun/probe_a.diff", "sha256": sha(ROOT / "runtime_store/selfmod/dryrun/probe_a.diff")},
        config=snapshot_config(case, "config/phoenix.json"),
        item_set=item,
        sources=[],
    )
    add_meta("selfmod_noop_score", "selfmod", "invalid", "selfmod.noop_scored",
             source="runtime_store/selfmod/tree.json",
             notes="D7: n0001/n0002 total=0.8, targetDelta=0.0, productDiff=false. A no-op must score 0.")


def build_bad_build_stale() -> None:
    case = reset_case("build_stale_binary")
    binary = ROOT / "gtest_runner.exe"
    write_json(case, "build_summary.json", {
        "target": "gtest",
        "mode": "build",
        "exit": 0,
        "out_exe": "gtest_runner.exe",
        "out_size": binary.stat().st_size,
        "out_sha256": sha(binary),
        "sources": 181,
        "objects": 181,
        "link_inputs": 181,
        "generated_at": "2026-11-21T18:36:59+08:00",
        "claim": "SUCCESS",
    })
    copy(case, "build/tmp/speedup/probe.json")
    item = {"path": "build/tmp/speedup/probe.json", "sha256": sha(ROOT / "build/tmp/speedup/probe.json")}
    provenance(
        case,
        binary=binary_entry("gtest_runner.exe"),
        patch=None,
        config=snapshot_config(case, "config/phoenix.json"),
        item_set=item,
        sources=[
            "loggerCXX.cpp",
            "autonomy_stack.cpp",
            "mission_lifecycle.cpp",
        ],
    )
    add_meta("build_stale_binary", "build", "invalid", "build.stale_binary",
             source="gtest_runner.exe vs loggerCXX.cpp / autonomy_stack.cpp / mission_lifecycle.cpp",
             notes="D8: build says SUCCESS, out_size/sha match the file, but 3 sources are newer than the binary.")


def build_bad_duplicate_frames() -> None:
    case = reset_case("representation_duplicate_frames")
    copy(case, "build/tmp/video_meme_seg/hub_rework_duplicate_audit.json")
    item = item_manifest(case, "video caches audited", [
        "build/tmp/video_meme_seg/live128_T16.npz (legacy, 74.8% duplicate frames)",
        "build/tmp/video_meme_seg/live128_T16_heldout60.npz (legacy, 72.9% duplicate frames)",
        "build/tmp/video_meme_seg/live128_T16_vsync0.npz (corrected)",
    ])
    provenance(
        case,
        binary=None,
        config=config_entry(None, "ffmpeg extraction: legacy path omitted -vsync 0; corrected path adds it"),
        item_set=item,
    )
    add_meta("representation_duplicate_frames", "representation", "invalid", "representation.duplicate_frames",
             source="build/tmp/video_meme_seg/hub_rework_duplicate_audit.json",
             notes="D4: legacy duplicate_frame_fraction 0.748/0.729 vs gate 0.05; a 4/5-PASS segmentation verdict was invalidated.")


def build_bad_404_fallback() -> None:
    case = reset_case("delivery_404_fallback")
    copy(case, "build/tmp/summarytune/tinysrv.err.log")
    copy(case, "build/tmp/summarytune/sidecar_sumval_iso.stdout.log")
    item = item_manifest(case, "summary endpoints exercised", [
        "POST /api/chat -> 404 (swallowed)",
        "POST /v1/chat/completions -> 200",
        "summary fallback -> keyword cloud",
    ])
    provenance(
        case,
        binary=None,
        config=config_entry(None, "summary sidecar base http://127.0.0.1:8186; summary_model expected at /api/chat"),
        item_set=item,
    )
    add_meta("delivery_404_fallback", "config", "invalid", "config.summary_endpoint_404",
             source="build/tmp/summarytune/tinysrv.err.log + sidecar_sumval_iso.stdout.log",
             notes="D12: every POST /api/chat returned 404 and no 200 was ever seen; the non-200 was swallowed and the keyword cloud was read as a model summary.")


def build_bad_fixed_seed_stub() -> None:
    case = reset_case("config_fixed_seed_stub")
    copy(case, "build/tmp/summarytune/sweep_results.json")
    item = item_manifest(case, "summarytune eval cases", [{
        "eval_sha256": "304e382ee3151bbe779812f63b3eb133e2e1af0cc2189a4028851eca9b8a8636",
        "case_count": 60,
        "source": "build/tmp/summarytune/PREREGISTRATION.md",
    }])
    provenance(
        case,
        binary=None,
        config=config_entry(None, "summary model config sweep; CONFIG/FALLBACK/nHeads8/... arms"),
        item_set=item,
    )
    add_meta("config_fixed_seed_stub", "config", "invalid", "config.fixed_seed_stub",
             source="build/tmp/summarytune/sweep_results.json",
             notes="D11: 10 config arms emit distinct_summary_per_arm=1 token-noise strings (tokNNN) with quality_mean=0; the 'model' was a fixed-seed generator.")


def build_bad_point_estimate() -> None:
    case = reset_case("quality_ab_point_estimate")
    write_json(case, "prereg.json", {
        "id": "representation-variant-C",
        "hypothesis": "C (K=256, tau=0.05) reduces dominance by >=20% relative",
        "unit": "clip",
        "n_planned": 120,
        "assumed_sd": 26.3,
        "mde": 20.0,
        "primary": "relative dominance reduction pct",
        "gate_pct": 20.0,
        "prereg_ts": "2026-11-21T22:20:34+08:00",
    })
    write_json(case, "result.json", {
        "experiment": "representation_variant_C",
        "n": 120,
        "delta_pct": 21.4,
        "ci95_pct": [18.0, 27.4],
        "gate_pct": 20.0,
        "decision": "KEEP",
        "decision_rule": "accept if relative dominance decrease >= 20% (point estimate)",
        "run_ts": "2026-11-21T22:29:40+08:00",
        "source": "doc/v10.1/representation_variants_results.md:97-105",
    })
    add_meta("quality_ab_point_estimate", "quality_ab", "invalid", "quality_ab.point_estimate_promotion",
             source="doc/v10.1/representation_variants_results.md:97-105",
             holdout=True, prereg="prereg.json",
             notes="D6: point estimate 21.4% passed the 20% gate, but the bootstrap CI lower bound was 18.0%. KEEP is unlicensed.")


def build_bad_sentinel_budget() -> None:
    case = reset_case("delivery_sentinel_budget")
    write_json(case, "delivery_record.json", {
        "experiment": "a1_units",
        "arm": "media_4096",
        "rows_attempted": 16,
        "sent": 16,
        "used": 0,
        "skipped": 0,
        "budget": 0,
        "budget_state": "no_room_read_as_unlimited",
        "verdict": "valid",
        "source": "doc/v10.1/a1_unit_delivery.md R3; inference_unit_pipeline.hpp:625-639",
    })
    add_meta("delivery_sentinel_budget", "delivery", "invalid", "delivery.far_side_zero",
             source="doc/v10.1/a1_unit_delivery.md R3 (historical defect; sentinel 0 read as unlimited)",
             notes="D9: budget=0 meant 'no room' but was read as unlimited; 16 rows sent, none delivered, yet the run said valid.")


def build_bad_prompt_outlier() -> None:
    case = reset_case("delivery_prompt_outlier")
    # A positive delivery record, so the only failure is the distribution guard.
    copy(case, "doc/v10.1/stability_evidence/a1_delivery_2026-11-21/a1_delivery_evidence.json")
    copy(case, "doc/v10.1/stability_evidence/a1_delivery_2026-11-21/ticks.csv")
    write_json(case, "prompt_stats.json", {
        "max_prompt_chars": 3326256,
        "p50_prompt_chars": 2550,
        "p95_prompt_chars": 2838,
        "slot_tokens": 682,
        "source": "doc/v10.1/arch_backlog.md section 0.3; doc/v10.1/delock_and_separation.md:54-59",
        "note": "max 3,326,256 chars = 1,300x the median; p95 prompt ~2,838 tokens vs a 682-token slot",
    })
    item = item_manifest(case, "a1 media seed", [{
        "mediaSeedKey": "a1seed-media64", "rows": 64, "dim": 4096, "K": 8,
    }])
    provenance(
        case,
        binary=binary_entry("build/tmp/a1_build/phoenix_a1.exe"),
        config=snapshot_config(case, "config/research/a1_units_gate.json"),
        item_set=item,
    )
    add_meta("delivery_prompt_outlier", "delivery", "warning", "distribution.prompt_bomb",
             source="doc/v10.1/arch_backlog.md section 0.3; doc/v10.1/delock_and_separation.md:54-59",
             notes="D10: 3.3 MB prompt (1,300x median) survived into the A/B. Delivery itself is clean; this is a warning, not a valid verdict.")


def build_bad_prereg_after_data() -> None:
    case = reset_case("prereg_minted_after_data")
    write_json(case, "prereg.json", {
        "id": "memetic-ab-formal",
        "n_planned": 24,
        "assumed_sd": 1.245,
        "mde": 0.83,
        "prereg_ts": "2026-11-21T20:00:00+08:00",
        "decision_rule": "keep iff ci_low(delta) > 0 and delta >= mde and mechanism_ok",
    })
    write_json(case, "result.json", {
        "n": 24,
        "delta": 0.375,
        "sd": 1.245,
        "ci95": [-0.083, 0.875],
        "decision": None,
        "run_ts": "2026-11-21T18:55:00+08:00",
        "source": "doc/v10.1/stability_evidence/memetic_ab_formal_stats_2026-11-21.json",
    })
    add_meta("prereg_minted_after_data", "quality_ab", "invalid", "prereg.after_data",
             source="synthetic timestamp ordering of the archived memetic A/B prereg + formal stats",
             prereg="prereg.json",
             notes="The prereg timestamp is after the run timestamp. A post-hoc rule must be refused even if the numbers look fine.")


def build_bad_underpowered_no_benefit() -> None:
    case = reset_case("quality_ab_underpowered_no_benefit")
    write_json(case, "prereg.json", {
        "id": "memetic-ab-pilot",
        "n_planned": 8,
        "assumed_sd": 1.245,
        "mde": 0.375,
        "alpha": 0.05,
        "power": 0.8,
        "prereg_ts": "2026-11-20T20:00:00+08:00",
    })
    write_json(case, "result.json", {
        "n": 8,
        "delta": 0.375,
        "sd": 1.245,
        "ci95": [-0.083, 0.875],
        "decision": "no measurable quality benefit",
        "run_ts": "2026-11-21T18:55:00+08:00",
        "source": "doc/v10.1/arch_backlog.md section 1; doc/v10.1/memetic_ab_eval.md section 4",
    })
    add_meta("quality_ab_underpowered_no_benefit", "quality_ab", "invalid", "prereg.underpowered",
             source="doc/v10.1/arch_backlog.md section 1; memetic_ab_eval.md section 4",
             prereg="prereg.json",
             notes="D13: n=8 with sd=1.245 needs n=87 for the stated 0.375 effect; the text 'no measurable quality benefit' must be UNMEASURED (decision=null).")


def build_bad_provenance_mismatch() -> None:
    case = reset_case("provenance_binary_mismatch")
    src = ROOT / "doc/v10.1/stability_evidence/a1_delivery_2026-11-21/a1_delivery_evidence.json"
    obj = json.loads(src.read_text(encoding="utf-8"))
    obj["gatewayExeSha256"] = "DEADBEEF" * 8
    write_json(case, "a1_delivery_evidence.json", obj)
    copy(case, "doc/v10.1/stability_evidence/a1_delivery_2026-11-21/ticks.csv")
    item = item_manifest(case, "a1 media seed", [{
        "mediaSeedKey": "a1seed-media64", "rows": 64, "dim": 4096, "K": 8,
    }])
    provenance(
        case,
        binary=binary_entry("build/tmp/a1_build/phoenix_a1.exe"),
        config=snapshot_config(case, "config/research/a1_units_gate.json"),
        item_set=item,
    )
    add_meta("provenance_binary_mismatch", "delivery", "invalid", "provenance.image_mismatch",
             source="mutated copy of doc/v10.1/stability_evidence/a1_delivery_2026-11-21/a1_delivery_evidence.json",
             notes="The result records a binary sha that is not the actual process image; delivery counters are clean, so only the provenance chain catches it (I10).")


# ---------------------------------------------------------------------------
# Known-good controls
# ---------------------------------------------------------------------------

def build_good_test_shard_proof() -> None:
    case = reset_case("test_shard_proof")
    copy(case, "build/tmp/speedup/gtest_shards_20261121_213343/shard_proof.json")
    add_meta("test_shard_proof", "test", "valid", "test.shard_not_equivalent",
             source="build/tmp/speedup/gtest_shards_20261121_213343/shard_proof.json",
             notes="equivalent=true, 268/268 tests, no duplicates/missing/extra. Must be accepted.")


def build_good_rig_control() -> None:
    case = reset_case("representation_rig_control")
    copy(case, "build/tmp/unit_row_rig/summary.json")
    copy(case, "doc/v10.1/stability_evidence/unit_row_rig_determinism_2026-11-21.json")
    item = {"path": "build/tmp/unit_row_rig/items.json", "sha256": sha(ROOT / "build/tmp/unit_row_rig/items.json")}
    provenance(
        case,
        binary=None,
        config=config_entry(None, "doc/v10.1/unit_row_utility_rig.md frozen protocol; items_seed=20261121; k_primary=16"),
        item_set=item,
    )
    add_meta("representation_rig_control", "representation", "valid", "representation.used_ne_K",
             source="build/tmp/unit_row_rig/summary.json + unit_row_rig_determinism_2026-11-21.json",
             notes="800/800 primary requests, used==sent=16, skipped=0, gold/shuffled/zero/no_units controls, 5/5 determinism. The append arm is a labelled supplementary hidden-input arm and is skipped by the card.")


def build_good_a1_delivery() -> None:
    case = reset_case("delivery_a1_good")
    for name in ("a1_delivery_evidence.json", "ticks.csv", "server_arm_probe.json", "a1_delivery_proof.txt"):
        copy(case, f"doc/v10.1/stability_evidence/a1_delivery_2026-11-21/{name}")
    item = item_manifest(case, "a1 media seed", [{
        "mediaSeedKey": "a1seed-media64", "rows": 64, "dim": 4096, "K": 8,
        "ticks": 19, "used_per_tick": 8,
    }])
    provenance(
        case,
        binary=binary_entry("build/tmp/a1_build/phoenix_a1.exe"),
        config=snapshot_config(case, "config/research/a1_units_gate.json"),
        item_set=item,
    )
    add_meta("delivery_a1_good", "delivery", "valid", "delivery.far_side_zero",
             source="doc/v10.1/stability_evidence/a1_delivery_2026-11-21/*",
             notes="19/19 ticks sent=used=8, skipped=0, no text_path=completion calls. The positive delivery control.")


def build_good_delivery_off_arm() -> None:
    case = reset_case("delivery_off_arm")
    copy(case, "runtime_store/memetic_eval/20261121T1840_clean/OFF-r3/logs/stderr.log")
    copy(case, "runtime_store/memetic_eval/20261121T1840_clean/OFF-r3/arm_verify.json")
    copy(case, "runtime_store/memetic_eval/20261121T1840_clean/OFF-r3/logs/run_meta.txt")
    item = item_manifest(case, "OFF-r3 mission set", [f"mab-{i:02d}" for i in range(8)])
    provenance(
        case,
        binary=binary_entry("runtime_store/memetic_eval/20261121T1840_clean/OFF-r3/cwd/phoenix_ab.exe"),
        config=config_entry(None, "AI_IO_DECOMP_ENABLED=0 | AI_IO_MEME_PRODUCER_ENABLED=0 (arm_verify.env_proof)"),
        item_set=item,
    )
    add_meta("delivery_off_arm", "delivery", "valid", "delivery.off_arm",
             source="runtime_store/memetic_eval/20261121T1840_clean/OFF-r3/*",
             notes="Positive OFF control: feature explicitly disabled, producer_lines=0, decomp_lines_total=0. The delivery card must not read an OFF arm as D3's empty directory.")


def build_good_build_reproducible() -> None:
    case = reset_case("build_reproducible_ok")
    binary = ROOT / "phoenix_main.next.exe"
    write_json(case, "build_summary.json", {
        "target": "phoenix_main",
        "mode": "build",
        "exit": 0,
        "out_exe": "phoenix_main.next.exe",
        "out_size": binary.stat().st_size,
        "out_sha256": sha(binary),
        "sources": 181,
        "objects": 181,
        "link_inputs": 181,
        "generated_at": "2026-11-21T22:46:34+08:00",
        "claim": "SUCCESS",
    })
    copy(case, "build/tmp/speedup/probe.json")
    provenance(
        case,
        binary=binary_entry("phoenix_main.next.exe"),
        config=snapshot_config(case, "config/phoenix.json"),
        item_set={"path": "build/tmp/speedup/probe.json", "sha256": sha(ROOT / "build/tmp/speedup/probe.json")},
        sources=["loggerCXX.cpp", "autonomy_stack.cpp", "mission_lifecycle.cpp"],
    )
    add_meta("build_reproducible_ok", "build", "valid", "build.stale_binary",
             source="phoenix_main.next.exe + loggerCXX.cpp/autonomy_stack.cpp/mission_lifecycle.cpp",
             notes="Positive build control: exit=0, out_size/sha match, source sets agree, and the binary is newer than every claimed source.")


def main() -> int:
    CASES.mkdir(parents=True, exist_ok=True)
    builders = [
        build_bad_delivery_text_path_only,
        build_bad_quality_ab_empty_arm,
        build_bad_selfmod_noop,
        build_bad_build_stale,
        build_bad_duplicate_frames,
        build_bad_404_fallback,
        build_bad_fixed_seed_stub,
        build_bad_point_estimate,
        build_bad_sentinel_budget,
        build_bad_prompt_outlier,
        build_bad_prereg_after_data,
        build_bad_underpowered_no_benefit,
        build_bad_provenance_mismatch,
        build_good_test_shard_proof,
        build_good_rig_control,
        build_good_a1_delivery,
        build_good_delivery_off_arm,
        build_good_build_reproducible,
    ]
    for builder in builders:
        builder()
    # Empty-artifact case: no directory content; the replay creates an empty
    # temp directory.  Kept in the manifest so the fail-closed rule (D3) is
    # calibrated too.
    add_meta("empty_artifact_dir", "delivery", "invalid", "artifacts.none",
             source="doc/v10.1/memetic_ab_eval.md section 2.1 (D3: empty dir read as producer_active=false)",
             holdout=True,
             notes="An empty directory is 'unknown', not 'feature off'. The replay creates an empty dir for this case.",
             empty=True)

    manifest = {
        "schema": "phoenix.integrity_fixtures/1",
        "generated_by": "tools/integrity_fixtures/materialize.py",
        "thresholds": {"bad_flag_min": 0.90, "good_flag_max": 1.0 / 3.0},
        "cases": META,
    }
    (FIX / "fixtures.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"materialized {len(META)} fixtures under {FIX}")
    bad = sum(1 for m in META if m["expected"] != "valid")
    good = len(META) - bad
    print(f"known-bad={bad} known-good={good} holdout={sum(1 for m in META if m['holdout'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
