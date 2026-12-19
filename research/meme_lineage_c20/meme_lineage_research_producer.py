#!/usr/bin/env python3
"""C18 research-only carrier-evidence producer for new application-format artifacts.

This is a *research producer*, not host wiring and not production. It emits NEW
FrameMemeSet-format JSONL artifacts from real C13 recorded lineage events and a
separate C18 carrier-evidence record per artifact. It never edits existing
runtime artifacts, never writes a MemeHit lineage field, and never declares
lineage identity on its own: the lineage identity written into a new artifact is
an explicit mirror of the read-only C17 side table and is checked field-for-field
by the audit.

Commands:
  produce --side-table FILE --events ID[,ID...] --git-repo DIR --out-dir DIR
  audit   --side-table FILE --valid-evidence FILE --negative-evidence FILE
          --artifact-root DIR [--git-repo DIR] [--out FILE] [--details FILE]
          [--c17-tool EXE --fixture-evidence FILE] [--app-artifacts-dir DIR]

The C17 side table is an input and is never written. The C17 evidence schema
(carrier-evidence/1) is not changed; C18 adds carrier-evidence/2 with one new
evidence_kind, research_producer_artifact, whose flags are fixture_only=false
and observed_in_application=false.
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
from typing import Any, Dict, Iterable, List, Optional, Tuple

ALLOWED = {
    "prompt_budget.json": "config/rsi_mutable/prompt_budget.json",
    "genome_control.json": "config/rsi_mutable/genome_control.json",
    "budget.prompt": "config/rsi_mutable/prompts/budget.prompt",
    "format.prompt": "config/rsi_mutable/prompts/format.prompt",
    "ifd.prompt": "config/rsi_mutable/prompts/ifd.prompt",
    "longctx.prompt": "config/rsi_mutable/prompts/longctx.prompt",
}
BUNDLE_DEFINITION = (
    "C13 full mutable-config carrier bundle: prompt_budget.json, "
    "genome_control.json, prompts/budget.prompt, prompts/format.prompt, "
    "prompts/ifd.prompt, prompts/longctx.prompt; LF-normalised files with "
    "'=== <path> (LF) ===' headers, joined by LF."
)
KIND_FIXTURE = "research_fixture_artifact"
KIND_OBSERVED = "application_artifact_observed"
KIND_PRODUCER = "research_producer_artifact"
DIGEST_SUBJECT_RECORD = "artifact_record_bytes_without_line_terminator"
DIGEST_SUBJECT_BUNDLE = "c13_recorded_carrier_bundle_text_lf"
LINEAGE_CONSTRUCT = "c13_recorded_lineage_identity"
COPY_EVIDENCE_CONSTRUCT = "replica_trace_copy_evidence_lineage"
BINDING_CONSTRUCT = "c18_research_producer_lineage_binding"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def lf(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def json_line(obj: Any, sort_keys: bool = True) -> bytes:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=sort_keys).encode("utf-8")


def read_jsonl(path: Path) -> Tuple[List[Any], int]:
    records: List[Any] = []
    parse_errors = 0
    with path.open("r", encoding="utf-8", newline="") as f:
        for raw in f:
            line = raw.rstrip("\r\n")
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except Exception:
                parse_errors += 1
    return records, parse_errors


def write_jsonl(path: Path, records: Iterable[Any]) -> bytes:
    payload = b"".join(json_line(r) + b"\n" for r in records)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return payload


def load_side_table(path: Path, wanted_ids: Optional[Iterable[str]] = None):
    """Read the C17 side table read-only.

    Returns (header, wanted_entries, labels, counts). The full table is never
    mutated and no output path is created here.
    """
    wanted = set(wanted_ids or [])
    header: Optional[Dict[str, Any]] = None
    entries: Dict[str, Dict[str, Any]] = {}
    labels: set[str] = set()
    entries_total = 0
    parse_errors = 0
    with path.open("r", encoding="utf-8", newline="") as f:
        for raw in f:
            line = raw.rstrip("\r\n")
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                parse_errors += 1
                continue
            if header is None:
                if obj.get("record_type") != "application_lineage_side_table_header":
                    raise RuntimeError("side table missing header record")
                if obj.get("schema_version") != "application-lineage-side-table/1":
                    raise RuntimeError("side table schema_version mismatch")
                if obj.get("key") != "event_id":
                    raise RuntimeError("side table key must be event_id")
                if obj.get("identity_construct") != LINEAGE_CONSTRUCT:
                    raise RuntimeError("side table identity_construct mismatch")
                if obj.get("identity_source") != "lineage_identity":
                    raise RuntimeError("side table identity_source mismatch")
                header = obj
                continue
            if obj.get("record_type") != "application_lineage_side_table_entry":
                raise RuntimeError("side table contains a non-entry record")
            if obj.get("schema_version") != "application-lineage-side-table-entry/1":
                raise RuntimeError("side table entry schema_version mismatch")
            if obj.get("research_only") is not True or obj.get("read_only") is not True:
                raise RuntimeError("side table entry must be research_only/read_only")
            if obj.get("identity_source") != "lineage_identity":
                raise RuntimeError("side table entry identity_source mismatch")
            entries_total += 1
            for label in obj.get("frame_labels") or []:
                labels.add(label)
            if obj.get("event_id") in wanted:
                entries[obj["event_id"]] = obj
    if header is None:
        raise RuntimeError("side table has no header")
    if parse_errors:
        raise RuntimeError(f"side table has {parse_errors} parse errors")
    if entries_total != header.get("entry_count"):
        raise RuntimeError("side table entry_count does not match header")
    return header, entries, labels, {"entries_total": entries_total, "parse_errors": parse_errors}


def git_show(repo: Path, commit: str, rel: str) -> Optional[bytes]:
    try:
        return subprocess.check_output(
            ["git", "-C", str(repo), "show", f"{commit}:{rel}"],
            stderr=subprocess.DEVNULL,
            timeout=60,
        )
    except Exception:
        return None


def bundle_text(files: Dict[str, bytes]) -> bytes:
    parts: List[bytes] = []
    for base, rel in ALLOWED.items():
        if base in files:
            header = f"=== {rel} (LF) ===\n".encode("utf-8")
            parts.append(header + lf(files[base]))
    return b"\n".join(parts)


def reconstruct_bundle(repo: Path, entry: Dict[str, Any]) -> Dict[str, Any]:
    prov = entry.get("provenance") or {}
    commit = prov.get("candidate_commit") or prov.get("parent_commit")
    if not commit:
        raise RuntimeError(f"{entry.get('event_id')}: no git commit in provenance")
    files: Dict[str, bytes] = {}
    for base, rel in ALLOWED.items():
        blob = git_show(repo, commit, rel)
        if blob is not None:
            files[base] = blob
    if not files:
        raise RuntimeError(f"{entry.get('event_id')}: no carrier files at commit {commit}")
    text = bundle_text(files)
    digest = sha256_bytes(text)
    recorded = prov.get("carrier_bundle_hash")
    if recorded != digest:
        raise RuntimeError(
            f"{entry.get('event_id')}: carrier bundle hash mismatch "
            f"(recorded {recorded}, actual {digest})"
        )
    file_rows = [
        {
            "name": base,
            "path": ALLOWED[base],
            "sha256": sha256_bytes(files[base]),
            "bytes": len(files[base]),
        }
        for base in ALLOWED
        if base in files
    ]
    return {
        "git_commit": commit,
        "source_path": prov.get("source_path"),
        "files": file_rows,
        "bundle_sha256": digest,
        "bundle_bytes": len(text),
        "bundle_text": text,
        "hash_verified_from_git": True,
    }


def make_artifact(entry: Dict[str, Any], bundle: Dict[str, Any], tick: int,
                  scope: str, with_binding: bool) -> Dict[str, Any]:
    labels = list(entry.get("frame_labels") or [])
    if not labels:
        labels = ["annotation/c13/unlabeled"]
    n = len(labels)
    hits = []
    for label in labels:
        hits.append({
            "memeId": label,
            "weight": 1.0 / n,
            "confidence": 1.0,
            "modality": "lineage_annotation",
            "spanBegin": 0,
            "spanEnd": bundle["bundle_bytes"],
            "extractorId": "c18-research-producer/1",
        })
    obj: Dict[str, Any] = {
        "dim": 0,
        "frameIndex": entry.get("generation", 0),
        "hits": hits,
        "modality": "lineage_annotation",
        "rows": 0,
        "scope": scope,
        "tick": tick,
        "timeMs": 0,
        "tsMs": entry.get("time_ms", 0),
    }
    if not with_binding:
        obj["control"] = "label_only_unbound"
        obj["hits_lineage_blind"] = True
        obj["frame_labels_are_annotation_only"] = True
        return obj

    obj.update({
        "event_id": entry["event_id"],
        "parent_event_id": entry.get("parent_event_id"),
        "carrier_id": entry["carrier_id"],
        "carrier_digest": bundle["bundle_sha256"],
        "carrier_digest_algorithm": "sha256",
        "carrier_digest_subject": DIGEST_SUBJECT_BUNDLE,
        "lineage_identity": json.loads(json.dumps(entry["lineage_identity"])),
        "lineage_identity_construct": LINEAGE_CONSTRUCT,
        "lineage_identity_source": "lineage_identity",
        "lineage_identity_mirror_only": True,
        "lineage_identity_derived_from_this_artifact": False,
        "lineage_identity_derived_from_frame_label": False,
        "lineage_identity_derived_from_selection": False,
        "lineage_identity_derived_from_fidelity": False,
        "lineage_identity_derived_from_replica_trace_copy_evidence": False,
        "replica_trace_copy_evidence_construct": COPY_EVIDENCE_CONSTRUCT,
        "replica_trace_copy_evidence_used_as_identity": False,
        "lineage_binding_construct": BINDING_CONSTRUCT,
        "lineage_binding_research_only": True,
        "lineage_binding_mode": "mirror_of_c17_side_table",
        "carrier_evidence_is_not_lineage_identity": True,
        "frame_labels_are_annotation_only": True,
        "hits_lineage_blind": True,
        "meme_ids_are_c13_annotation_labels_not_kvmstore_verified": True,
        "lineage_binding": {
            "construct": BINDING_CONSTRUCT,
            "artifact_kind": "research_producer_artifact",
            "new_artifact_only": True,
            "retroactive_injection": False,
            "producer": "C18 research producer (tools/meme_lineage_research_producer.py)",
        },
        "carrier_bundle": {
            "construct": "c13_recorded_carrier_bundle",
            "definition": BUNDLE_DEFINITION,
            "sha256": bundle["bundle_sha256"],
            "bytes": bundle["bundle_bytes"],
            "files": bundle["files"],
            "bundle_source_commit": bundle["git_commit"],
            "bundle_source_path": bundle["source_path"],
            "hash_verified_from_git": bundle["hash_verified_from_git"],
        },
        "produced_by": "C18 research producer; new research artifact; no host or production wiring",
    })
    return obj


def build_evidence(evidence_id: str, artifact: Dict[str, Any], artifact_ref: str,
                   line_index: int, record_bytes: bytes, file_sha: str, file_bytes: int,
                   entry: Dict[str, Any], bundle: Dict[str, Any]) -> Dict[str, Any]:
    ev = {
        "schema_version": "carrier-evidence/2",
        "record_type": "carrier_evidence",
        "research_only": True,
        "read_only": True,
        "evidence_id": evidence_id,
        "event_id": artifact["event_id"],
        "carrier_id": artifact["carrier_id"],
        "carrier_digest": sha256_bytes(record_bytes),
        "digest_algorithm": "sha256",
        "carrier_digest_subject": DIGEST_SUBJECT_RECORD,
        "artifact": {
            "ref": artifact_ref,
            "ref_resolution": "relative_to_evidence_file",
            "sha256": file_sha,
            "bytes": file_bytes,
            "line_index": line_index,
            "span_begin": 0,
            "span_end": bundle["bundle_bytes"],
        },
        "evidence_kind": KIND_PRODUCER,
        "observed_in_application": False,
        "fixture_only": False,
        "producer": "C18 research producer (tools/meme_lineage_research_producer.py)",
        "notes": (
            "New research-producer application-format artifact derived from the recorded C13 "
            "carrier bundle; not an observed production transmission and not a fixture. "
            "Lineage identity in the artifact mirrors the C17 side table and is never created "
            "or amended by this evidence."
        ),
        "lineage_identity_derived_from_this_evidence": False,
        "carrier_evidence_is_not_lineage_identity": True,
    }
    return ev


def validate_evidence_fields(ev: Dict[str, Any]) -> Tuple[bool, str]:
    for f in ("evidence_id", "event_id", "carrier_id", "carrier_digest",
              "artifact", "producer", "notes"):
        if not ev.get(f):
            return False, f"missing required field {f}"
    if not ev.get("research_only") or not ev.get("read_only"):
        return False, "carrier evidence must be research_only/read_only"
    if (not ev.get("carrier_evidence_is_not_lineage_identity")
            or ev.get("lineage_identity_derived_from_this_evidence")):
        return False, "carrier evidence must not create or derive lineage identity"
    if ev.get("digest_algorithm") != "sha256":
        return False, "only sha256 carrier digests are accepted"
    if ev.get("carrier_digest_subject") != DIGEST_SUBJECT_RECORD:
        return False, "unexpected carrier digest subject"
    cid = ev.get("carrier_digest")
    fsha = (ev.get("artifact") or {}).get("sha256")
    if not (isinstance(cid, str) and len(cid) == 64 and all(c in "0123456789abcdef" for c in cid)):
        return False, "carrier digest must be 64 lowercase hex chars"
    if not (isinstance(fsha, str) and len(fsha) == 64 and all(c in "0123456789abcdef" for c in fsha)):
        return False, "artifact digest must be 64 lowercase hex chars"
    res = (ev.get("artifact") or {}).get("ref_resolution")
    if res not in ("relative_to_evidence_file", "absolute"):
        return False, "artifact_ref_resolution must be relative_to_evidence_file or absolute"
    if ev.get("fixture_only") and ev.get("observed_in_application"):
        return False, "fixture_only and observed_in_application cannot both be true"
    kind = ev.get("evidence_kind")
    if kind == KIND_FIXTURE:
        if not ev.get("fixture_only") or ev.get("observed_in_application"):
            return False, "research_fixture_artifact must set fixture_only=true and observed_in_application=false"
    elif kind == KIND_OBSERVED:
        if ev.get("fixture_only") or not ev.get("observed_in_application"):
            return False, "application_artifact_observed must set observed_in_application=true and fixture_only=false"
    elif kind == KIND_PRODUCER:
        if ev.get("fixture_only") or ev.get("observed_in_application"):
            return False, "research_producer_artifact must set fixture_only=false and observed_in_application=false"
    else:
        return False, "unknown carrier evidence_kind"
    return True, "ok"


def join_evidence(entry: Optional[Dict[str, Any]], ev: Dict[str, Any],
                  actual_record_digest: str, actual_file_digest: str) -> Dict[str, Any]:
    ok, detail = validate_evidence_fields(ev)
    if not ok:
        return {"status": "invalid_evidence", "verified": False, "detail": detail}
    if entry is None:
        return {"status": "event_not_found", "verified": False,
                "detail": "event_id is not present in the read-only side table"}
    if entry.get("carrier_id") != ev.get("carrier_id"):
        return {"status": "carrier_id_mismatch", "verified": False,
                "detail": "carrier_id does not match the side-table entry"}
    if actual_record_digest != ev.get("carrier_digest"):
        return {"status": "carrier_digest_mismatch", "verified": False,
                "detail": "artifact record digest does not match carrier_digest"}
    if actual_file_digest != (ev.get("artifact") or {}).get("sha256"):
        return {"status": "artifact_file_digest_mismatch", "verified": False,
                "detail": "artifact file digest does not match artifact.sha256"}
    return {"status": "joined", "verified": True,
            "detail": "artifact record verified and joined by event_id/carrier_id/digests"}


def artifact_has_lineage_in_hits(artifact: Dict[str, Any]) -> int:
    bad = 0
    for hit in artifact.get("hits") or []:
        if not isinstance(hit, dict):
            continue
        for key in ("event_id", "parent_event_id", "carrier_id", "carrier_digest",
                    "lineage_identity", "lineage_admitted"):
            if key in hit:
                bad += 1
                break
    return bad


def verify_artifact_binding(artifact: Dict[str, Any], entry: Dict[str, Any],
                            bundle: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    checks: Dict[str, bool] = {}
    checks["artifact_event_id_matches"] = artifact.get("event_id") == entry.get("event_id")
    checks["artifact_parent_event_id_matches"] = (
        artifact.get("parent_event_id") == entry.get("parent_event_id")
    )
    checks["artifact_carrier_id_matches"] = artifact.get("carrier_id") == entry.get("carrier_id")
    checks["artifact_lineage_identity_mirrors_side_table"] = (
        artifact.get("lineage_identity") == entry.get("lineage_identity")
    )
    expected_bundle = (entry.get("provenance") or {}).get("carrier_bundle_hash")
    checks["artifact_carrier_digest_matches_recorded_bundle"] = (
        artifact.get("carrier_digest") == expected_bundle
    )
    checks["artifact_carrier_digest_subject_correct"] = (
        artifact.get("carrier_digest_subject") == DIGEST_SUBJECT_BUNDLE
    )
    checks["artifact_identity_construct_correct"] = (
        artifact.get("lineage_identity_construct") == LINEAGE_CONSTRUCT
    )
    checks["artifact_identity_source_is_lineage_identity"] = (
        artifact.get("lineage_identity_source") == "lineage_identity"
    )
    checks["artifact_identity_is_mirror_only"] = (
        artifact.get("lineage_identity_mirror_only") is True
        and artifact.get("lineage_identity_derived_from_this_artifact") is False
    )
    checks["artifact_identity_not_from_label_selection_fidelity_replica"] = (
        artifact.get("lineage_identity_derived_from_frame_label") is False
        and artifact.get("lineage_identity_derived_from_selection") is False
        and artifact.get("lineage_identity_derived_from_fidelity") is False
        and artifact.get("lineage_identity_derived_from_replica_trace_copy_evidence") is False
        and artifact.get("replica_trace_copy_evidence_used_as_identity") is False
    )
    checks["artifact_binding_construct_correct"] = (
        artifact.get("lineage_binding_construct") == BINDING_CONSTRUCT
        and artifact.get("lineage_binding_research_only") is True
    )
    checks["artifact_hits_have_no_lineage_fields"] = artifact_has_lineage_in_hits(artifact) == 0
    cb = artifact.get("carrier_bundle") or {}
    checks["artifact_carrier_bundle_hash_matches_recorded"] = (
        cb.get("sha256") == expected_bundle
    )
    checks["artifact_carrier_bundle_claims_git_verification"] = (
        cb.get("hash_verified_from_git") is True
    )
    if bundle is not None:
        checks["artifact_carrier_bundle_reverified_from_git"] = (
            bundle.get("bundle_sha256") == expected_bundle
            and cb.get("sha256") == bundle.get("bundle_sha256")
            and cb.get("files") == bundle.get("files")
        )
    else:
        checks["artifact_carrier_bundle_reverified_from_git"] = False
    all_ok = all(checks.values())
    failed = [k for k, v in checks.items() if not v]
    return {"all_checks_passed": all_ok, "checks": checks, "failed_checks": failed}


def make_valid_evidence_and_artifacts(header: Dict[str, Any], entries: Dict[str, Dict[str, Any]],
                                      event_ids: List[str], git_repo: Path,
                                      out_dir: Path) -> Dict[str, Any]:
    # 1. Reconstruct and verify every recorded carrier bundle from the C13 git repo.
    bundles: Dict[str, Dict[str, Any]] = {}
    verification_rows = []
    for eid in event_ids:
        entry = entries[eid]
        bundle = reconstruct_bundle(git_repo, entry)
        bundles[eid] = bundle
        verification_rows.append({
            "event_id": eid,
            "carrier_id": entry.get("carrier_id"),
            "recorded_carrier_bundle_hash": entry["provenance"]["carrier_bundle_hash"],
            "reconstructed_carrier_bundle_hash": bundle["bundle_sha256"],
            "reconstructed_from_git_commit": bundle["git_commit"],
            "git_repo": str(git_repo),
            "hash_verified": True,
            "files": bundle["files"],
            "bundle_bytes": bundle["bundle_bytes"],
        })
    verify_path = out_dir / "carrier_bundle_verification.json"
    verify_path.parent.mkdir(parents=True, exist_ok=True)
    verify_path.write_text(json.dumps({
        "schema_version": "c18-carrier-bundle-verification/1",
        "research_only": True,
        "read_only_source": True,
        "all_hashes_verified": True,
        "verifications": verification_rows,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    # 2. New application-format artifacts, one per event, with explicit binding.
    artifact_objs = []
    for i, eid in enumerate(event_ids, start=1):
        artifact_objs.append(make_artifact(entries[eid], bundles[eid], i,
                                           "c18-research-producer", True))
    artifacts_dir = out_dir / "artifacts"
    evidence_dir = out_dir / "evidence"
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    evidence_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = artifacts_dir / "research_producer_frame_meme_sets.jsonl"
    artifact_bytes = write_jsonl(artifact_path, artifact_objs)
    lines = artifact_bytes.split(b"\n")
    if lines and lines[-1] == b"":
        lines = lines[:-1]
    file_sha = sha256_bytes(artifact_bytes)
    file_size = len(artifact_bytes)

    # 3. Separate carrier-evidence records for those exact artifact lines.
    evidence_objs = []
    for i, (eid, art) in enumerate(zip(event_ids, artifact_objs)):
        rec = lines[i]
        evidence_objs.append(build_evidence(
            f"c18/ev/producer/{eid}", art,
            "../artifacts/research_producer_frame_meme_sets.jsonl",
            i, rec, file_sha, file_size, entries[eid], bundles[eid]))
    evidence_path = evidence_dir / "research_producer_carrier_evidence.jsonl"
    write_jsonl(evidence_path, evidence_objs)

    # 4. Label-only unbound control: same C13 annotation label, no lineage fields,
    #    no evidence record. It must remain unjoined.
    label_only = make_artifact(entries[event_ids[0]], bundles[event_ids[0]], 1,
                               "c18-label-only-unbound-control", False)
    label_only_path = artifacts_dir / "label_only_unbound_frame_meme_sets.jsonl"
    write_jsonl(label_only_path, [label_only])

    # 5. Negative-control artifact: valid event/carrier but tampered identity mirror.
    mutated = json.loads(json.dumps(artifact_objs[0]))
    mutated["scope"] = "c18-negative-control-mutated-binding"
    mutated["negative_control"] = "identity mirror deliberately mutated; must fail C18 binding audit"
    mutated["lineage_identity"]["basis"] = "frame_label"
    mutated["lineage_identity"]["chain_event_ids"] = mutated["lineage_identity"]["chain_event_ids"][-1:]
    neg_artifact_path = artifacts_dir / "negative_mutated_binding_frame_meme_sets.jsonl"
    neg_artifact_bytes = write_jsonl(neg_artifact_path, [mutated])
    neg_line = neg_artifact_bytes.split(b"\n")[0]
    neg_file_sha = sha256_bytes(neg_artifact_bytes)
    neg_evidence = build_evidence(
        "c18/ev/negative/mutated-binding", mutated,
        "../artifacts/negative_mutated_binding_frame_meme_sets.jsonl",
        0, neg_line, neg_file_sha, len(neg_artifact_bytes), entries[event_ids[0]],
        bundles[event_ids[0]])
    neg_evidence["evidence_id"] = "c18/ev/negative/mutated-binding"
    neg_evidence["notes"] = (
        "Negative control: artifact record digest is valid but its lineage identity mirror was "
        "deliberately mutated. C17-style join must succeed; the C18 binding audit must reject it."
    )

    # 6. Negative evidence records against valid artifact lines.
    valid0 = json.loads(json.dumps(evidence_objs[0]))
    valid1 = json.loads(json.dumps(evidence_objs[1]))
    other_entry = entries[event_ids[1]]

    def clone(base: Dict[str, Any], eid: str) -> Dict[str, Any]:
        c = json.loads(json.dumps(base))
        c["evidence_id"] = eid
        return c

    negs: List[Dict[str, Any]] = [neg_evidence]
    x = clone(valid0, "c18/ev/negative/record-digest-tampered")
    x["carrier_digest"] = "0" * 64
    x["notes"] = "Negative control: wrong artifact-record digest."
    negs.append(x)
    x = clone(valid0, "c18/ev/negative/carrier-id-mismatch")
    x["carrier_id"] = other_entry["carrier_id"]
    x["notes"] = "Negative control: carrier_id belongs to another side-table event."
    negs.append(x)
    x = clone(valid0, "c18/ev/negative/event-not-in-side-table")
    x["event_id"] = "evt/c18/not-in-side-table"
    x["notes"] = "Negative control: event_id absent from the C17 side table."
    negs.append(x)
    x = clone(valid0, "c18/ev/negative/identity-derived-from-evidence")
    x["lineage_identity_derived_from_this_evidence"] = True
    x["notes"] = "Negative control: evidence claims to derive lineage identity."
    negs.append(x)
    x = clone(valid0, "c18/ev/negative/file-digest-mismatch")
    x["artifact"]["sha256"] = "0" * 64
    x["notes"] = "Negative control: wrong whole-artifact digest."
    negs.append(x)
    x = clone(valid0, "c18/ev/negative/artifact-record-missing")
    x["artifact"]["line_index"] = 999
    x["notes"] = "Negative control: artifact line index does not exist."
    negs.append(x)
    x = clone(valid0, "c18/ev/negative/observed-flag-for-producer-kind")
    x["observed_in_application"] = True
    x["notes"] = "Negative control: producer artifact must not claim observed_in_application."
    negs.append(x)
    x = clone(valid0, "c18/ev/negative/fixture-kind-mislabeled")
    x["evidence_kind"] = KIND_FIXTURE
    x["fixture_only"] = False
    x["observed_in_application"] = False
    x["notes"] = "Negative control: fixture kind must keep fixture_only=true."
    negs.append(x)
    # keep valid1 referenced only positively; use it to make a second malformed record
    x = clone(valid1, "c18/ev/negative/span-artifact-line-wrong-file")
    x["artifact"]["line_index"] = 0
    x["notes"] = "Negative control: valid line 0 exists; digest still matches, so this is not a failure by itself."
    # Deliberately not part of the failure set unless the record references another file;
    # we reference line 0 with the same artifact file and the evidence for event 1, which
    # will reach the digest stage and fail carrier_digest_mismatch. Keep it.
    negs.append(x)

    neg_evidence_path = evidence_dir / "negative_carrier_evidence.jsonl"
    write_jsonl(neg_evidence_path, negs)

    manifest = {
        "schema_version": "c18-research-producer-manifest/1",
        "research_only": True,
        "new_artifacts_only": True,
        "retroactive_injection": False,
        "production_modified": False,
        "host_integration": False,
        "api_calls": 0,
        "a_b_runs": 0,
        "live_writes": 0,
        "fixture_only": False,
        "evidence_kind": KIND_PRODUCER,
        "observed_in_application": False,
        "selected_events": event_ids,
        "shared_frame_label": (entries[event_ids[0]].get("frame_labels") or [None])[0],
        "shared_generation": entries[event_ids[0]].get("generation"),
        "label_collision_across_selected_events": True,
        "carrier_bundles_verified_from_git": len(event_ids),
        "artifact_file": str(artifact_path),
        "artifact_sha256": file_sha,
        "artifact_bytes": file_size,
        "artifact_lines": len(artifact_objs),
        "evidence_file": str(evidence_path),
        "evidence_records": len(evidence_objs),
        "label_only_control_file": str(label_only_path),
        "negative_artifact_file": str(neg_artifact_path),
        "negative_evidence_file": str(neg_evidence_path),
        "negative_evidence_records": len(negs),
        "note": (
            "New research artifacts only. The selected events are three distinct C13 events "
            "sharing the same annotation label and generation; joins use event_id/carrier_id/"
            "digests, never labels. No MemeHit field was changed and no production artifact "
            "was edited."
        ),
    }
    (out_dir / "producer_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "artifact_path": str(artifact_path),
        "artifact_sha256": file_sha,
        "artifact_bytes": file_size,
        "artifact_lines": len(artifact_objs),
        "artifact_line_bytes": [sha256_bytes(x) for x in lines],
        "evidence_path": str(evidence_path),
        "evidence_records": len(evidence_objs),
        "label_only_path": str(label_only_path),
        "negative_artifact_path": str(neg_artifact_path),
        "negative_evidence_path": str(neg_evidence_path),
        "verification_path": str(verify_path),
        "manifest_path": str(out_dir / "producer_manifest.json"),
    }


def extract_line(content: bytes, line_index: int) -> Optional[bytes]:
    if line_index < 0:
        return None
    start = 0
    idx = 0
    while start <= len(content):
        end = content.find(b"\n", start)
        if end < 0:
            end = len(content)
        length = end - start
        if length > 0 and content[start + length - 1:start + length] == b"\r":
            length -= 1
        if idx == line_index:
            return content[start:start + length]
        if end == len(content):
            break
        start = end + 1
        idx += 1
    return None


def scan_artifacts(root: Path, labels: set[str]) -> Dict[str, Any]:
    stats: Dict[str, Any] = {
        "available": root.exists(),
        "scan_root": str(root),
        "jsonl_files_scanned": 0,
        "files_with_frame_meme_set_artifacts": 0,
        "lines_scanned": 0,
        "artifact_lines": 0,
        "non_artifact_lines": 0,
        "parse_errors": 0,
        "hit_objects": 0,
        "lines_with_event_id": 0,
        "lines_with_parent_event_id": 0,
        "lines_with_carrier_id": 0,
        "lines_with_carrier_digest": 0,
        "lines_with_lineage_identity": 0,
        "lines_with_any_carrier_evidence_field": 0,
        "hits_with_event_id": 0,
        "hits_with_carrier_id": 0,
        "hits_with_lineage_or_carrier_fields": 0,
        "hits_whose_meme_id_equals_a_c13_frame_label": 0,
        "example_files": [],
    }
    if not stats["available"]:
        return stats
    for path in sorted(root.rglob("*.jsonl")):
        stats["jsonl_files_scanned"] += 1
        file_has_artifact = False
        try:
            data = path.read_bytes()
        except Exception:
            continue
        for raw in data.split(b"\n"):
            line = raw.rstrip(b"\r")
            if not line:
                continue
            stats["lines_scanned"] += 1
            try:
                obj = json.loads(line.decode("utf-8"))
            except Exception:
                stats["parse_errors"] += 1
                continue
            if not isinstance(obj, dict) or not isinstance(obj.get("hits"), list) or "frameIndex" not in obj:
                stats["non_artifact_lines"] += 1
                continue
            stats["artifact_lines"] += 1
            file_has_artifact = True
            if "event_id" in obj:
                stats["lines_with_event_id"] += 1
            if "parent_event_id" in obj:
                stats["lines_with_parent_event_id"] += 1
            if "carrier_id" in obj:
                stats["lines_with_carrier_id"] += 1
            if "carrier_digest" in obj:
                stats["lines_with_carrier_digest"] += 1
            if "lineage_identity" in obj:
                stats["lines_with_lineage_identity"] += 1
            if any(k in obj for k in ("event_id", "parent_event_id", "carrier_id",
                                      "carrier_digest", "lineage_identity")):
                stats["lines_with_any_carrier_evidence_field"] += 1
            for hit in obj["hits"]:
                if not isinstance(hit, dict):
                    continue
                stats["hit_objects"] += 1
                if "event_id" in hit:
                    stats["hits_with_event_id"] += 1
                if "carrier_id" in hit:
                    stats["hits_with_carrier_id"] += 1
                if any(k in hit for k in ("event_id", "parent_event_id", "carrier_id",
                                         "carrier_digest", "lineage_identity", "lineage_admitted")):
                    stats["hits_with_lineage_or_carrier_fields"] += 1
                if hit.get("memeId") in labels:
                    stats["hits_whose_meme_id_equals_a_c13_frame_label"] += 1
        if file_has_artifact:
            stats["files_with_frame_meme_set_artifacts"] += 1
            if len(stats["example_files"]) < 3:
                stats["example_files"].append(str(path))
    stats["zero_application_carrier_evidence"] = stats["lines_with_any_carrier_evidence_field"] == 0
    return stats


def run_audit(args: argparse.Namespace) -> int:
    side_table = Path(args.side_table)
    valid_evidence_path = Path(args.valid_evidence)
    negative_evidence_path = Path(args.negative_evidence)
    artifact_root = Path(args.artifact_root)
    git_repo = Path(args.git_repo) if args.git_repo else None

    valid_records, valid_parse_errors = read_jsonl(valid_evidence_path)
    neg_records, neg_parse_errors = read_jsonl(negative_evidence_path)
    wanted = {r.get("event_id") for r in valid_records + neg_records if isinstance(r, dict)}
    header, entries, labels, side_counts = load_side_table(side_table, wanted)

    verified_bundles: Dict[str, Dict[str, Any]] = {}
    bundle_errors: Dict[str, str] = {}
    if git_repo is not None:
        for eid, entry in entries.items():
            try:
                verified_bundles[eid] = reconstruct_bundle(git_repo, entry)
            except Exception as exc:
                bundle_errors[eid] = str(exc)

    def audit_one(ev: Dict[str, Any], evidence_path: Path) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "evidence_id": ev.get("evidence_id"),
            "event_id": ev.get("event_id"),
            "carrier_id": ev.get("carrier_id"),
            "evidence_kind": ev.get("evidence_kind"),
            "fixture_only": ev.get("fixture_only"),
            "observed_in_application": ev.get("observed_in_application"),
            "artifact_ref": (ev.get("artifact") or {}).get("ref"),
            "line_index": (ev.get("artifact") or {}).get("line_index"),
            "status": None,
            "verified": False,
            "binding_verified": False,
            "full_verified": False,
            "detail": "",
            "binding": None,
        }
        artifact_ref = (ev.get("artifact") or {}).get("ref")
        if not artifact_ref:
            result["status"] = "invalid_evidence"
            result["detail"] = "missing artifact.ref"
            return result
        if (ev.get("artifact") or {}).get("ref_resolution") == "absolute":
            artifact_path = Path(artifact_ref)
        else:
            artifact_path = evidence_path.parent / artifact_ref
        try:
            content = artifact_path.read_bytes()
        except Exception as exc:
            result["status"] = "artifact_read_error"
            result["detail"] = f"cannot read artifact file: {artifact_path}: {exc}"
            return result
        line_index = (ev.get("artifact") or {}).get("line_index")
        rec = extract_line(content, int(line_index)) if isinstance(line_index, int) else None
        if rec is None:
            result["status"] = "artifact_record_missing"
            result["detail"] = "artifact line_index does not exist"
            return result
        actual_record = sha256_bytes(rec)
        actual_file = sha256_bytes(content)
        entry = entries.get(ev.get("event_id"))
        joined = join_evidence(entry, ev, actual_record, actual_file)
        result["status"] = joined["status"]
        result["verified"] = joined["verified"]
        result["detail"] = joined["detail"]
        if joined["status"] == "joined":
            try:
                art = json.loads(rec.decode("utf-8"))
            except Exception as exc:
                result["binding"] = {"all_checks_passed": False,
                                     "failed_checks": ["artifact_json_parse_failed"],
                                     "error": str(exc)}
                result["detail"] = "artifact line is not valid JSON"
                return result
            bundle = verified_bundles.get(ev.get("event_id"))
            binding = verify_artifact_binding(art, entry, bundle)
            result["binding"] = binding
            result["binding_verified"] = binding["all_checks_passed"]
            result["full_verified"] = bool(joined["verified"] and binding["all_checks_passed"])
            if not binding["all_checks_passed"]:
                result["detail"] = "joined cryptographically but C18 binding audit failed: " + \
                    ",".join(binding["failed_checks"])
        return result

    valid_results = [audit_one(ev, valid_evidence_path) for ev in valid_records if isinstance(ev, dict)]
    neg_results = [audit_one(ev, negative_evidence_path) for ev in neg_records if isinstance(ev, dict)]

    def count(results: List[Dict[str, Any]], key: str) -> int:
        return sum(1 for r in results if r.get(key))

    valid_counts = {
        "records": len(valid_results),
        "parse_errors": valid_parse_errors,
        "joined": sum(1 for r in valid_results if r["status"] == "joined"),
        "binding_verified": count(valid_results, "binding_verified"),
        "full_verified": count(valid_results, "full_verified"),
        "fixture_only": sum(1 for r in valid_results if r.get("fixture_only")),
        "observed_in_application": sum(1 for r in valid_results if r.get("observed_in_application")),
    }
    status_counts: Dict[str, int] = {}
    for r in neg_results:
        s = r.get("status") or "unknown"
        status_counts[s] = status_counts.get(s, 0) + 1
    neg_counts = {
        "records": len(neg_results),
        "parse_errors": neg_parse_errors,
        "by_status": status_counts,
        "joined_cryptographically": sum(1 for r in neg_results if r["status"] == "joined"),
        "joined_but_binding_failed": sum(
            1 for r in neg_results if r["status"] == "joined" and not r["binding_verified"]),
        "full_verified": count(neg_results, "full_verified"),
    }

    new_scan = scan_artifacts(artifact_root, labels)
    real_root = Path(args.app_artifacts_dir) if args.app_artifacts_dir else None
    real_scan = scan_artifacts(real_root, labels) if real_root else {
        "available": False, "scan_root": None}

    # Artifact coverage for the new artifact root.
    referenced = set()
    for ev, res in [(e, r) for e, r in zip(valid_records, valid_results)] + \
                    [(e, r) for e, r in zip(neg_records, neg_results)]:
        if res.get("status") in ("joined", "carrier_digest_mismatch",
                                 "artifact_file_digest_mismatch", "carrier_id_mismatch",
                                 "event_not_found"):
            ref = (ev.get("artifact") or {}).get("ref")
            li = (ev.get("artifact") or {}).get("line_index")
            if ref and isinstance(li, int):
                resolved = (valid_evidence_path.parent / ref).resolve()
                referenced.add((str(resolved), li))
    coverage = {"artifact_lines_total": 0, "artifact_lines_referenced": 0,
                "unreferenced_lines": 0, "unreferenced_label_matching_lines": 0,
                "label_based_joins_accepted": 0}
    for path in sorted(artifact_root.rglob("*.jsonl")):
        data = path.read_bytes()
        lines = data.split(b"\n")
        if lines and lines[-1] == b"":
            lines = lines[:-1]
        for idx, raw in enumerate(lines):
            try:
                obj = json.loads(raw.rstrip(b"\r").decode("utf-8"))
            except Exception:
                continue
            # Coverage is over application-format artifact lines only, not over
            # carrier-evidence records that may live under the same root.
            if not (isinstance(obj, dict) and isinstance(obj.get("hits"), list)
                    and "frameIndex" in obj):
                continue
            coverage["artifact_lines_total"] += 1
            if (str(path.resolve()), idx) in referenced:
                coverage["artifact_lines_referenced"] += 1
                continue
            coverage["unreferenced_lines"] += 1
            if any(hit.get("memeId") in labels for hit in obj.get("hits", [])
                   if isinstance(hit, dict)):
                coverage["unreferenced_label_matching_lines"] += 1

    fixture_baseline = None
    if args.c17_tool and args.fixture_evidence:
        try:
            fixture_out = artifact_root.parent / "c17_fixture_join_baseline.json"
            proc = subprocess.run(
                [str(args.c17_tool), "join", "--side-table", str(side_table),
                 "--carrier-evidence", str(args.fixture_evidence),
                 "--audit-out", str(fixture_out)],
                capture_output=True, text=True, timeout=300)
            if proc.returncode == 0 and fixture_out.exists():
                fb = json.loads(fixture_out.read_text(encoding="utf-8"))
                fixture_baseline = {
                    "c17_join_exit": proc.returncode,
                    "joined": fb.get("join_results", {}).get("joined"),
                    "joined_fixture_only": fb.get("join_results", {}).get("joined_fixture_only"),
                    "joined_observed_application": fb.get("join_results", {}).get("joined_observed_application"),
                    "real_application_carrier_evidence_gap_closed": fb.get("carrier_evidence_gap", {}).get("real_application_carrier_evidence_gap_closed"),
                    "audit": str(fixture_out),
                }
            else:
                fixture_baseline = {"c17_join_exit": proc.returncode,
                                    "stderr": proc.stderr[:2000]}
        except Exception as exc:
            fixture_baseline = {"error": str(exc)}

    audit = {
        "schema_version": "meme-lineage-research-producer/c18-audit",
        "research_only": True,
        "read_only": True,
        "side_table": {
            "path": str(side_table),
            "sha256": sha256_bytes(side_table.read_bytes()),
            "header_entry_count": header.get("entry_count"),
            "entries_loaded_for_audit": len(entries),
            "labels_loaded": sorted(labels),
            "entries_total": side_counts["entries_total"],
        },
        "valid_research_producer_evidence": valid_counts,
        "negative_controls": neg_counts,
        "valid_evidence_details": valid_results,
        "negative_evidence_details": neg_results,
        "artifact_coverage": coverage,
        "new_artifact_scan": new_scan,
        "real_application_artifacts": real_scan,
        "carrier_bundle_reverification": {
            "git_repo": str(git_repo) if git_repo else None,
            "reverified_event_ids": sorted(verified_bundles.keys()),
            "errors": bundle_errors,
        },
        "c17_fixture_baseline": fixture_baseline,
        "naming_separation": {
            "recorded_lineage_identity_construct": LINEAGE_CONSTRUCT,
            "copy_evidence_lineage_construct": COPY_EVIDENCE_CONSTRUCT,
            "copy_evidence_lineage_used_as_identity": False,
            "fidelity_gate_used_as_identity": False,
            "selection_used_as_identity": False,
            "frame_labels_used_as_identity": False,
            "label_used_for_join": False,
            "evidence_can_create_lineage_identity": False,
        },
        "evidence_boundary": {
            "evidence_kind": KIND_PRODUCER,
            "fixture_only": False,
            "observed_in_application": False,
            "production_observed_joins": 0,
            "verified_non_fixture_research_producer_joins": valid_counts["full_verified"],
            "research_producer_evidence_boundary_closed": valid_counts["full_verified"] > 0,
            "production_application_evidence_boundary_closed": False,
            "note": (
                "C18 closes the research-producer boundary: new artifacts carry explicit "
                "lineage binding, carrier evidence joins the C17 side table by "
                "event_id/carrier_id/digests, and the binding audit verifies the mirror and "
                "the git-reconstructed carrier bundle. It does not claim production "
                "observation and makes no host wiring change."
            ),
        },
        "human_verification_gate": {
            "required": True,
            "verified": False,
            "events_human_verified": 0,
            "promotion_allowed": False,
            "note": "No event is marked human-verified; no promotion path is added or exercised.",
        },
        "ok": True,
    }
    out_path = Path(args.out) if args.out else artifact_root.parent / "audit.json"
    out_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.details:
        details = []
        for r in valid_results + neg_results:
            details.append(r)
        write_jsonl(Path(args.details), details)
    print(json.dumps({
        "ok": True,
        "valid_evidence_records": valid_counts["records"],
        "valid_joined": valid_counts["joined"],
        "valid_binding_verified": valid_counts["binding_verified"],
        "valid_full_verified": valid_counts["full_verified"],
        "negative_records": neg_counts["records"],
        "negative_joined_cryptographically": neg_counts["joined_cryptographically"],
        "negative_joined_but_binding_failed": neg_counts["joined_but_binding_failed"],
        "audit": str(out_path),
    }, ensure_ascii=False))
    return 0


def cmd_produce(args: argparse.Namespace) -> int:
    side = Path(args.side_table)
    out_dir = Path(args.out_dir)
    event_ids = [x for x in args.events.split(",") if x]
    header, entries, labels, counts = load_side_table(side, event_ids)
    missing = [e for e in event_ids if e not in entries]
    if missing:
        raise SystemExit("events not found in side table: " + ",".join(missing))
    if args.git_repo is None:
        raise SystemExit("--git-repo is required to verify the recorded carrier bundles")
    git_repo = Path(args.git_repo)
    for eid in event_ids:
        if not (entries[eid].get("provenance") or {}).get("carrier_bundle_hash"):
            raise SystemExit(f"{eid}: no recorded carrier_bundle_hash")
    result = make_valid_evidence_and_artifacts(header, entries, event_ids, git_repo, out_dir)
    print(json.dumps({"ok": True, **result}, ensure_ascii=False))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("produce")
    p.add_argument("--side-table", required=True)
    p.add_argument("--events", required=True)
    p.add_argument("--git-repo", required=True)
    p.add_argument("--out-dir", required=True)

    a = sub.add_parser("audit")
    a.add_argument("--side-table", required=True)
    a.add_argument("--valid-evidence", required=True)
    a.add_argument("--negative-evidence", required=True)
    a.add_argument("--artifact-root", required=True)
    a.add_argument("--git-repo")
    a.add_argument("--out")
    a.add_argument("--details")
    a.add_argument("--c17-tool")
    a.add_argument("--fixture-evidence")
    a.add_argument("--app-artifacts-dir")

    args = ap.parse_args(argv)
    if args.cmd == "produce":
        return cmd_produce(args)
    if args.cmd == "audit":
        return run_audit(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
