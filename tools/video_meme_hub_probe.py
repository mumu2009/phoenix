#!/usr/bin/env python3
"""video_meme_hub_probe.py — P1 (hub damping + IPR floor) and P3 (PELT + IPR)
on the cached live128 T=16 trajectories (120 HMDB clips).

Reuses the segmentation prototype (`tools/video_meme_segmentation.py`) for the
meme proxy (global K=16 prototypes, softmax(cos/tau)), JS, Jaccard, and the
js_p75 segmentation. Adds:

  P1  hub_damping in {off, wsum/(1+deg), IDF} x ipr_floor in {off, on}
      -> top-meme dominance rate, B/I, within-segment Jaccard, G, segments.
      acceptance: dominance down >= 20% AND B/I not down > 10% (vs off/off).

  P3  exact optimal-partitioning changepoint (the PELT objective) with a BIC
      penalty on the embedding trajectory; optional IPR floor smoothing.
      -> B/I, segment-count variance, within-segment Jaccard, count histogram.
      acceptance: B/I >= js_p75 baseline AND segment-count variance down >=25%.

Deterministic: fixed prototype seed in the imported module; no clock RNG.
Run: runtime_store\\venvs\\vision-cu111\\Scripts\\python.exe tools\\video_meme_hub_probe.py
"""

import importlib.util
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "build", "tmp", "video_meme_seg", "live128_T16.npz")
OUT = os.path.join(ROOT, "build", "tmp", "video_meme_seg")
TAU = 0.10
K = 16

spec = importlib.util.spec_from_file_location(
    "seg", os.path.join(ROOT, "tools", "video_meme_segmentation.py"))
seg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(seg)


# --------------------------------------------------------------- distributions
def build_distributions(traj):
    """Global-prototype frame distributions P (N,T,K)."""
    N, T, D = traj.shape
    flat = traj.reshape(-1, D)
    protos = seg.kmeans(flat, K)
    x = flat / np.maximum(np.linalg.norm(flat, axis=1, keepdims=True), 1e-8)
    z = (x @ protos.T) / TAU
    z -= z.max(axis=1, keepdims=True)
    p = np.exp(z)
    p /= p.sum(axis=1, keepdims=True)
    return p.reshape(N, T, K), protos


def top_sets(P, k=3):
    return np.argsort(-P, axis=-1)[..., :k]


def ipr_floor(P):
    """Per-frame typical-set truncation (memetic_existence.hpp:280-289)."""
    out = np.array(P, copy=True)
    for i in range(out.shape[0]):
        for t in range(out.shape[1]):
            p = out[i, t]
            s = p.sum()
            if s <= 0:
                continue
            p = p / s
            ipr = 1.0 / np.sum(p * p)
            floor = 1.0 / (ipr + np.sqrt(max(1.0, ipr)))
            p2 = np.where(p < floor, 0.0, p)
            if p2.sum() <= 0:
                p2 = np.zeros_like(p)
                p2[np.argmax(p)] = 1.0
            out[i, t] = p2 / p2.sum()
    return out


def hub_damping(P, mode):
    """Global specificity weights applied to prototype columns.

    wsum/(1+deg): wsum_j = total soft mass of prototype j; deg_j = #frames where
    j is in the top-3 (co-activation proxy for graph degree). IDF: same df with
    log((N+1)/(df+1)).
    """
    if mode == "off":
        return P
    tops = top_sets(P, 3)
    N, T, _ = P.shape
    frames = N * T
    df = np.zeros(K)
    for i in range(N):
        for t in range(T):
            for j in tops[i, t]:
                df[j] += 1
    wsum = P.sum(axis=(0, 1))
    if mode == "wsum/(1+deg)":
        d = wsum / (1.0 + df)
    elif mode == "IDF":
        d = np.log((frames + 1.0) / (df + 1.0)) + 1e-6
    else:
        raise ValueError(mode)
    d = d / max(1e-9, d.mean())
    out = P * d[None, None, :]
    return out / np.maximum(1e-9, out.sum(axis=-1, keepdims=True))


# --------------------------------------------------------------- metrics
def dominance(P):
    tops = np.argmax(P, axis=-1)                       # (N,T)
    flat = tops.reshape(-1)
    counts = np.bincount(flat, minlength=K)
    global_share = counts.max() / max(1, len(flat))
    per_clip = [max(np.bincount(tops[i], minlength=K)) / P.shape[1]
                for i in range(P.shape[0])]
    return float(global_share), float(np.mean(per_clip))


def eval_p(P, method="js_p75"):
    """Per-clip metrics on distribution sequence P (N,T,K)."""
    rows = []
    for i in range(P.shape[0]):
        p = P[i]
        tops = top_sets(p, 3)
        if method == "js_p75":
            segs = seg.seg_js(p, 75)
        else:
            raise ValueError(method)
        m = seg.eval_segments(segs, p, tops)
        rows.append(m)
    agg = {}
    for key in rows[0]:
        vals = [r[key] for r in rows if r.get(key) is not None]
        agg[key] = {"mean": float(np.mean(vals)) if vals else None,
                    "sd": float(np.std(vals)) if vals else None,
                    "n": len(vals)}
    return agg, rows


# --------------------------------------------------------------- P3: PELT/DP
def pelt_dp(X, beta=1.0):
    """Exact optimal partitioning with L2/SSE cost and BIC-like penalty.

    Returns segment start indices for one T x D trajectory.
    """
    X = np.asarray(X, float)
    T, D = X.shape
    # noise scale from first differences (robust)
    diffs = np.diff(X, axis=0) if T > 1 else np.zeros((1, D))
    sigma2 = float(np.median(np.abs(diffs - np.median(diffs, axis=0))) * 1.4826) ** 2
    sigma2 = max(sigma2, 1e-8)
    lam = beta * D * np.log(max(2, T)) * sigma2
    # prefix sums for O(T^2) SSE
    cs = np.cumsum(np.vstack([np.zeros((1, D)), X]), axis=0)
    css = np.cumsum(np.vstack([np.zeros((1, D)), X * X]), axis=0)

    def cost(a, b):  # SSE of X[a:b]
        n = b - a
        if n <= 0:
            return 0.0
        s = cs[b] - cs[a]
        ss = css[b] - css[a]
        return float(np.sum(ss - (s * s) / n))

    F = np.full(T + 1, np.inf)
    arg = np.zeros(T + 1, int)
    F[0] = 0.0
    for b in range(1, T + 1):
        for a in range(0, b):
            v = F[a] + cost(a, b) + lam
            if v < F[b]:
                F[b] = v
                arg[b] = a
    # backtrack
    cuts = []
    b = T
    while b > 0:
        a = arg[b]
        cuts.append((a, b))
        b = a
    cuts.reverse()
    return [list(range(a, b)) for a, b in cuts]


def eval_pelt(P, traj, use_ipr, beta=1.0):
    rows = []
    for i in range(P.shape[0]):
        p = ipr_floor(P[i:i + 1])[0] if use_ipr else P[i]
        tops = top_sets(p, 3)
        X = traj[i] / np.maximum(np.linalg.norm(traj[i], axis=1, keepdims=True), 1e-8)
        segs = pelt_dp(X, beta=beta)
        m = seg.eval_segments(segs, p, tops)
        rows.append(m)
    agg = {}
    for key in rows[0]:
        vals = [r[key] for r in rows if r.get(key) is not None]
        agg[key] = {"mean": float(np.mean(vals)) if vals else None,
                    "sd": float(np.std(vals)) if vals else None,
                    "n": len(vals)}
    counts = [r["segments"] for r in rows]
    agg["segment_counts"] = counts
    return agg, rows


def count_stats(rows):
    c = np.asarray([r["segments"] for r in rows], float)
    hist = {int(k): int(v) for k, v in zip(*np.unique(c.astype(int), return_counts=True))}
    return {"mean": float(c.mean()), "var": float(c.var()), "sd": float(c.std()),
            "hist": hist}


def main():
    z = np.load(CACHE, allow_pickle=True)
    traj = z["live128"].astype(np.float32)
    N, T, D = traj.shape
    P, _ = build_distributions(traj)
    print("[hub] traj=%s protos=%d tau=%.2f" % (traj.shape, K, TAU))

    base_dom_g, base_dom_c = dominance(P)
    base_agg, base_rows = eval_p(P, "js_p75")
    base_counts = count_stats(base_rows)
    print("[hub] baseline off/off: dominance_global=%.3f dominance_clip=%.3f "
          "segs=%.2f B/I=%.2f jac=%.3f G=%.4f" % (
              base_dom_g, base_dom_c, base_agg["segments"]["mean"],
              base_agg["boundary_inner_ratio"]["mean"] or 0,
              base_agg["within_top3_jaccard"]["mean"],
              base_agg["prediction_gain_G"]["mean"]))

    # ---------------- P1 grid ----------------
    p1 = {"baseline": {"dominance_global": base_dom_g, "dominance_clip": base_dom_c,
                       "aggregate": base_agg, "count_stats": base_counts},
          "configs": {}}
    for mode in ("off", "wsum/(1+deg)", "IDF"):
        for floor in (False, True):
            Pd = hub_damping(P, mode)
            if floor:
                Pd = ipr_floor(Pd)
            dom_g, dom_c = dominance(Pd)
            agg, _ = eval_p(Pd, "js_p75")
            key = "%s|ipr=%s" % (mode, "on" if floor else "off")
            p1["configs"][key] = {
                "dominance_global": dom_g, "dominance_clip": dom_c,
                "dominance_drop_rel": (base_dom_g - dom_g) / max(1e-9, base_dom_g),
                "segments": agg["segments"]["mean"],
                "boundary_inner_ratio": agg["boundary_inner_ratio"]["mean"],
                "within_top3_jaccard": agg["within_top3_jaccard"]["mean"],
                "prediction_gain_G": agg["prediction_gain_G"]["mean"],
                "cross_distinct_top1": agg["cross_distinct_top1"]["mean"],
            }

    # acceptance: dominance down >=20% AND B/I not down >10%
    base_bi = base_agg["boundary_inner_ratio"]["mean"] or 0.0
    p1["acceptance"] = {}
    for key, v in p1["configs"].items():
        d_ok = v["dominance_drop_rel"] >= 0.20
        bi = v["boundary_inner_ratio"] or 0.0
        bi_ok = bi >= 0.90 * base_bi
        p1["acceptance"][key] = {"pass": bool(d_ok and bi_ok),
                                 "dominance_ok": bool(d_ok),
                                 "bi_ok": bool(bi_ok),
                                 "bi_ratio_vs_base": (bi / base_bi) if base_bi else None}

    # ---------------- P3 grid ----------------
    p3 = {"baseline_js_p75": {
              "segments": base_agg["segments"]["mean"],
              "boundary_inner_ratio": base_bi,
              "within_top3_jaccard": base_agg["within_top3_jaccard"]["mean"],
              "prediction_gain_G": base_agg["prediction_gain_G"]["mean"],
              "count_stats": base_counts},
          "variants": {}}
    for beta in (0.25, 0.5, 1.0, 2.0, 4.0):
        for use_ipr in (False, True):
            agg, rows = eval_pelt(P, traj, use_ipr, beta=beta)
            cs = count_stats(rows)
            key = "pelt_beta=%.2f|ipr=%s" % (beta, "on" if use_ipr else "off")
            p3["variants"][key] = {
                "segments": agg["segments"]["mean"],
                "count_stats": cs,
                "boundary_inner_ratio": agg["boundary_inner_ratio"]["mean"],
                "within_top3_jaccard": agg["within_top3_jaccard"]["mean"],
                "prediction_gain_G": agg["prediction_gain_G"]["mean"],
            }
    # primary: beta=1.0, ipr on
    primary = p3["variants"]["pelt_beta=1.00|ipr=on"]
    base_var = base_counts["var"]
    p3["acceptance_primary"] = {
        "config": "pelt_beta=1.0|ipr=on",
        "bi_ok": bool((primary["boundary_inner_ratio"] or 0) >= base_bi),
        "variance_ok": bool(base_var > 0 and
                            primary["count_stats"]["var"] <= 0.75 * base_var),
        "bi_vs_base": primary["boundary_inner_ratio"],
        "variance_vs_base": primary["count_stats"]["var"] / base_var if base_var else None,
    }

    out = {"n_clips": N, "frames": T, "K": K, "tau": TAU,
           "P1": p1, "P3": p3}
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "hub_ipr_pelt_results.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    # ---------------- print tables ----------------
    print("\nP1 (js_p75 on each transformed distribution)")
    print("| config | dominance_global | drop% | segments | B/I | within_jac | G | pass |")
    print("|---|---|---|---|---|---|---|---|")
    print("| baseline off/off | %.3f | — | %.2f | %.1f | %.3f | %.4f | — |" % (
        base_dom_g, base_agg["segments"]["mean"], base_bi,
        base_agg["within_top3_jaccard"]["mean"],
        base_agg["prediction_gain_G"]["mean"]))
    for key, v in p1["configs"].items():
        if key == "off|ipr=off":
            continue
        acc = p1["acceptance"][key]
        print("| %s | %.3f | %+.1f%% | %.2f | %.1f | %.3f | %.4f | %s |" % (
            key, v["dominance_global"], -100 * v["dominance_drop_rel"],
            v["segments"], v["boundary_inner_ratio"] or 0,
            v["within_top3_jaccard"], v["prediction_gain_G"],
            "PASS" if acc["pass"] else "fail"))

    print("\nP3 (PELT/optimal partition, beta grid, T=%d)" % T)
    print("| variant | segments(mean) | var | B/I | within_jac | G |")
    print("|---|---|---|---|---|---|")
    print("| baseline js_p75 | %.2f | %.3f | %.1f | %.3f | %.4f |" % (
        base_agg["segments"]["mean"], base_var, base_bi,
        base_agg["within_top3_jaccard"]["mean"],
        base_agg["prediction_gain_G"]["mean"]))
    for key, v in p3["variants"].items():
        print("| %s | %.2f | %.3f | %.1f | %.3f | %.4f |" % (
            key, v["segments"], v["count_stats"]["var"],
            v["boundary_inner_ratio"] or 0, v["within_top3_jaccard"],
            v["prediction_gain_G"]))
    print("\nP3 primary acceptance:", json.dumps(p3["acceptance_primary"], ensure_ascii=False))
    print("P3 segment-count histograms (primary vs baseline):")
    print("  baseline:", base_counts["hist"])
    print("  primary :", primary["count_stats"]["hist"])
    print("\nwrote", os.path.join(OUT, "hub_ipr_pelt_results.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
