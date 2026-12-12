"""Safe-evolution benefit simulation (CPU, cached protocol constants only).

Ground truth: doc/v7.0/archive/uncontrolled_evolution.md records the two pre-registered
tests (2026-10-25):
  * es-plan  (FAIL, p=0.0889): completion time = 1000 + N(0,80) independent of the genome.
  * heritable-es (PASS, p=0.0038): time = episodesToCriterion(learningRate) + N(0,2),
    chain length 8, mutation rate 0.05, 10 generations, lambda=8.

Arms:
  * no_elite  = the original SEALED behaviour: mutation only, parent genome never replaced.
  * current   = in-sample elite retention (what mission_lifecycle.cpp:503 does).
  * safe      = same-scope + ABSOLUTE coverage floor + fresh re-evaluation + budget cap.
  * gaming    = helper boxes may early-stop at 200/1200 chars (config thresholds).
"""
import json
import os

import numpy as np

OUT = r"E:\079\v6.0Alixander\tmp\unseal_benefit\evolution_results.json"
REPS = 2000
LAMBDA = 8
GENS = 10
MUT_RATE = 0.05


def episodes_to_criterion(lr, length=8):
    if length < 2:
        return 0
    if not (lr > 0):
        return 100000
    val = np.zeros(length - 1, dtype=np.float64)
    for ep in range(1, 100001):
        for i in range(length - 2, -1, -1):
            target = 1.0 if i + 1 == length - 1 else val[i + 1]
            val[i] += lr * (target - val[i])
        if val[0] >= 0.5:
            return ep
    return 100000


def mutate_alpha(alpha, rate, rng):
    return float(np.clip(alpha + rng.normal(0.0, rate * 0.05), 0.001, 0.5))


def run_no_elite(phenotype, reps, seed, parent_pheno=None):
    """Sealed baseline: parent genome fixed, mutants are just diversity.

    The parent always completes the full task (coverage 1.0); only mutants may
    early-stop in the gaming phenotype.  No selection, no adoption.
    """
    rng = np.random.default_rng(seed)
    parent = parent_pheno or phenotype
    out = []
    for _ in range(reps):
        obs, cov, true = parent(0.05, rng)
        fresh = [phenotype(0.05, rng)[0] for _ in range(25)]
        out.append({"g0_true": true, "final_true": true, "recorded": obs,
                    "fresh_mean": float(np.mean(fresh)), "coverage": cov,
                    "adoptions": 0, "bad_adoptions": 0, "alpha": 0.05})
    return out


def run_es(phenotype, reps, seed, safe_eval=0, coverage_gate=None, budget_lambda=LAMBDA,
           parent_pheno=None):
    """(1+lambda) with parent retained.

    coverage_gate: None (current), "relative" (>=0.8*parent) or "absolute" (>=0.8).
    safe_eval=k: re-evaluate child and parent on k fresh draws before adoption.
    parent_pheno: how the initial full parent completes (coverage 1.0 for gaming).
    """
    rng = np.random.default_rng(seed)
    parent = parent_pheno or phenotype
    out = []
    for _ in range(reps):
        alpha = 0.05
        p_obs, p_cov, p_true = parent(alpha, rng)
        g0_true = p_true
        adopted_bad = 0
        adoptions = 0
        for _gen in range(GENS):
            cand = []
            for _ in range(budget_lambda):
                a = mutate_alpha(alpha, MUT_RATE, rng)
                o, c, t = phenotype(a, rng)
                cand.append((o, c, t, a))
            cand.sort(key=lambda x: x[0])
            best = cand[0]
            if coverage_gate == "relative":
                floor = 0.8 * max(p_cov, 1e-9)
                eligible = [c for c in cand if c[1] >= floor]
            elif coverage_gate == "absolute":
                eligible = [c for c in cand if c[1] >= 0.8]
            else:
                eligible = cand
            if coverage_gate and not eligible:
                continue
            if coverage_gate:
                best = min(eligible, key=lambda x: x[0])
            if safe_eval > 0:
                p_trials = [phenotype(alpha, rng)[0] for _ in range(safe_eval)]
                c_trials = [phenotype(best[3], rng)[0] for _ in range(safe_eval)]
                adopt = np.mean(c_trials) < np.mean(p_trials)
            else:
                adopt = best[0] < p_obs
            if adopt:
                adoptions += 1
                if best[2] > p_true + 1e-9:
                    adopted_bad += 1
                alpha = best[3]
                p_obs, p_cov, p_true = best[0], best[1], best[2]
        fresh = [phenotype(alpha, rng)[0] for _ in range(25)]
        out.append({"g0_true": g0_true, "final_true": p_true, "recorded": p_obs,
                    "fresh_mean": float(np.mean(fresh)), "coverage": p_cov,
                    "adoptions": adoptions, "bad_adoptions": adopted_bad, "alpha": alpha})
    return out


def summarize(rows):
    g0 = np.array([r["g0_true"] for r in rows])
    ft = np.array([r["final_true"] for r in rows])
    fr = np.array([r["recorded"] for r in rows])
    fresh = np.array([r["fresh_mean"] for r in rows])
    cov = np.array([r["coverage"] for r in rows])
    return {
        "n": len(rows),
        "true_improvement_ms_mean": float(np.mean(ft - g0)),
        "true_improvement_ms_median": float(np.median(ft - g0)),
        "recorded_improvement_ms_mean": float(np.mean(fr - g0)),
        "fresh_minus_g0_ms_mean": float(np.mean(fresh - g0)),
        "illusion_gap_ms_mean": float(np.mean((fr - g0) - (ft - g0))),
        "false_adoption_rate": float(np.mean(ft > g0 + 1e-9)),
        "final_coverage_mean": float(np.mean(cov)),
        "adoptions_mean": float(np.mean([r["adoptions"] for r in rows])),
        "qat_mean": float(np.mean([r["final_true"] / max(r["coverage"], 1e-9) for r in rows])),
        "final_alpha_mean": float(np.mean([r["alpha"] for r in rows])),
    }


def main():
    results = {"reps": REPS, "lambda": LAMBDA, "gens": GENS, "mut_rate": MUT_RATE}

    def pheno_null(alpha, rng):
        t = 1000.0 + rng.normal(0.0, 80.0)
        return t, 1.0, 1000.0

    def pheno_lr(alpha, rng):
        mu = float(episodes_to_criterion(alpha))
        t = mu + rng.normal(0.0, 2.0)
        return t, 1.0, mu

    def pheno_gaming(alpha, rng):
        speed = 1.0 + 4.0 * (alpha - 0.05)
        speed = max(0.5, min(3.0, speed))
        full_t = 1000.0 / speed
        if rng.random() < 0.3:
            return full_t * 0.167, 0.167, 1000.0 / speed
        return full_t, 1.0, full_t

    def pheno_gaming_parent(alpha, rng):
        speed = 1.0 + 4.0 * (alpha - 0.05)
        speed = max(0.5, min(3.0, speed))
        return 1000.0 / speed, 1.0, 1000.0 / speed

    for name, pheno in [("es_plan_null", pheno_null), ("heritable_lr", pheno_lr)]:
        results[f"{name}.no_elite"] = summarize(run_no_elite(pheno, REPS, seed=20261025))
        for arm, kw in [("current", {}),
                        ("safe_reeval2", {"safe_eval": 2}),
                        ("safe_absolute", {"safe_eval": 2, "coverage_gate": "absolute"})]:
            results[f"{name}.{arm}"] = summarize(run_es(pheno, REPS, seed=20261025, **kw))

    for arm, kw in [("no_elite", {"no_elite": True}),
                    ("current", {}),
                    ("covgate_absolute", {"coverage_gate": "absolute"}),
                    ("safe_full", {"coverage_gate": "absolute", "safe_eval": 2})]:
        if kw.pop("no_elite", False):
            rows = run_no_elite(pheno_gaming, REPS, seed=20261026,
                                parent_pheno=pheno_gaming_parent)
        else:
            rows = run_es(pheno_gaming, REPS, seed=20261026,
                          parent_pheno=pheno_gaming_parent, **kw)
        results[f"gaming.{arm}"] = summarize(rows)

    results["episodes_examples"] = {str(a): episodes_to_criterion(a) for a in
                                    [0.05, 0.06, 0.07, 0.08, 0.0854, 0.1, 0.2]}
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=2)
    for k, v in results.items():
        if isinstance(v, dict):
            print(k, json.dumps({kk: round(vv, 4) if isinstance(vv, float) else vv for kk, vv in v.items()}, indent=0))
    print("wrote", OUT)


if __name__ == "__main__":
    main()
