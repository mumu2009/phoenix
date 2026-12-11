"""f5_fig.py -- two figures for the formulas doc.

fig1: retention half-life H(T) per composition with the fitted floor+exponential law and
      bootstrap CIs, plus the rejected candidate curves for the pooled data.
fig2: the cell-level propagation surface: observed leak-free cell R2 against the GBM
      prediction and against the symbolic expression, on the grouped-slice holdout.

Output: build/tmp/memetics_formulas_20261211/results/fig_halflife.png,
        build/tmp/memetics_formulas_20261211/results/fig_models.png
"""
import os, json
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT = r"E:\079\v6.0Alixander\phoenix\build\tmp\memetics_formulas_20261211\results"


def floor_form(T, p):
    return p["Hinf"] + p["H0"] * np.exp(-p["k"] * T)


def main():
    d = json.load(open(os.path.join(OUT, "decay_forms.json"), encoding="utf-8"))
    T = np.array(d["temps"], float)
    fig, ax = plt.subplots(1, 2, figsize=(11.5, 4.4))
    a = ax[0]
    Hp = np.array(d["H_pooled_retention"], float)
    ci = np.array(d["forms"]["POOLED"]["_H_by_T"]["H_ci"], float)
    a.errorbar(T, Hp, yerr=[Hp - ci[:, 0], ci[:, 1] - Hp], fmt="o", color="k",
               capsize=3, label="observed (seed-cluster 95 % CI)", zorder=5)
    tt = np.linspace(0, 1.55, 400)
    a.plot(tt, floor_form(tt, d["forms"]["POOLED"]["floor"]["params"]), "-",
           color="C0", lw=2, label=r"$H_\infty+H_0 e^{-kT}$ (best)")
    a.plot(tt, d["forms"]["POOLED"]["exp"]["params"]["H0"]
           * np.exp(-d["forms"]["POOLED"]["exp"]["params"]["k"] * tt), "--",
           color="C3", lw=1.5, label=r"$H_0 e^{-kT}$")
    a.plot(tt, d["forms"]["POOLED"]["pow"]["params"]["a"]
           * np.power(np.maximum(tt, 1e-6), -d["forms"]["POOLED"]["pow"]["params"]["b"]),
           ":", color="C2", lw=1.5, label=r"$aT^{-b}$")
    a.set_yscale("log")
    a.set_xlabel("temperature T")
    a.set_ylabel("retention half-life H (generations)")
    a.set_title("pooled: half-life vs temperature")
    a.legend(fontsize=8)
    a.grid(alpha=0.3)

    b = ax[1]
    for c, col in zip(["S15", "S05", "MX"], ["C0", "C1", "C4"]):
        Hc = np.array(d["forms"][c]["_H_by_T"]["H_point"], float)
        g = T[np.isfinite(Hc)]
        v = Hc[np.isfinite(Hc)]
        pf = d["forms"][c]["floor"]["params"]
        m = d["forms"]["_composition_multiplier"]["m"][c]
        b.plot(g, v, "o", color=col, label=f"{c} observed")
        b.plot(tt, floor_form(tt, pf), "-", color=col, lw=1.4, alpha=0.8)
        b.plot(tt, m * floor_form(tt, d["forms"]["POOLED"]["floor"]["params"]), "--",
               color=col, lw=1.2, alpha=0.7)
    b.set_yscale("log")
    b.set_xlabel("temperature T")
    b.set_ylabel("retention half-life H (generations)")
    b.set_title("per composition (+ shared-shape x multiplier)")
    b.legend(fontsize=7)
    b.grid(alpha=0.3)
    fig.tight_layout()
    p1 = os.path.join(OUT, "fig_halflife.png")
    fig.savefig(p1, dpi=150)
    print("wrote", p1)

    m = json.load(open(os.path.join(OUT, "models.json"), encoding="utf-8"))
    runs = [r for r in m["runs"] if r["scheme"] == "grouped"]
    fig2, ax2 = plt.subplots(1, 2, figsize=(11, 4.2))
    k = ["constant", "inv_h", "exp_h", "ols", "gbm", "mlp", "sr"]
    lab = ["const", "a-b/h", "a·e(-b/h)", "OLS", "GBM", "MLP", "SR"]
    for j, (scheme, col) in enumerate((("random", "C0"), ("grouped", "C1"))):
        mu = [m["summary"][scheme][x]["mean_r2_test"] for x in k]
        sd = [m["summary"][scheme][x]["sd"] for x in k]
        ax2[0].errorbar(np.arange(len(k)) + (0.12 if j else -0.12), mu, yerr=sd,
                        fmt="o", color=col, capsize=3,
                        label=f"{scheme} cell split")
    ax2[0].set_xticks(np.arange(len(k)))
    ax2[0].set_xticklabels(lab, fontsize=8)
    ax2[0].set_ylabel("held-out $R^2$")
    ax2[0].set_title("propagation law: held-out $R^2$ by model")
    ax2[0].axhline(0, color="k", lw=0.6)
    ax2[0].legend(fontsize=8)
    ax2[0].grid(alpha=0.3)
    ax2[1].scatter([r["row"]["gbm"] for r in runs], [r["row"]["sr"] for r in runs],
                   s=40, label="SR")
    lo = min(min(r["row"]["gbm"] for r in runs), min(r["row"]["sr"] for r in runs))
    hi = max(max(r["row"]["gbm"] for r in runs), max(r["row"]["sr"] for r in runs))
    ax2[1].plot([lo, hi], [lo, hi], "k--", lw=0.8)
    ax2[1].set_xlabel("GBM held-out $R^2$")
    ax2[1].set_ylabel("symbolic-regression held-out $R^2$")
    ax2[1].set_title("grouped-slice holdout: SR vs GBM")
    ax2[1].grid(alpha=0.3)
    fig2.tight_layout()
    p2 = os.path.join(OUT, "fig_models.png")
    fig2.savefig(p2, dpi=150)
    print("wrote", p2)


if __name__ == "__main__":
    main()
