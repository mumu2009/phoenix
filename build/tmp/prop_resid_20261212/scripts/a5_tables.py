"""a5_tables.py -- render the audit tables the document quotes, from the JSON/CSV results.

Writes results/tables.md (markdown fragments) and results/numbers.json (headline numbers
used in the prose).  Rendering from the result files rather than hand-typing keeps the
document tied to the artefacts.
"""
import os, json
import numpy as np
import pandas as pd

ROOT = r"E:\079\v6.0Alixander\phoenix\build\tmp\prop_resid_20261212"
RES = os.path.join(ROOT, "results")

CANDS = ["length_chars", "length_tokens", "digit_density", "punct_density", "cjk_ratio",
         "entity_count", "emoji", "hashtag", "mention", "weekend", "rank_decile",
         "prior_runs"]
PLAT = ["category", "label", "hour_harm", "dow_harm", "run_age"]


def fmt(dp, lo, hi, clears):
    s = f"{dp:+.4f}"
    if clears:
        s = f"**{s}**†"
    return s


def tbl1(rows, board, split, target):
    d = rows[(rows.board == board) & (rows.split == split) & (rows.target == target)
             & rows.group.isin(CANDS)]
    if not len(d):
        return None
    out = ["| covariate (added to F+P) | h1 | h3 | h6 | h12 |",
           "|---|---:|---:|---:|---:|"]
    for c in CANDS:
        dd = d[d.group == c]
        cells = []
        for h in (1, 3, 6, 12):
            q = dd[dd.horizon == h]
            cells.append(fmt(float(q.dp.iloc[0]), float(q.lo.iloc[0]),
                             float(q.hi.iloc[0]), bool(q.clears.iloc[0]))
                         if len(q) else "—")
        out.append("| `" + c + "` | " + " | ".join(cells) + " |")
    return "\n".join(out)


def main():
    rows = pd.read_csv(os.path.join(RES, "audit_rows.csv"))
    cells = pd.DataFrame(json.load(open(os.path.join(RES, "audit_cells.json"),
                                       encoding="utf-8")))
    cells = cells[cells.identified.astype(bool)] if "identified" in cells else cells
    md = []
    num = {}

    # ---------------- task 2: stability table -------------------------------
    st = cells[["board", "split", "horizon", "target", "n_test", "r2_F", "r2_FP",
                "r2_FP_spline", "r2_FP_isotonic", "iso_gain"]].copy()
    st["spline_gain"] = st.r2_FP_spline - st.r2_FP
    num["r2_FP_cells"] = len(st)
    md.append("### S. F+P R\u00b2 by board / split / horizon / target\n")
    md.append("| board | split | h | target | n test | R\u00b2 F | R\u00b2 F+P | "
              "spline \u0394 | isotonic \u0394 |")
    md.append("|---|---|---:|---|---:|---:|---:|---:|---:|")
    for _, r in st.iterrows():
        md.append(f"| {r.board} | {r.split} | {int(r.horizon)} | {r.target} | "
                  f"{int(r.n_test):,} | {r.r2_F:.3f} | {r.r2_FP:.3f} | "
                  f"{r.spline_gain:+.4f} | {r.iso_gain:+.4f} |")

    # ---------------- task 1: matrices --------------------------------------
    md.append("\n### A. Residual covariates after F+P (split B)\n")
    for board in ("weibo", "bili", "lzy"):
        for target in ("raw", "idio"):
            t = tbl1(rows, board, "B", target)
            if t:
                md.append(f"\n**{board}, {'raw rate' if target == 'raw' else 'board-demeaned rate'}**\n")
                md.append(t)
    md.append("\n### B. Residual covariates after F+P (split W)\n")
    for board in ("weibo", "bili", "lzy"):
        for target in ("raw", "idio"):
            t = tbl1(rows, board, "W", target)
            if t:
                md.append(f"\n**{board}, {'raw rate' if target == 'raw' else 'board-demeaned rate'}**\n")
                md.append(t)

    # ---------------- task 1: every clearing row ----------------------------
    cl = rows[(rows.clears.astype(bool))].sort_values(["target", "board", "group", "dp"],
                                                     ascending=[True, True, True, False])
    md.append("\n### C. Every cell where a covariate clears +0.005 with CI excluding 0\n")
    md.append("| target | board | split | h | covariate | \u0394R\u00b2 | 95 % CI | k |")
    md.append("|---|---|---|---:|---|---:|---|---:|")
    for _, r in cl.iterrows():
        md.append(f"| {r.target} | {r.board} | {r.split} | {int(r.horizon)} | "
                  f"`{r.group}` | {r.dp:+.4f} | [{r.lo:+.4f}, {r.hi:+.4f}] | "
                  f"{int(r.k) if np.isfinite(r.k) else ''} |")
    num["n_clearing"] = int(len(cl))
    num["n_clearing_raw"] = int((cl.target == "raw").sum())
    num["n_clearing_idio"] = int((cl.target == "idio").sum())
    num["clearing_features"] = sorted(cl.group.unique().tolist())
    num["clearing_cells"] = sorted(set(zip(cl.board, cl.split, cl.horizon)))

    # platform block versus F (already inside the base)
    md.append("\n### D. Blocks already inside the base: their partial R\u00b2 (drop from the base)\n")
    md.append("| board | split | h | target | block | \u0394R\u00b2 | 95 % CI |")
    md.append("|---|---|---|---:|---|---:|---|")
    pf = rows[(rows.kind == "dropBase") | (rows.kind == "dropF")]
    for _, r in pf.iterrows():
        if r.target != "raw":
            continue
        md.append(f"| {r.board} | {r.split} | {int(r.horizon)} | {r.target} | "
                  f"`{r.group}` | {r.dp:+.4f} | [{r.lo:+.4f}, {r.hi:+.4f}] |")

    # ---------------- task 3: decomposition ---------------------------------
    dec = rows[rows.kind.isin(["decomp", "content"])]
    md.append("\n### E. Content decomposition after F+P\n")
    md.append("| board | split | h | target | block | \u0394R\u00b2 | 95 % CI | k |")
    md.append("|---|---|---|---:|---|---:|---|---:|")
    for _, r in dec[dec.horizon.isin([1, 6])].iterrows():
        md.append(f"| {r.board} | {r.split} | {int(r.horizon)} | {r.target} | "
                  f"`{r.group}` | {r.dp:+.4f} | [{r.lo:+.4f}, {r.hi:+.4f}] | "
                  f"{int(r.k) if np.isfinite(r.k) else ''} |")

    # ---------------- GBM ----------------------------------------------------
    p = os.path.join(RES, "gbm_cells.json")
    if os.path.exists(p):
        g = pd.DataFrame(json.load(open(p, encoding="utf-8")))
        md.append("\n### F. GBM on the same cells (200 trees)\n")
        md.append("| board | split | h | n test | GBM F+P | GBM all covariates | \u0394 |")
        md.append("|---|---|---:|---:|---:|---:|---:|")
        for _, r in g.iterrows():
            md.append(f"| {r.board} | {r.split} | {int(r.horizon)} | {int(r.n_test):,} | "
                      f"{r.gbm_r2_base:.4f} | {r.gbm_r2_full:.4f} | "
                      f"{r.gbm_extra_covariates:+.4f} |")
        # aggregate importance shares
        agg = {}
        for _, r in g.iterrows():
            for k, v in r.importance.items():
                agg.setdefault(k, []).append(v["share"])
        md.append("\n| feature group | mean importance share | max |")
        md.append("|---|---:|---:|")
        for k, v in sorted(agg.items(), key=lambda x: -np.mean(x[1])):
            md.append(f"| `{k}` | {np.mean(v):.3f} | {np.max(v):.3f} |")
        num["gbm_delta_max"] = float(g.gbm_extra_covariates.max())
        num["gbm_imp"] = {k: float(np.mean(v)) for k, v in agg.items()}

    # ---------------- formula ------------------------------------------------
    p = os.path.join(RES, "formula_fits.json")
    if os.path.exists(p):
        f = json.load(open(p, encoding="utf-8"))
        md.append("\n### G. Decay-law refits (right-censored log-normal MLE on log H)\n")
        md.append("| model | k | nll | AIC | \u03c3(log H) | Hinf | H0 | k_T | b_size |")
        md.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
        for nm, v in f["fits"].items():
            th = v["theta"]
            md.append(f"| `{nm}` | {v['k']} | {v['nll']:.2f} | {v['aic']:.2f} | "
                      f"{v['sigma']:.3f} | {th['Hinf']:.2f} | {th['H0']:.1f} | "
                      f"{th['k']:.2f} | {th.get('b_size', float('nan')):.2f} |")
        md.append("\n| parameter | A2 point | A2 95 % CI | A2+kind+run point | "
                  "A2+kind+run 95 % CI | \u0394 (median) | \u0394 95 % CI |")
        md.append("|---|---:|---|---:|---|---:|---|")
        ciA = f["boot_ci"].get("A2_family_size", {})
        ciK = f["boot_ci"].get("A2K_run", {})
        thA = f["fits"]["A2_family_size"]["theta"]
        thK = f["fits"]["A2K_run"]["theta"]
        for c in ("Hinf", "H0", "k", "b_size"):
            a0, a1 = ciA.get(c, [float("nan")] * 2)
            b0, b1 = ciK.get(c, [float("nan")] * 2)
            d = f.get("delta_A2_to_A2Krun", {}).get(c, {"median": float("nan"),
                                                        "ci": [float("nan")] * 2})
            md.append(f"| `{c}` | {thA[c]:.3f} | [{a0:.3f}, {a1:.3f}] | {thK[c]:.3f} | "
                      f"[{b0:.3f}, {b1:.3f}] | {d['median']:+.3f} | "
                      f"[{d['ci'][0]:+.3f}, {d['ci'][1]:+.3f}] |")
        km = pd.read_csv(os.path.join(RES, "formula_kind_multipliers.csv"))
        md.append("\n| carrier kind | level multiplier | 95 % CI |")
        md.append("|---|---:|---|")
        for _, r in km.sort_values("mult").iterrows():
            md.append(f"| `{r.kind}` | {r.mult:.3f} | [{r.lo:.3f}, {r.hi:.3f}] |")
        num["formula"] = {"replication": f["replication"], "fits": {
            nm: {k: v[k] for k in ("k", "aic", "sigma", "theta")}
            for nm, v in f["fits"].items()},
            "delta": f.get("delta_A2_to_A2Krun"), "ci": f["boot_ci"]}
        num["kind_mult"] = {r.kind: [float(r.mult), float(r.lo), float(r.hi)]
                            for _, r in km.iterrows()}

    open(os.path.join(RES, "tables.md"), "w", encoding="utf-8").write("\n".join(md))
    json.dump(num, open(os.path.join(RES, "numbers.json"), "w", encoding="utf-8"),
              indent=1, ensure_ascii=False)
    print(f"wrote tables.md ({len(md)} lines) and numbers.json")


if __name__ == "__main__":
    main()
