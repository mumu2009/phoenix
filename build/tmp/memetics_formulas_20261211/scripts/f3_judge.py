"""f3_judge.py -- closed-form judge bias: position-bias magnitude and accuracy as
functions of model size (log10 params), temperature, prompt and answer format.

Source: build/tmp/judge_fact_20261209/raw/ledger_*.jsonl (per-call factorial, 3 CPU models,
23,996 panel calls / 713 pairs).  Nothing is re-run.

Outcomes per valid call:
  first_slot = 1 if the judge answered the slot printed first (A)      -> position bias
  correct    = 1 if the chosen slot is the truly-more-propagated title  -> accuracy

Both are Bernoulli, so the models are binomial GLMs with a logit link, compared by deviance
and AIC over the SAME calls.  Intervals: pair-clustered bootstrap (a pair_id is reused
across cells, so calls are not independent), 1,000 replicates, 95 % percentile.

Output: results/judge_forms.json
"""
import os, sys, json, glob, time
import numpy as np

ROOT = r"E:\079\v6.0Alixander\phoenix\build\tmp\judge_fact_20261209"
OUT = r"E:\079\v6.0Alixander\phoenix\build\tmp\memetics_formulas_20261211"
NBOOT = 1000
SEED = 20261211
PARAMS = {"qwen25-0.5b": 0.494, "qwen25-1.5b": 1.543, "smollm2-360m": 0.362}
MODELS = ["smollm2-360m", "qwen25-0.5b", "qwen25-1.5b"]     # ref first
PROMPTS = ["strict", "rationale", "short", "fewshot4"]       # ref first
FMT_NUM = {"numeric", "num"}


def load_calls():
    recs = []
    for p in sorted(glob.glob(os.path.join(ROOT, "raw", "ledger_*.jsonl"))):
        with open(p, encoding="utf-8") as f:
            for line in f:
                d = json.loads(line)
                if d.get("phase") == "panel":
                    recs.append(d)
    return recs


def columns(recs):
    n = len(recs)
    base = {
        "const": np.ones(n),
        "logN": np.array([np.log10(PARAMS[d["model"]]) for d in recs]),
        "T": np.array([float(d["temperature"]) for d in recs]),
        "fmt": np.array([1.0 if str(d["format"]) in FMT_NUM else 0.0 for d in recs]),
    }
    for m in MODELS[1:]:
        base[f"model_{m}"] = np.array([1.0 if d["model"] == m else 0.0 for d in recs])
    for p in PROMPTS[1:]:
        base[f"prompt_{p}"] = np.array([1.0 if d["prompt"] == p else 0.0 for d in recs])
    fs = np.zeros(n)
    cor = np.zeros(n)
    valid = np.zeros(n, bool)
    pids = np.empty(n, dtype=object)
    for i, d in enumerate(recs):
        pids[i] = d["pair_id"]
        par = d.get("parsed")
        ok = (par in ("A", "B")) and not d.get("error")
        valid[i] = ok
        if ok:
            is_a = 1.0 if par == "A" else 0.0
            fs[i] = is_a
            cor[i] = 1.0 if (is_a == bool(d.get("slot_a_is_survivor"))) else 0.0
    return base, fs, cor, pids, valid


def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30, 30)))


def glm_logit(X, y, maxit=80, tol=1e-11):
    n, k = X.shape
    beta = np.zeros(k)
    for _ in range(maxit):
        p = sigmoid(X @ beta)
        W = np.clip(p * (1 - p), 1e-10, None)
        z = X @ beta + (y - p) / W
        A = X.T @ (W[:, None] * X) + 1e-9 * np.eye(k)
        new = np.linalg.solve(A, X.T @ (W * z))
        if np.max(np.abs(new - beta)) < tol:
            return new
        beta = new
    return beta


def deviance(y, p):
    p = np.clip(p, 1e-9, 1 - 1e-9)
    return float(-2 * np.sum(y * np.log(p) + (1 - y) * np.log(1 - p)))


def build(base, names, idx=None):
    return np.column_stack([base[k] for k in names])


CAND_POS = {
    "M0_const": ["const"],
    "M1_prompt_format": ["const", "fmt"] + [f"prompt_{p}" for p in PROMPTS[1:]],
    "M2_plus_logN": ["const", "fmt", "logN"] + [f"prompt_{p}" for p in PROMPTS[1:]],
    "M3_plus_modelFE": (["const", "fmt"] + [f"model_{m}" for m in MODELS[1:]]
                        + [f"prompt_{p}" for p in PROMPTS[1:]]),
    "M4_plus_T": (["const", "fmt", "T"] + [f"prompt_{p}" for p in PROMPTS[1:]]),
    "M5_full": (["const", "fmt", "logN", "T"] + [f"prompt_{p}" for p in PROMPTS[1:]]),
    "M6_modelFE_T": (["const", "fmt", "T"] + [f"model_{m}" for m in MODELS[1:]]
                     + [f"prompt_{p}" for p in PROMPTS[1:]]),
}


def main():
    t0 = time.time()
    recs = load_calls()
    base, fs, cor, pids, valid = columns(recs)
    n = len(recs)
    for k in base:
        base[k] = base[k][valid]
    fs, cor, pids = fs[valid], cor[valid], pids[valid]
    nv = int(valid.sum())
    upairs, pinv = np.unique(pids, return_inverse=True)
    order = np.argsort(pinv, kind="stable")
    bounds = np.searchsorted(pinv[order], np.arange(len(upairs) + 1))
    members = [order[bounds[i]:bounds[i + 1]] for i in range(len(upairs))]
    print(f"calls={n} valid={nv} ({valid.mean():.3f}) pairs={len(upairs)}", flush=True)

    out = {"n_calls": n, "n_valid": nv, "n_pairs": int(len(upairs)),
           "parse_rate": float(valid.mean()), "params_billions": PARAMS,
           "format_counts": {k: int(v) for k, v in
                             zip(*np.unique([str(d["format"]) for d in recs],
                                            return_counts=True))},
           "comparison": {}, "coef": {}, "linear_size_slope": {}}

    fits = {}
    for target_name, y in (("position", fs), ("accuracy", cor)):
        out["comparison"][target_name] = {}
        for mname, cols in CAND_POS.items():
            X = build(base, cols)
            beta = glm_logit(X, y)
            p = sigmoid(X @ beta)
            dev = deviance(y, p)
            k = len(cols)
            aic = dev + 2 * k
            out["comparison"][target_name][mname] = {
                "k": k, "deviance": dev, "aic": aic,
                "mean_pred": float(p.mean()),
                "coef": dict(zip(cols, [float(x) for x in beta]))}
            fits[(target_name, mname)] = (cols, beta)
            print(f"  {target_name:9s} {mname:18s} k={k} dev={dev:9.2f} "
                  f"aic={aic:9.2f} mean_p={p.mean():.4f}", flush=True)

    # best model per target = lowest AIC
    best = {t: min(out["comparison"][t], key=lambda k: out["comparison"][t][k]["aic"])
            for t in ("position", "accuracy")}
    out["best_model"] = best
    print(f"\nbest: {best}", flush=True)

    # ---- pair-clustered bootstrap on the best models + on the size slope ----
    rng = np.random.default_rng(SEED)
    boot = {("position", "best"): [], ("accuracy", "best"): [],
            ("position", "M2_plus_logN"): [], ("accuracy", "M2_plus_logN"): []}
    boot_lin = []
    Xpos = build(base, CAND_POS[best["position"]])
    Xacc = build(base, CAND_POS[best["accuracy"]])
    Xp2 = build(base, CAND_POS["M2_plus_logN"])
    Xa2 = build(base, CAND_POS["M2_plus_logN"])
    Xlin = np.column_stack([np.ones(nv), base["logN"]])
    for b in range(NBOOT):
        idx = np.concatenate([members[j] for j in
                              rng.integers(0, len(upairs), len(upairs))])
        try:
            boot[("position", "best")].append(glm_logit(Xpos[idx], fs[idx]))
            boot[("accuracy", "best")].append(glm_logit(Xacc[idx], cor[idx]))
            boot[("position", "M2_plus_logN")].append(glm_logit(Xp2[idx], fs[idx]))
            boot[("accuracy", "M2_plus_logN")].append(glm_logit(Xa2[idx], cor[idx]))
            A = Xlin[idx]
            boot_lin.append(np.linalg.solve(A.T @ A + 1e-9 * np.eye(2), A.T @ cor[idx]))
        except Exception:  # noqa: BLE001
            continue
        if (b + 1) % 200 == 0:
            print(f"  boot {b+1}/{NBOOT} ({time.time()-t0:.0f}s)", flush=True)
    BL = np.array(boot_lin, float)

    for t in ("position", "accuracy"):
        cols = CAND_POS[best[t]]
        B = np.array(boot[(t, "best")], float)
        out["coef"][t] = {"model": best[t], "names": cols,
                          "coef": [float(x) for x in fits[(t, best[t])][1]],
                          "ci": [[float(np.percentile(B[:, j], 2.5)),
                                  float(np.percentile(B[:, j], 97.5))]
                                 for j in range(B.shape[1])]}
        # log-parameter slope in the M2 specification and its marginal effect
        cols2 = CAND_POS["M2_plus_logN"]
        B2 = np.array(boot[(t, "M2_plus_logN")], float)
        jl = cols2.index("logN")
        X2 = build(base, cols2)
        p2 = sigmoid(X2 @ np.array(fits[(t, "M2_plus_logN")][1]))
        marg = float(np.mean(p2 * (1 - p2)) * fits[(t, "M2_plus_logN")][1][jl])
        mdraw = [float(np.mean(sigmoid(X2 @ bb) * (1 - sigmoid(X2 @ bb))) * bb[jl])
                 for bb in B2]
        out["coef"][t]["logN_slope_M2"] = {
            "coef": float(fits[(t, "M2_plus_logN")][1][jl]),
            "ci": [float(np.percentile(B2[:, jl], 2.5)),
                   float(np.percentile(B2[:, jl], 97.5))],
            "marginal_per_decade": marg,
            "marginal_ci": [float(np.percentile(mdraw, 2.5)),
                            float(np.percentile(mdraw, 97.5))]}

    # ---- the literal linear form the task asks about -----------------------
    A = np.column_stack([np.ones(nv), base["logN"]])
    b_lin = np.linalg.solve(A.T @ A + 1e-9 * np.eye(2), A.T @ cor)
    out["linear_size_slope"] = {
        "form": "accuracy = 0.5 + a*log10(params)   (WLS on the call indicator, so the "
                "implied intercept is absorbed; intercept reported as-is)",
        "intercept": float(b_lin[0]), "a": float(b_lin[1]),
        "a_ci": [float(np.percentile(BL[:, 1], 2.5)),
                 float(np.percentile(BL[:, 1], 97.5))],
        "mean_accuracy": float(cor.mean())}

    # ---- per-model and per prompt x format descriptives --------------------
    pm = {}
    for m in MODELS:
        sel = np.array([d["model"] == m for d in recs])[valid]
        pm[m] = {"log10_params": float(np.log10(PARAMS[m])), "n": int(sel.sum()),
                 "first_slot_rate": float(fs[sel].mean()),
                 "pos_bias": float(2 * fs[sel].mean() - 1),
                 "abs_pos_bias": float(abs(2 * fs[sel].mean() - 1)),
                 "accuracy": float(cor[sel].mean())}
    out["per_model"] = pm
    pf = {}
    for pr in PROMPTS:
        for fm in ("letter", "num", "numeric"):
            sel = np.array([(d["prompt"] == pr and str(d["format"]) == fm)
                            for d in recs])[valid]
            if sel.sum() < 50:
                continue
            pf[f"{pr}_{fm}"] = {"n": int(sel.sum()),
                                "first_slot_rate": float(fs[sel].mean()),
                                "pos_bias": float(2 * fs[sel].mean() - 1),
                                "accuracy": float(cor[sel].mean())}
    out["per_prompt_format"] = pf

    # ---- the numeric (probability) instrument ------------------------------
    # The runner stores the numeric arm as "num": the model emits ONE survival score in
    # [0,100] and no slot, so a pairwise position bias is NOT measurable there.  Accuracy
    # is recoverable only by thresholding score_surv at 50, which is a different
    # instrument from the letter arm's A/B choice.  Reported separately and labelled.
    num = [d for d in recs if str(d["format"]) in FMT_NUM]
    num_ok = [d for d in num if d.get("error") in (None, "")
              and d.get("score_surv") is not None
              and np.isfinite(float(d["score_surv"]))]
    let_ok = [d for d in recs if str(d["format"]) not in FMT_NUM and
              d.get("parsed") in ("A", "B") and not d.get("error")]
    s = np.array([float(d["score_surv"]) for d in num_ok], float)
    y_num = (s > 50).astype(float)
    out["format_arm"] = {
        "numbers": {
            "n_calls_num": len(num),
            "n_usable_num_scores": len(num_ok),
            "n_usable_letter_choices": len(let_ok),
            "note": "the numeric arm never returns a slot: `parsed` is a float score in "
                    "[0,100], so pos_bias is not identifiable for format=numeric",
            "mean_score": float(np.mean(s)) if len(s) else None,
            "frac_above_50": float(y_num.mean()) if len(y_num) else None,
            "frac_exactly_50": float(np.mean(s == 50)) if len(s) else None,
        },
        "accuracy_letter": float(np.mean([1.0 if (d["parsed"] == "A") ==
                                         bool(d["slot_a_is_survivor"]) else 0.0
                                         for d in let_ok])),
        "accuracy_num_thresholded": float(y_num.mean()) if len(y_num) else None,
        "model": ("logit P(correct) = a + b*log10(params) + c*T + prompt + format, "
                  "format coded 1 = numeric/thresholded instrument.  b is a joint fit "
                  "across two different instruments, so it is DESCRIPTIVE only."),
    }
    # joint two-instrument accuracy fit (descriptive)
    jl, jy = [], []
    for d in let_ok:
        jl.append([1.0, np.log10(PARAMS[d["model"]]), float(d["temperature"]), 0.0]
                  + [1.0 if d["prompt"] == p else 0.0 for p in PROMPTS[1:]])
        jy.append(1.0 if (d["parsed"] == "A") == bool(d["slot_a_is_survivor"]) else 0.0)
    for d in num_ok:
        jl.append([1.0, np.log10(PARAMS[d["model"]]), float(d["temperature"]), 1.0]
                  + [1.0 if d["prompt"] == p else 0.0 for p in PROMPTS[1:]])
        jy.append(1.0 if float(d["score_surv"]) > 50 else 0.0)
    Xj, yj = np.array(jl, float), np.array(jy, float)
    bj = glm_logit(Xj, yj)
    out["format_arm"]["joint_fit"] = {
        "names": ["intercept", "log10_params", "temperature", "format_numeric"]
                 + [f"prompt_{p}" for p in PROMPTS[1:]],
        "coef": [float(x) for x in bj], "n": int(len(yj))}

    out["secs"] = round(time.time() - t0, 1)
    json.dump(out, open(os.path.join(OUT, "results", "judge_forms.json"), "w",
                        encoding="utf-8"), indent=1, ensure_ascii=False,
              default=float)

    print("\n== per model ==")
    for m, v in pm.items():
        print(f"  {m:14s} log10N={v['log10_params']:+.3f} n={v['n']:5d} "
              f"first_slot={v['first_slot_rate']:.3f} pos_bias={v['pos_bias']:+.3f} "
              f"acc={v['accuracy']:.4f}")
    print("\n== best position model ==")
    c = out["coef"]["position"]
    for nm_, b_, ci_ in zip(c["names"], c["coef"], c["ci"]):
        print(f"  {nm_:22s} {b_:+.4f} ci={ci_}")
    print(f"  logN slope (M2): {c['logN_slope_M2']['coef']:+.4f} "
          f"ci={c['logN_slope_M2']['ci']} marginal="
          f"{c['logN_slope_M2']['marginal_per_decade']:+.4f}")
    print("\n== best accuracy model ==")
    c = out["coef"]["accuracy"]
    for nm_, b_, ci_ in zip(c["names"], c["coef"], c["ci"]):
        print(f"  {nm_:22s} {b_:+.4f} ci={ci_}")
    print(f"  logN slope (M2): {c['logN_slope_M2']['coef']:+.4f} "
          f"ci={c['logN_slope_M2']['ci']} marginal="
          f"{c['logN_slope_M2']['marginal_per_decade']:+.4f}")
    ls = out["linear_size_slope"]
    print(f"  acc = {ls['intercept']:+.4f} + {ls['a']:+.4f}*log10(params)  "
          f"a_ci={ls['a_ci']}")
    print(f"saved ({time.time()-t0:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
