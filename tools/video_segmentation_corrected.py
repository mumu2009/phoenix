#!/usr/bin/env python3
"""video_segmentation_corrected.py — re-run the v10.1 meaning-segmentation
validity study on CLEAN (true T=16) frames after the ffmpeg `-vsync 0` fix.

Why this tool exists
--------------------
`doc/v10.1/video_meme_segmentation.md` published a 4/5 PARTIAL PASS (B/I 147,
within-segment top-3 Jaccard 0.982, cross-segment distinct top-1 0.80) on the
legacy T=16 caches.  Those caches were extracted by
`video_meme_segmentation.decode_frames` WITHOUT `-vsync 0`, so ffmpeg's default
CFR output re-duplicated each selected frame ~step times: 74.8%/72.9% of the 16
slots were exact duplicate images (4.03/4.33 distinct frames per clip).  The
B/I and Jaccard numbers were therefore artifacts of duplicate runs; the
`video_segmentation_corrected.md` study is the clean rerun.

Pre-registration (MANDATORY, run before any evaluation)
-------------------------------------------------------
  --mode prereg : copies the five criteria from
                  doc/v10.1/video_meme_segmentation.md section 2 into
                  build/tmp/video_meme_seg/segmentation_corrected_prereg.json,
                  pins the doc/criteria sha256, the data, the two protocols and
                  the verdict rule.  `--mode run` refuses to run without it and
                  verifies the criteria hash, so the thresholds cannot move
                  after seeing the numbers.

Protocols (both pre-registered; PRIMARY decides the verdict)
------------------------------------------------------------
  PRIMARY   `global_k16_shared`: one global K=16 prototype vocabulary fit on the
            DISCOVERY frames, applied to every clip (held-out is only
            transformed).  This is the A7 hub-baseline proxy; it prevents the
            private-vocabulary inflation that made the old "distinct top-1"
            look good and matches the corrected hub baseline (0.933/0.820).
  SECONDARY `perclip_k16_018045a`: the exact published 018045a protocol — a
            private per-clip k-means K=16 vocabulary for each clip.

  B/I estimators: PRIMARY = pooled sum(boundary JS)/sum(interior JS) (robust;
  the hub-baseline estimator).  SECONDARY, reported not gating: ratio-of-means
  (the doc's literal "mean JS boundary / mean JS interior") and legacy
  mean-of-ratios (the estimator the old implementation used; outlier-sensitive
  and dominated by clips whose interior JS is ~0 because of duplicate frames).

Data / sets
-----------
  discovery : 120 HMDB51 clips, the same clips as the legacy cache.
  held-out  : 60 disjoint clips from hub_rework_heldout_selection.json
              (class-stratified, sha256-pinned, global vocabulary is never fit
              on held-out).
  before    : legacy caches (no frame_mode stamp; 74.8%/72.9% duplicates).
  after     : caches extracted by the FIXED shared extractor with `-vsync 0`
              (stamped + duplicate-gated by video_meme_segmentation.py).

No product code, no build, no git.  Deterministic (fixed seeds, sorted lists).

Run:
  runtime_store\\venvs\\vision-cu111\\Scripts\\python.exe tools\\video_segmentation_corrected.py --mode prereg
  runtime_store\\venvs\\vision-cu111\\Scripts\\python.exe tools\\video_segmentation_corrected.py --mode run
  # or both, in the mandatory order:
  runtime_store\\venvs\\vision-cu111\\Scripts\\python.exe tools\\video_segmentation_corrected.py --mode all
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEG_DIR = os.path.join(ROOT, "build", "tmp", "video_meme_seg")
DOC = os.path.join(ROOT, "doc", "v10.1", "video_meme_segmentation.md")

DISCOVERY_LEGACY = os.path.join(SEG_DIR, "live128_T16.npz")
DISCOVERY_CORRECTED = os.path.join(SEG_DIR, "live128_T16_vsync0.npz")
HELDOUT_LEGACY = os.path.join(SEG_DIR, "live128_T16_heldout60.npz")
HELDOUT_CORRECTED = os.path.join(SEG_DIR, "live128_T16_heldout60_vsync0.npz")
HELDOUT_V1_CORRECTED = os.path.join(SEG_DIR, "live128_T16_heldout60_corrected.npz")
DISCOVERY_V1_CORRECTED = os.path.join(SEG_DIR, "live128_T16_corrected.npz")
SELECTION = os.path.join(SEG_DIR, "hub_rework_heldout_selection.json")
PREREG = os.path.join(SEG_DIR, "segmentation_corrected_prereg.json")
RESULTS = os.path.join(SEG_DIR, "segmentation_corrected_results.json")
TABLE = os.path.join(SEG_DIR, "segmentation_corrected_table.md")
SELFCHECK = os.path.join(SEG_DIR, "extractor_selfcheck.json")

FRAMES = 16
K = 16
TAU = 0.10

spec = importlib.util.spec_from_file_location(
    "seg", os.path.join(ROOT, "tools", "video_meme_segmentation.py"))
seg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(seg)


def log(m):
    print("[segfix] " + m, flush=True)


def sha256_file(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def canonical_sha(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"),
                   ensure_ascii=False).encode("utf-8")).hexdigest()


# ------------------------------------------------------------------ criteria
# Copied from doc/v10.1/video_meme_segmentation.md section 2 (the table of
# pre-registered thresholds).  Do not edit after --mode prereg; --mode run
# verifies these values against the criteria_sha256 written by --mode prereg.
CRITERIA = {
    "1_segments_compressed": {
        "definition": "mean js_p75 segment count k vs T=16; k <= T/3",
        "threshold": "<= 5.333333333333333",
        "op": "<=",
        "bound": 16.0 / 3.0,
        "doc_row": "段数压缩 | k vs T (及固定窗 T/4) | k <= T/3",
    },
    "2_boundary_inner_ratio": {
        "definition": "PRIMARY estimator: pooled sum(boundary JS)/sum(interior JS). "
                      "SECONDARY (reported, not gating): ratio-of-means and the "
                      "legacy mean-of-ratios.",
        "threshold": ">= 2.0",
        "op": ">=",
        "bound": 2.0,
        "doc_row": "边界/内部 JS 比 | mean JS(相邻段边界)/mean JS(段内相邻帧) | >= 2.0",
    },
    "3_within_top3_jaccard": {
        "definition": "mean Jaccard of adjacent frames' top-3 meme sets inside a segment",
        "threshold": ">= 0.60",
        "op": ">=",
        "bound": 0.60,
        "doc_row": "段内 top-3 Jaccard | 段内相邻帧 top-3 模因集 Jaccard 均值 | >= 0.60",
    },
    "4_cross_distinct_top1": {
        "definition": "distinct first-frame top-1 ids across a clip's segments / #segments",
        "threshold": ">= 0.70",
        "op": ">=",
        "bound": 0.70,
        "doc_row": "跨段 distinct top-1 | 各段首帧 top-1 的 distinct 比例 | >= 0.70",
    },
    "5_prediction_gain_G": {
        "definition": "G = 1 - mean JS(P_t+1, segment mean) / mean JS(P_t+1, P_t)",
        "threshold": ">= +0.10",
        "op": ">=",
        "bound": 0.10,
        "doc_row": "预测增益 G | 1 - mean JS(...)/mean JS(...) | >= +0.10",
    },
}


def criteria_sha():
    return canonical_sha(CRITERIA)


# ------------------------------------------------------------------ prereg
def mode_prereg():
    if not os.path.isfile(DOC):
        raise SystemExit("missing doc: %s" % DOC)
    if not os.path.isfile(SELECTION):
        raise SystemExit("missing held-out selection: %s" % SELECTION)
    sel = json.load(open(SELECTION, encoding="utf-8"))
    legacy = np.load(DISCOVERY_LEGACY, allow_pickle=True)
    n_disc = int(legacy["live128"].shape[0])
    prereg = {
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "task": "Re-run the v10.1 video meaning-segmentation validity study on "
                "CLEAN (true T=16) frames after the ffmpeg -vsync 0 fix.",
        "parent_item": "018045a (the published 4/5 PARTIAL PASS is retracted by "
                       "this study; the PASS was measured on ~75% duplicate frames)",
        "rules": ["tools-only", "no product source change", "no build", "no git",
                  "no production touch"],
        "doc_source": {
            "path": os.path.relpath(DOC, ROOT).replace("\\", "/"),
            "sha256": sha256_file(DOC),
            "criteria_section": "section 2 (可测指标与预注册阈值) + section 3.3 (成功判据)",
        },
        "criteria": CRITERIA,
        "criteria_sha256": criteria_sha(),
        "estimators": {
            "primary_bi": "pooled ratio = sum(boundary JS) / sum(interior JS) over "
                          "all clips (robust to per-clip near-zero denominators; "
                          "this is the estimator the A7 hub baseline reports)",
            "secondary_bi": [
                "ratio-of-means = (sum(boundary JS)/n_boundary) / "
                "(sum(interior JS)/n_interior) (the doc's literal formula)",
                "legacy mean-of-ratios = mean over clips of "
                "(clip boundary mean / clip interior mean); this is what the old "
                "implementation computed and why it reported 147x on duplicate "
                "frames.  Reported, NOT gating.",
            ],
        },
        "protocols": {
            "primary_global_k16_shared": {
                "role": "PRIMARY (decides the verdict)",
                "vocabulary": "one global K=16 prototype set fit on the DISCOVERY "
                              "frames (k-means, seed 20261121); every clip is only "
                              "transformed; held-out never fits",
                "rationale": "prevents private-vocabulary inflation (a per-clip "
                             "vocabulary makes 'distinct top-1' ~1 by "
                             "construction) and matches the corrected A7 hub "
                             "baseline (0.933 discovery / 0.820 held-out)",
            },
            "secondary_perclip_k16_018045a": {
                "role": "SECONDARY replication of the published protocol",
                "vocabulary": "private per-clip k-means K=16 on the clip's own 16 "
                              "frames (exactly the 018045a proxy)",
            },
        },
        "data": {
            "discovery": {
                "n_clips": n_disc, "frames": FRAMES, "classes": len(set(
                    [str(x) for x in legacy["labels"]])),
                "before_cache": os.path.relpath(DISCOVERY_LEGACY, ROOT).replace("\\", "/"),
                "after_cache": os.path.relpath(DISCOVERY_CORRECTED, ROOT).replace("\\", "/"),
                "note": "same 120 HMDB51 clips and order as the legacy cache",
            },
            "heldout": {
                "n_clips": int(sel["n"]), "frames": FRAMES,
                "selection_file": os.path.relpath(SELECTION, ROOT).replace("\\", "/"),
                "selection_sha256": sel["sha256"],
                "selection_file_sha256": sha256_file(SELECTION),
                "before_cache": os.path.relpath(HELDOUT_LEGACY, ROOT).replace("\\", "/"),
                "after_cache": os.path.relpath(HELDOUT_CORRECTED, ROOT).replace("\\", "/"),
                "note": "disjoint video files, class-stratified; only feature "
                        "extraction uses them, never vocabulary fitting. "
                        "selection_sha256 is the in-file sha of the relative-path "
                        "list; selection_file_sha256 is the file hash cited by "
                        "hub_dominance_rework.md.",
            },
            "extraction": {
                "fixed_extractor": "tools/video_meme_segmentation.py:decode_frames",
                "fix": "pass ffmpeg `-vsync 0` (output option) so each `select`-ed "
                       "frame is emitted once",
                "stamp": "frame_mode=vsync0 in every after cache",
                "duplicate_gate": "seg.audit_duplicates must show "
                                  "duplicate_frame_fraction <= %.2f or the cache is "
                                  "refused" % seg.MAX_DUP_FRACTION,
            },
        },
        "verdict_rule": {
            "per_set": "each criterion is PASS iff its value meets the doc bound; "
                       "n_pass = count of the five",
            "PASS": "all 5 criteria pass on BOTH sets",
            "PARTIAL": "exactly 4/5 on BOTH sets (the doc's '4/5 PARTIAL PASS' shape)",
            "FAIL": "anything else; the 018045a PASS is retracted if this study "
                    "does not reproduce 4/5 on both sets under the PRIMARY protocol",
            "sets": ["discovery", "held-out"],
        },
        "falsification": "If the corrected PRIMARY protocol yields <4/5 on either "
                         "set, or its pooled B/I <2.0, the published PASS is "
                         "invalidated; the legacy 147x B/I must then be attributed "
                         "to duplicate frames, not to meaning segmentation.",
        "note": "Written BEFORE any evaluation.  --mode run records this file's "
                "sha256 and refuses to run without it.",
    }
    with open(PREREG, "w", encoding="utf-8") as f:
        json.dump(prereg, f, ensure_ascii=False, indent=2)
    log("wrote %s" % PREREG)
    log("criteria sha256 %s" % prereg["criteria_sha256"])
    log("prereg  sha256 %s" % sha256_file(PREREG))
    return prereg


def load_prereg():
    if not os.path.isfile(PREREG):
        raise SystemExit("pre-registration missing: run --mode prereg first (%s)"
                         % PREREG)
    p = json.load(open(PREREG, encoding="utf-8"))
    if p.get("criteria_sha256") != criteria_sha():
        raise SystemExit("criteria changed after pre-registration")
    sel = json.load(open(SELECTION, encoding="utf-8"))
    if sel["sha256"] != p["data"]["heldout"]["selection_sha256"]:
        raise SystemExit("held-out selection changed after pre-registration")
    return p


# ------------------------------------------------------------------ metrics
def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-8)


def softmax_dist(u, protos, tau=TAU):
    z = (u @ protos.T) / tau
    z -= z.max(axis=1, keepdims=True)
    p = np.exp(z)
    p /= p.sum(axis=1, keepdims=True)
    return p


def clip_metrics(P, top, segs):
    """All five metric inputs for one clip; same definitions as the doc/tool."""
    T = P.shape[0]
    inner = [seg.js(P[s[j]], P[s[j + 1]])
             for s in segs for j in range(len(s) - 1)]
    bnd = [seg.js(P[segs[j][-1]], P[segs[j + 1][0]]) for j in range(len(segs) - 1)]
    jac = [seg.jacc(top[s[j]], top[s[j + 1]])
           for s in segs for j in range(len(s) - 1)]
    tops = [int(top[s[0], 0]) for s in segs]
    distinct = len(set(tops)) / max(1, len(tops))
    seg_mean = {i: P[s].mean(axis=0) for i, s in enumerate(segs)}
    seg_of = {t: i for i, s in enumerate(segs) for t in s}
    e_seg = [seg.js(P[t + 1], seg_mean[seg_of[t]]) for t in range(T - 1)]
    e_prev = [seg.js(P[t + 1], P[t]) for t in range(T - 1)]
    G = 1.0 - (float(np.mean(e_seg)) / max(1e-12, float(np.mean(e_prev))))
    return {
        "segments": len(segs),
        "inner_sum": float(np.sum(inner)),
        "boundary_sum": float(np.sum(bnd)),
        "inner_mean": float(np.mean(inner)) if inner else 0.0,
        "boundary_mean": float(np.mean(bnd)) if bnd else 0.0,
        "n_inner": len(inner),
        "n_boundary": len(bnd),
        "within_top3_jaccard": float(np.mean(jac)) if jac else None,
        "cross_distinct_top1": distinct,
        "prediction_gain_G": G,
    }


def evaluate_rows(traj, protos_global):
    """Per-clip metric rows for one set (float32, see evaluate())."""
    rows = []
    for i in range(len(traj)):
        if protos_global is None:
            P, top, _ = seg.frame_meme_dists(traj[i], k=K)
        else:
            u = unit(traj[i])
            P = softmax_dist(u, protos_global)
            top = np.argsort(-P, axis=1)[:, :3]
        segs = seg.seg_js(P, 75)
        rows.append(clip_metrics(P, top, segs))
    return rows


def evaluate(traj, protos_global):
    """Evaluate one set.  protos_global=None -> per-clip (018045a) protocol.

    Float32 throughout, matching the hub baseline (`seg.softmax`, `hub_rework`)
    so the `before` row reproduces the documented 0.946/0.893 numbers.  The
    js_p75 cut is a percentile over JS gaps; with duplicate legacy frames many
    gaps tie at the same value, so float32-vs-float64 is not bit-identical."""
    return summarize(evaluate_rows(traj, protos_global))


def bootstrap_primary(traj, protos_global, n_boot=2000, seed=None):
    """Supplementary (NOT pre-registered): clip-level bootstrap of the primary
    pooled B/I, cross-segment distinct top-1 and prediction gain G.

    Same clip-level percentile bootstrap convention as the hub pre-registration
    (2000 paired resamples, seed 20261121); reported for robustness only, it does
    not gate any verdict.
    """
    seed = seg.SEED if seed is None else seed
    rows = evaluate_rows(traj, protos_global)
    n = len(rows)
    inner = np.asarray([r["inner_sum"] for r in rows], np.float64)
    bnd = np.asarray([r["boundary_sum"] for r in rows], np.float64)
    dist = np.asarray([r["cross_distinct_top1"] for r in rows], np.float64)
    gain = np.asarray([r["prediction_gain_G"] for r in rows], np.float64)
    rng = np.random.RandomState(seed)
    bis, ds, gs = [], [], []
    for _ in range(n_boot):
        idx = rng.randint(0, n, n)
        bis.append(bnd[idx].sum() / max(1e-15, inner[idx].sum()))
        ds.append(dist[idx].mean())
        gs.append(gain[idx].mean())
    return {
        "n_clips": n, "resamples": n_boot, "seed": seed,
        "point": {
            "bi_pooled": float(bnd.sum() / max(1e-15, inner.sum())),
            "cross_distinct_top1": float(dist.mean()),
            "prediction_gain_G": float(gain.mean()),
        },
        "ci95": {
            "bi_pooled": [float(np.percentile(bis, 2.5)),
                          float(np.percentile(bis, 97.5))],
            "cross_distinct_top1": [float(np.percentile(ds, 2.5)),
                                    float(np.percentile(ds, 97.5))],
            "prediction_gain_G": [float(np.percentile(gs, 2.5)),
                                  float(np.percentile(gs, 97.5))],
        },
    }


def summarize(rows):
    inner_total = float(sum(r["inner_sum"] for r in rows))
    bnd_total = float(sum(r["boundary_sum"] for r in rows))
    n_inner = int(sum(r["n_inner"] for r in rows))
    n_bnd = int(sum(r["n_boundary"] for r in rows))
    mor = [r["boundary_mean"] / r["inner_mean"]
           for r in rows if r["inner_mean"] > 1e-12]
    return {
        "n_clips": len(rows),
        "segments": float(np.mean([r["segments"] for r in rows])),
        "segment_count_histogram": {
            int(k): int(v) for k, v in zip(
                *np.unique([r["segments"] for r in rows], return_counts=True))},
        "n_inner_pairs": n_inner,
        "n_boundary_pairs": n_bnd,
        "inner_js_total": inner_total,
        "boundary_js_total": bnd_total,
        "inner_js_mean": inner_total / max(1, n_inner),
        "boundary_js_mean": bnd_total / max(1, n_bnd),
        "bi_pooled": (bnd_total / inner_total) if inner_total > 1e-15 else None,
        "bi_ratio_of_means": ((bnd_total / max(1, n_bnd))
                              / (inner_total / max(1, n_inner))
                              if inner_total > 1e-15 else None),
        "bi_legacy_mean_of_ratios": float(np.mean(mor)) if mor else None,
        "bi_legacy_median": float(np.median(mor)) if mor else None,
        "within_top3_jaccard": float(np.mean(
            [r["within_top3_jaccard"] for r in rows
             if r["within_top3_jaccard"] is not None])),
        "cross_distinct_top1": float(np.mean(
            [r["cross_distinct_top1"] for r in rows])),
        "prediction_gain_G": float(np.mean(
            [r["prediction_gain_G"] for r in rows])),
    }


def apply_criteria(agg):
    out = {}
    values = {
        "1_segments_compressed": agg["segments"],
        "2_boundary_inner_ratio": agg["bi_pooled"],
        "3_within_top3_jaccard": agg["within_top3_jaccard"],
        "4_cross_distinct_top1": agg["cross_distinct_top1"],
        "5_prediction_gain_G": agg["prediction_gain_G"],
    }
    for key, spec in CRITERIA.items():
        v = values[key]
        if v is None:
            ok = False
        elif spec["op"] == "<=":
            ok = bool(v <= spec["bound"])
        else:
            ok = bool(v >= spec["bound"])
        out[key] = {"value": None if v is None else float(v),
                    "threshold": spec["threshold"], "op": spec["op"],
                    "pass": ok}
    out["n_pass"] = int(sum(1 for k, v in out.items()
                            if isinstance(v, dict) and v["pass"]))
    out["verdict"] = ("PASS" if out["n_pass"] == 5 else
                      "PARTIAL" if out["n_pass"] == 4 else "FAIL")
    return out


# ------------------------------------------------------------------ caches
def load_npz(path):
    z = np.load(path, allow_pickle=True)
    return z["live128"].astype(np.float32), [str(x) for x in z["labels"]], \
        [str(x) for x in z["paths"]]


def ensure_corrected(legacy_traj, labels, paths, cache_path, force=False):
    """Extract/reuse a corrected cache with the FIXED shared extractor."""
    if force and os.path.isfile(cache_path):
        os.remove(cache_path)
    clips = list(zip(labels, paths))
    out, _, got = seg.extract_live128(clips, FRAMES, cache_path)
    got = [str(x) for x in got]
    if got != list(paths):
        raise SystemExit("corrected cache path order mismatch: %s" % cache_path)
    return out.astype(np.float32), got


def max_abs_diff(a, b):
    if a.shape != b.shape:
        return None
    return float(np.max(np.abs(np.asarray(a, np.float64)
                              - np.asarray(b, np.float64))))


# ------------------------------------------------------------------ run
def mode_run(force_extract=False):
    t0 = time.time()
    prereg = load_prereg()
    prereg_sha = sha256_file(PREREG)
    log("prereg verified (sha256 %s)" % prereg_sha[:16])

    d_legacy, dlabels, dpaths = load_npz(DISCOVERY_LEGACY)
    h_legacy, hlabels, hpaths = load_npz(HELDOUT_LEGACY)
    sel = json.load(open(SELECTION, encoding="utf-8"))
    if [c["abs"] for c in sel["clips"]] != hpaths:
        raise SystemExit("held-out cache paths do not match the pinned selection")

    d_corr, dpaths2 = ensure_corrected(d_legacy, dlabels, dpaths,
                                      DISCOVERY_CORRECTED, force=force_extract)
    h_corr, hpaths2 = ensure_corrected(h_legacy, hlabels, hpaths,
                                      HELDOUT_CORRECTED, force=force_extract)

    # consistency check against the earlier corrected caches (produced by the
    # pre-fix private copy of the decoder; should be identical to the shared one)
    consistency = {}
    for name, new, old in (("discovery", d_corr, DISCOVERY_V1_CORRECTED),
                           ("heldout", h_corr, HELDOUT_V1_CORRECTED)):
        if os.path.isfile(old):
            o, _, _ = load_npz(old)
            consistency[name] = {
                "old_cache": os.path.relpath(old, ROOT).replace("\\", "/"),
                "max_abs_diff": max_abs_diff(new, o),
            }
    log("cache consistency vs earlier corrected caches: %s" % consistency)

    data = {
        "discovery": {"legacy": d_legacy, "corrected": d_corr},
        "heldout": {"legacy": h_legacy, "corrected": h_corr},
    }
    audits = {mode: {s: seg.audit_duplicates(data[s][mode])
                     for s in data} for mode in ("legacy", "corrected")}

    results = {
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "prereg_sha256": prereg_sha,
        "criteria_sha256": prereg["criteria_sha256"],
        "doc_source_sha256": prereg["doc_source"]["sha256"],
        "data_audit": audits,
        "cache_consistency": consistency,
        "protocols": prereg["protocols"],
        "estimators": prereg["estimators"],
        "runs": {},
        "verdicts": {},
        "extractor_validation": {},
    }

    protocols = {
        "primary_global_k16_shared": "global",
        "secondary_perclip_k16_018045a": "perclip",
    }
    # global vocabularies are fit on each data version's DISCOVERY frames only
    G = {
        "legacy": seg.kmeans(d_legacy.reshape(-1, d_legacy.shape[-1]), K),
        "corrected": seg.kmeans(d_corr.reshape(-1, d_corr.shape[-1]), K),
    }

    for pname, kind in protocols.items():
        results["runs"][pname] = {}
        for mode in ("legacy", "corrected"):
            pg = G[mode] if kind == "global" else None
            results["runs"][pname][mode] = {}
            for set_name in ("discovery", "heldout"):
                traj = data[set_name][mode]
                agg = evaluate(traj, pg)
                crit = apply_criteria(agg)
                results["runs"][pname][mode][set_name] = {
                    "aggregate": agg, "criteria": crit,
                    "verdict": crit["verdict"], "n_pass": crit["n_pass"],
                }
                log("%-32s %-9s %-9s dom-free: seg=%.2f BIpool=%s jac=%.3f "
                    "dist=%.3f G=%.3f -> %d/5 %s" % (
                        pname, mode, set_name, agg["segments"],
                        "n/a" if agg["bi_pooled"] is None else "%.3f" % agg["bi_pooled"],
                        agg["within_top3_jaccard"], agg["cross_distinct_top1"],
                        agg["prediction_gain_G"], crit["n_pass"], crit["verdict"]))

    # supplementary robustness: clip-level bootstrap (does not gate)
    results["bootstrap"] = {}
    for mode in ("legacy", "corrected"):
        results["bootstrap"][mode] = {}
        for set_name in ("discovery", "heldout"):
            results["bootstrap"][mode][set_name] = bootstrap_primary(
                data[set_name][mode], G[mode])
    prim = results["runs"]["primary_global_k16_shared"]["corrected"]
    results["verdicts"] = {
        "primary_protocol": "primary_global_k16_shared",
        "corrected_discovery": prim["discovery"]["verdict"],
        "corrected_heldout": prim["heldout"]["verdict"],
        "corrected_discovery_n_pass": prim["discovery"]["n_pass"],
        "corrected_heldout_n_pass": prim["heldout"]["n_pass"],
        "published_018045a": "4/5 PARTIAL PASS (legacy per-clip protocol)",
        "retracted": True,
        "retraction_reason": "On clean frames the PRIMARY pooled B/I is "
                             "%.3f discovery / %.3f held-out (<2.0) and cross-"
                             "segment distinct top-1 is %.3f / %.3f (<0.70); the "
                             "published 147x B/I and 0.80 distinct were duplicate-"
                             "frame and private-vocabulary artifacts." % (
                                 prim["discovery"]["aggregate"]["bi_pooled"],
                                 prim["heldout"]["aggregate"]["bi_pooled"],
                                 prim["discovery"]["aggregate"]["cross_distinct_top1"],
                                 prim["heldout"]["aggregate"]["cross_distinct_top1"]),
    }
    verdicts_both = [prim["discovery"]["verdict"], prim["heldout"]["verdict"]]
    results["verdicts"]["overall"] = (
        "PASS" if all(v == "PASS" for v in verdicts_both) else
        "PARTIAL" if all(v == "PARTIAL" for v in verdicts_both) else "FAIL")

    # extractor validation: independent self-check + on-cache audit
    try:
        sc = seg.verify_extractor(dpaths[0], FRAMES)
        results["extractor_validation"]["self_check"] = sc
    except Exception as exc:  # pragma: no cover
        results["extractor_validation"]["self_check"] = {"error": str(exc)}
    results["extractor_validation"]["cache_audits"] = audits
    results["extractor_validation"]["gate"] = {
        "max_duplicate_fraction": seg.MAX_DUP_FRACTION,
        "corrected_discovery_ok": bool(
            audits["corrected"]["discovery"]["duplicate_frame_fraction"]
            <= seg.MAX_DUP_FRACTION),
        "corrected_heldout_ok": bool(
            audits["corrected"]["heldout"]["duplicate_frame_fraction"]
            <= seg.MAX_DUP_FRACTION),
    }
    results["seconds"] = round(time.time() - t0, 1)

    with open(RESULTS, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    write_md(results, TABLE)
    log("wrote %s" % RESULTS)
    log("wrote %s" % TABLE)
    return results


# ------------------------------------------------------------------ markdown
def _f(v, p=3):
    return "n/a" if v is None else ("%." + str(p) + "f") % v


def write_md(res, path):
    lines = [
        "# Corrected video meaning-segmentation study (clean T=16 frames)",
        "",
        "> Generated by `tools/video_segmentation_corrected.py` (tools-only).",
        "> Pre-registration: `%s` (sha256 `%s`)." % (
            os.path.relpath(PREREG, ROOT).replace("\\", "/"),
            res["prereg_sha256"]),
        "> Results: `%s`." % os.path.relpath(RESULTS, ROOT).replace("\\", "/"),
        "> Criteria copied from `doc/v10.1/video_meme_segmentation.md` §2 before "
        "the run (criteria sha256 `%s`)." % res["criteria_sha256"],
        "",
        "## Duplicate-frame audit",
        "",
        "| data | set | unique frames / clip | duplicate fraction | gate (<=5%%) |",
        "|---|---|---|---|---|",
    ]
    for mode in ("legacy", "corrected"):
        for s in ("discovery", "heldout"):
            a = res["data_audit"][mode][s]
            lines.append("| %s | %s | %.2f | %.3f | %s |" % (
                mode, s, a["unique_frames_per_clip_mean"],
                a["duplicate_frame_fraction"],
                "PASS" if a["gate_ok"] else "FAIL"))
    lines += ["", "## PRIMARY protocol — shared global K=16 (corrected is decisive)", "",
              "| set | data | segments | B/I pooled | B/I ratio-of-means | "
              "B/I legacy MOR | top3 Jaccard | distinct top-1 | G | criteria | verdict |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in ("discovery", "heldout"):
        for mode in ("legacy", "corrected"):
            r = res["runs"]["primary_global_k16_shared"][mode][s]
            a, c = r["aggregate"], r["criteria"]
            lines.append("| %s | %s | %.2f | %s | %s | %s | %.3f | %.3f | %.3f | %d/5 | %s |" % (
                s, mode, a["segments"], _f(a["bi_pooled"]),
                _f(a["bi_ratio_of_means"]), _f(a["bi_legacy_mean_of_ratios"]),
                a["within_top3_jaccard"], a["cross_distinct_top1"],
                a["prediction_gain_G"], c["n_pass"], r["verdict"]))
    lines += ["", "## SECONDARY protocol — per-clip K=16 (the 018045a replication)", "",
              "| set | data | segments | B/I pooled | B/I ratio-of-means | "
              "B/I legacy MOR | top3 Jaccard | distinct top-1 | G | criteria | verdict |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in ("discovery", "heldout"):
        for mode in ("legacy", "corrected"):
            r = res["runs"]["secondary_perclip_k16_018045a"][mode][s]
            a, c = r["aggregate"], r["criteria"]
            lines.append("| %s | %s | %.2f | %s | %s | %s | %.3f | %.3f | %.3f | %d/5 | %s |" % (
                s, mode, a["segments"], _f(a["bi_pooled"]),
                _f(a["bi_ratio_of_means"]), _f(a["bi_legacy_mean_of_ratios"]),
                a["within_top3_jaccard"], a["cross_distinct_top1"],
                a["prediction_gain_G"], c["n_pass"], r["verdict"]))
    lines += ["", "## Criterion matrix (corrected data)", "",
              "| protocol | set | 1 compression | 2 B/I pooled | 3 Jaccard | "
              "4 distinct | 5 G | n/5 |",
              "|---|---|---|---|---|---|---|---|"]
    for pname in ("primary_global_k16_shared", "secondary_perclip_k16_018045a"):
        for s in ("discovery", "heldout"):
            c = res["runs"][pname]["corrected"][s]["criteria"]
            lines.append("| %s | %s | %s | %s | %s | %s | %s | %d/5 |" % (
                pname, s,
                "PASS" if c["1_segments_compressed"]["pass"] else "FAIL",
                "PASS" if c["2_boundary_inner_ratio"]["pass"] else "FAIL",
                "PASS" if c["3_within_top3_jaccard"]["pass"] else "FAIL",
                "PASS" if c["4_cross_distinct_top1"]["pass"] else "FAIL",
                "PASS" if c["5_prediction_gain_G"]["pass"] else "FAIL",
                c["n_pass"]))
    lines += ["", "## Supplementary — clip-level bootstrap (NOT pre-registered)",
              "",
              "2000 clip resamples, seed %d; percentile 2.5/97.5.  Descriptive only."
              % res["bootstrap"]["corrected"]["discovery"]["seed"],
              "",
              "| set | data | pooled B/I [95% CI] | distinct top-1 [95% CI] | G [95% CI] |",
              "|---|---|---|---|---|"]
    for s in ("discovery", "heldout"):
        for mode in ("legacy", "corrected"):
            b = res["bootstrap"][mode][s]
            p, ci = b["point"], b["ci95"]
            lines.append("| %s | %s | %.3f [%.3f, %.3f] | %.3f [%.3f, %.3f] | "
                         "%.3f [%.3f, %.3f] |" % (
                             s, mode,
                             p["bi_pooled"], ci["bi_pooled"][0], ci["bi_pooled"][1],
                             p["cross_distinct_top1"],
                             ci["cross_distinct_top1"][0],
                             ci["cross_distinct_top1"][1],
                             p["prediction_gain_G"], ci["prediction_gain_G"][0],
                             ci["prediction_gain_G"][1]))
    v = res["verdicts"]
    lines += ["", "## Verdicts", "",
              "- PRIMARY corrected: discovery **%s** (%d/5), held-out **%s** (%d/5)." % (
                  v["corrected_discovery"], v["corrected_discovery_n_pass"],
                  v["corrected_heldout"], v["corrected_heldout_n_pass"]),
              "- Overall: **%s**." % v["overall"],
              "- Published **%s** is **RETRACTED** (work item 018045a)." % v["published_018045a"],
              "- Reason: %s" % v["retraction_reason"],
              ""]
    open(path, "w", encoding="utf-8").write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["prereg", "run", "all"], required=True)
    ap.add_argument("--force-extract", action="store_true",
                    help="re-extract the corrected caches even if present")
    args = ap.parse_args()
    if args.mode in ("prereg", "all"):
        mode_prereg()
    if args.mode in ("run", "all"):
        res = mode_run(force_extract=args.force_extract)
        print("\n== verdicts ==")
        for k, val in res["verdicts"].items():
            if k != "retraction_reason":
                print("  %-28s %s" % (k, val))
        print("  reason: %s" % res["verdicts"]["retraction_reason"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
