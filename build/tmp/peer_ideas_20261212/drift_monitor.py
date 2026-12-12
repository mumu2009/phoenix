"""Drift-monitor measurement on cached Phoenix memetics lifecycle features (CPU only, no model calls).

Data: doc/v10.1/memetic_data/lifecycle/features.npz  (n=108,809 dated hot-search events,
2022-07 .. 2025-07; y_peak = log peak attention).

Series.  w(t) = mean(y_peak) over events in ISO week t (weeks with n>=50). 159 weeks.
Monitor. Anchored CUSUM on the residual r(t) = w(t) - MA25(w), standardised by sd(r):
         S+ = max(0, S+ + z - k), S- = max(0, S- - z - k), two-sided, k = 0.5.
Three nulls (the point of the experiment):
  (a) POINT permutation: 20,000 random sign flips of z. This is what an "anchored null
      permutation distribution" gives if autocorrelation is ignored.
  (b) BLOCK permutation: 20,000 stationary circular block permutations of z (L=8 weeks),
      preserving the measured short-range autocorrelation.
  (c) BLOCK bootstrap: 4,000 independent in-control paths used only to score FAR of (a),(b).
FAR.     fraction of independent 104-week in-control block-bootstrap paths that alarm.
Delay.   step of delta*sd injected at week 26 of a 104-week in-control path, 1,000 reps:
         median / p90 weeks to alarm, at the block-permutation threshold.
Naive.   per-week two-sample z-test (trailing 4 weeks vs the 52-week baseline), with alpha
         tuned so its measured 104-week FAR matches the CUSUM's, plus its delay (matched-FAR
         comparison, so the CUSUM is not flattered).

Run:  runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\peer_ideas_20261212\drift_monitor.py
Writes results_drift.json next to this file. Deterministic (seed 20261212).
"""
import json
import numpy as np
import datetime as dt

SEED = 20261212
NPZ = "doc/v10.1/memetic_data/lifecycle/features.npz"
OUT = "build/tmp/peer_ideas_20261212/results_drift.json"


def weekly_series():
    z = np.load(NPZ, allow_pickle=True)
    dates = z["date"]
    y = z["y_peak"].astype(float)
    ok = np.isfinite(y) & (y > 0)
    dates, y = dates[ok], y[ok]
    d = [dt.date.fromisoformat(str(s)[:10]) for s in dates]
    keys = np.array([(di.isocalendar()[0], di.isocalendar()[1]) for di in d])
    uniq, inv, cnt = np.unique(keys, axis=0, return_inverse=True, return_counts=True)
    sums = np.bincount(inv, weights=y)
    idx = uniq[:, 0] * 100 + uniq[:, 1]
    keep = cnt >= 50
    order = np.argsort(idx[keep])
    return idx[keep][order], (sums / cnt)[keep][order], cnt[keep][order]


def ma(x, win):
    k = np.ones(win) / win
    xp = np.pad(x, win // 2, mode="reflect")
    return np.convolve(xp, k, mode="valid")


def cusum(x, k=0.5):
    sp = sn = 0.0
    spath = np.empty(len(x))
    for i, v in enumerate(x):
        sp = max(0.0, sp + v - k)
        sn = max(0.0, sn - v - k)
        spath[i] = max(sp, sn)
    return spath


def block_boot(x, n, rng, L=8):
    nb = int(np.ceil(n / L))
    starts = rng.integers(0, len(x), size=nb)
    return np.concatenate([np.take(x, np.arange(s, s + L), mode="wrap") for s in starts])[:n]


def naive_stats(path, alpha, start=26):
    ref = path[:start]
    hits = []
    for t in range(start, len(path)):
        win = path[max(0, t - 3):t + 1]
        zz = (win.mean() - ref.mean()) / np.sqrt(1.0 / len(win) + 1.0 / len(ref))
        hits.append(abs(zz) > abs(alpha))
    return hits


def main():
    rng = np.random.default_rng(SEED)
    weeks, w, ns = weekly_series()
    r = w - ma(w, 25)
    sigma = float(np.std(r, ddof=1))
    z = r / sigma
    T, WEEKS, PERM = len(z), 104, 20000

    # (a) point sign-flip permutation null
    pt = np.empty(PERM)
    for i in range(PERM):
        pt[i] = cusum(rng.choice([-1.0, 1.0], size=WEEKS) * z[:WEEKS]).max()
    h_pt = float(np.quantile(pt, 0.95))

    # (b) block permutation null
    blk = np.empty(PERM)
    for i in range(PERM):
        blk[i] = cusum(block_boot(z, WEEKS, rng)).max()
    h_blk05 = float(np.quantile(blk, 0.95))
    h_blk01 = float(np.quantile(blk, 0.99))

    # (c) independent in-control paths
    NB = 4000
    nullp = [block_boot(z, WEEKS, rng) for _ in range(NB)]
    nullmax = np.array([cusum(p).max() for p in nullp])
    far = {
        "cusum_point_perm_h05": float((nullmax > h_pt).mean()),
        "cusum_block_perm_h05": float((nullmax > h_blk05).mean()),
        "cusum_block_perm_h01": float((nullmax > h_blk01).mean()),
    }

    # naive: find per-week z cut giving the same 5% FAR, then measure delay
    zgrid = np.linspace(2.0, 4.5, 26)
    nfar = {}
    for c in zgrid:
        nfar[round(float(c), 2)] = float(np.mean([any(naive_stats(p, c)) for p in nullp[:1500]]))
    cut = min(nfar, key=lambda c: abs(nfar[c] - far["cusum_block_perm_h05"]))
    far["naive_weekly_ztest_at_matched_cut"] = nfar[cut]
    far["naive_cut"] = float(cut)

    # delay at block threshold h_blk05
    deltas = [0.25, 0.5, 1.0, 2.0]
    delay = {}
    for d in deltas:
        det, ndet = [], []
        for _ in range(1000):
            base = block_boot(z, WEEKS, rng).copy()
            base[26:] += d
            hit = np.where(cusum(base) > h_blk05)[0]
            det.append(int(hit[0] - 25) if len(hit) else WEEKS - 26)
            nh = naive_stats(base, cut)
            ndet.append(next((i for i, v in enumerate(nh) if v), WEEKS - 26))
        delay[str(d)] = {
            "median_weeks": float(np.median(det)),
            "p90_weeks": float(np.percentile(det, 90)),
            "naive_median_weeks": float(np.median(ndet)),
            "naive_p90_weeks": float(np.percentile(ndet, 90)),
        }

    # real series
    sr = cusum(z)
    hit = np.where(sr > h_blk05)[0]
    by_year = {}
    yy = weeks // 100
    for yr in np.unique(yy):
        m = yy == yr
        by_year[int(yr)] = {"n_weeks": int(m.sum()), "mean_y_peak": float(np.mean(w[m]))}
    shift = by_year[max(by_year)]["mean_y_peak"] - by_year[min(by_year)]["mean_y_peak"]

    out = {
        "data": NPZ,
        "n_events": int(ns.sum()),
        "n_weeks": T,
        "week_index_range": [int(weeks[0]), int(weeks[-1])],
        "sigma_week_residual_log_peak": sigma,
        "cusum_k": 0.5,
        "thresholds": {"point_perm_5pct": h_pt, "block_perm_5pct": h_blk05, "block_perm_1pct": h_blk01},
        "far_104w": far,
        "detection_delay_weeks_at_block_5pct": delay,
        "real_series": {
            "first_alarm_week": int(weeks[hit[0]]) if len(hit) else None,
            "max_cusum": float(sr.max()),
            "by_year": by_year,
            "level_shift_2022_2025_log_peak": shift,
            "level_shift_in_residual_sigma": shift / sigma,
        },
        "seed": SEED,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
