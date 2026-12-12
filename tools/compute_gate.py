#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""compute_gate.py - pre-flight GO/NO-GO gate for a proposed experiment.

Owner rule: a run is worth its compute only if it can (a) change a KEEP/REVERT/
UNMEASURED decision, or (b) at least halve the relevant CI half-width, at a
bounded cost.  Everything else is a NO-GO, however cheap.

Design
------
The gate is deliberately dependency-free (stdlib only) and deterministic.  It
takes a *spec* (JSON file or --set key=value pairs) and returns

  * expected CI half-width at the proposed n (cluster-robust),
  * minimum detectable effect (MDE) and power at the effect of interest,
  * estimated wall / core / GPU hours from *measured* throughput,
  * GO / GO-AT-SMALLER-N / NO-GO with explicit reasons,
  * a value-per-100-hours figure for the ledger.

Formulas
--------
Binomial (a proportion, e.g. judge accuracy):
    se = sqrt(p*(1-p)/n)                 ; hw = z * se
    n  = z^2 * p*(1-p) / hw^2            ; n=6,400, p=.5 -> hw=0.01225
Cluster-robust (dates / topics / pairs reused across cells):
    deff = 1 + (m-1)*rho                 ; n_eff = n / deff
    hw   = z * se_ref * sqrt(n_ref/n_eff)
Ridge / GBM / MLP / symbolic regression (cell-level R^2):
    measured per-cell bootstrap sd from the existing runs (VARIANCE_LIBRARY),
    then the same sqrt(n_ref/n_eff) scaling.  A paired block contrast
    (content dR^2) uses the paired sd, not the level sd.
Power / MDE (two-sided alpha, normal approximation):
    power(effect) = Phi(effect/se - z) + Phi(-effect/se - z)
    mde(0.80)     = (z + z_80) * se
Cost (measured anchors, see THROUGHPUT / JOB_RATES):
    LLM: wall_h = calls * (3.6*h_per_1k + extra_decode_s) / 3600, where the
          measured h/1,000 calls already contains queueing at its slots/threads.
    CPU job: wall_h = units * seconds_per_unit / 3600.
    core_h = wall_h * threads_used;  gpu_h = wall_h for GPU runs.

Assumptions are printed with every verdict; nothing is silently defaulted.

Usage
-----
    python tools/compute_gate.py --demo
    python tools/compute_gate.py --retro
    python tools/compute_gate.py --spec spec.json --json
    python tools/compute_gate.py --set design=proportion n=2200 p=0.5 \
        materiality=0.02 model=qwen25-0.5b max_hours=2
    python tools/compute_gate.py --self-test

No network, no GPU, no service start.  Read-only: it writes nothing.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Tuple

Z95 = 1.959963984540054
Z80 = 0.8416212335729143


# --------------------------------------------------------------------------
# measured throughput (calls/min) and decode speed (tok/s)
# Sources: judge_factorial_20261209.md 2.4 (3 CPU models, 12 threads, 4 slots);
#          data_volume_convergence_20261204.md 2.2 (8B GPU, 8 workers);
#          panel_expanded_20261211 (7B/3B/phi exclusions, measured decode);
#          transmission_expanded_20261209.md (parallel 16, 28 threads).
# --------------------------------------------------------------------------
# Measured wall cost per 1,000 calls, with the decode speed used only to
# project cell output lengths that differ from the measured configuration.
# Sources: judge_factorial_20261209.md 2.4 (3 CPU models, 12 threads, 4 slots);
#          data_volume_convergence_20261204.md 2.2 (8B GPU, 8 workers, 3 slots);
#          transmission_expanded_20261209.md (16 slots, 28 threads, 8 generations);
#          panel_expanded_20261211 1.3 (measured decode exclusions).
THROUGHPUT: Dict[str, Dict[str, Any]] = {
    "qwen25-0.5b": dict(h_per_1k=0.205, tok_s=12.6, threads=12, slots=4,
                        ref_tokens_out=2, hw="cpu28", measured="judge_factorial 2.4"),
    "qwen25-1.5b": dict(h_per_1k=0.275, tok_s=6.7, threads=12, slots=4,
                        ref_tokens_out=2, hw="cpu28", measured="judge_factorial 2.4"),
    "smollm2-360m": dict(h_per_1k=0.253, tok_s=13.5, threads=12, slots=4,
                         ref_tokens_out=2, hw="cpu28", measured="judge_factorial 2.4"),
    # long-output, 16 slots on 28 threads: 36,192 calls / 7.3 h
    "qwen25-0.5b-long": dict(h_per_1k=0.202, tok_s=12.6, threads=28, slots=16,
                             ref_tokens_out=26, hw="cpu28", measured="transmission 2"),
    "qwen25-1.5b-long": dict(h_per_1k=0.202, tok_s=6.7, threads=28, slots=16,
                             ref_tokens_out=26, hw="cpu28", measured="transmission 2"),
    "llama32-3b-long": dict(h_per_1k=2.50, tok_s=1.03, threads=28, slots=16,
                            ref_tokens_out=26, hw="cpu28", measured="panel 1.3"),
    "llama31-8b": dict(h_per_1k=0.386, tok_s=7.3, threads=1, slots=8,
                       ref_tokens_out=2, hw="gpu1660", measured="data_volume 2.2: 2.47 h / 6,400"),
    "qwen25-7b": dict(h_per_1k=4.0, tok_s=1.4, threads=28, slots=16,
                      ref_tokens_out=2, hw="cpu28", measured="panel 1.1"),
    "phi35-mini": dict(h_per_1k=16.0, tok_s=0.46, threads=28, slots=16,
                       ref_tokens_out=2, hw="cpu28", measured="panel 1.3"),
}

# CPU job rates: measured seconds per unit (one CPU, single-threaded BLAS).
JOB_RATES: Dict[str, Dict[str, Any]] = {
    "ridge_cell": dict(sec_per_unit=15.66, threads=1, source="prop_expanded: 2004 s / 128 cells"),
    "gbm_cell": dict(sec_per_unit=30.88, threads=1, source="prop_expanded: 3428 s / 111 cells"),
    "sr_slice": dict(sec_per_unit=41.84, threads=1, source="memetics_formulas: 795 s / 19 slices"),
    "lean_build": dict(sec_per_unit=6.1, threads=4, source="lean_broadened: clean build"),
    "panel_build": dict(sec_per_unit=53.0, threads=1, source="prop_accel 3: 53 s both boards"),
}

# Variance library: measured per-unit bootstrap sd, with the n_ref at which it
# was measured.  These are *squared-error units of the outcome*, so the gate
# only needs the ratio n_ref/n to project a new half-width.
# Variance library.  "kind" matters:
#   sd = per-observation standard deviation at n_ref (binomial: sd=0.5, n_ref=1)
#   se = standard error *of the estimator* at n_ref (bootstrap CI / 1.96)
# Both project to a new n as se(n) = se_ref * sqrt(n_ref/n).
VARIANCE_LIBRARY: Dict[str, Dict[str, Any]] = {
    "judge_accuracy": dict(kind="sd", sd=0.5, n_ref=1,
                           source="binomial se at p=0.5"),
    "content_delta_r2": dict(kind="se", se=0.00013, n_ref=100000,
                             source="prop_expanded 4.4: dR2 CI +/-0.00025 at ~100k rows"),
    "ridge_level_r2": dict(kind="se", se=0.0091, n_ref=169294,
                           source="grid cell: R2 0.3919 +/-0.0178 at n=169,294"),
    "gbm_level_r2": dict(kind="se", se=0.014, n_ref=511,
                         source="memetics_formulas 3.9: random-split sd 0.0141"),
    "gbm_grouped_r2": dict(kind="se", se=0.104, n_ref=511,
                           source="memetics_formulas 3.9: grouped-split sd 0.1037"),
    "transmission_halflife": dict(kind="se", se=0.592, n_ref=4000,
                                  source="transmission 0: +/-1.16 at 4,000 chains"),
    "judge_auc": dict(kind="se", se=0.0058, n_ref=60293,
                      source="re-entry probe 0.773 +/-0.0113 at n=60,293"),
}


def phi(x: float) -> float:
    """Standard normal CDF (Abramowitz-Stegun 7.1.26, |err|<7.5e-8)."""
    t = 1.0 / (1.0 + 0.2316419 * abs(x))
    d = 0.3989422804014327 * math.exp(-0.5 * x * x)
    p = d * t * (0.319381530 + t * (-0.356563782 + t * (1.781477937 +
             t * (-1.821255978 + t * 1.330274429))))
    return 1.0 - p if x > 0 else p


# --------------------------------------------------------------------------
# spec
# --------------------------------------------------------------------------
@dataclass
class Spec:
    run_id: str = "proposed"
    question: str = ""
    design: str = "proportion"          # proportion|mean|r2|auc|halflife|custom
    n: int = 0                          # primary units (calls / pairs / cells / rows)
    n_ref: int = 0                      # units at which variance was measured
    se_ref: Optional[float] = None      # per-unit se at n_ref (overrides library)
    variance: Optional[str] = None      # key into VARIANCE_LIBRARY
    p: float = 0.5                      # proportion baseline
    effect: float = 0.0                 # effect to detect (absolute)
    prior_effect: Optional[float] = None
    prior_hw: Optional[float] = None    # prior CI half-width
    materiality: float = 0.005          # smallest decision-changing effect
    goal: str = "detect"                # detect | rule_out (equivalence)
    decision_threshold: Optional[float] = None  # default 0.0 or materiality
    clusters: int = 0                   # number of clusters (dates etc.)
    cluster_size: float = 0.0           # mean units per cluster
    icc: float = 0.0                    # intra-cluster correlation
    model: str = "qwen25-0.5b"          # LLM model OR cpu job name
    mode: str = "llm"                   # llm|cpu_job|gpu_job
    hardware: str = "cpu28"             # cpu28|cpu1|gpu1660
    calls: int = 0                      # LLM calls (default n)
    tokens_out: int = 2
    tokens_in: int = 120
    units: int = 0                      # cpu job units
    max_hours: float = 2.0
    bootstrap_draws: int = 300
    value_points: Optional[float] = None
    notes: str = ""

    # -- derived -----------------------------------------------------------
    def effective_n(self) -> float:
        n = float(self.n)
        if self.clusters and self.cluster_size and self.icc:
            deff = 1.0 + (self.cluster_size - 1.0) * self.icc
            n = n / deff
        return max(n, 1e-9)

    def design_deff(self) -> float:
        if self.clusters and self.cluster_size and self.icc:
            return 1.0 + (self.cluster_size - 1.0) * self.icc
        return 1.0

    def actual_calls(self) -> int:
        return int(self.calls or self.n or self.units)

    def resolve_se(self) -> Tuple[float, str, int]:
        """Return (per-unit se = se at n=1, provenance, n_ref).

        spec.se_ref and every library entry store the *measured* se at n_ref.
        The per-unit form is se_at_nref * sqrt(n_ref), so that downstream
        se(n) = se_unit / sqrt(n) == se_at_nref * sqrt(n_ref / n).  For a
        binomial, sd=0.5 is already per-observation (n_ref = 1).
        """
        if self.se_ref is not None and self.n_ref:
            return (float(self.se_ref) * math.sqrt(self.n_ref), "spec.se_ref",
                    int(self.n_ref))
        key = self.variance or self.design
        table = {
            "proportion": "judge_accuracy",
            "binomial": "judge_accuracy",
            "r2": "content_delta_r2",
            "auc": "judge_auc",
            "halflife": "transmission_halflife",
        }
        key = table.get(key, key)
        if key in VARIANCE_LIBRARY:
            rec = VARIANCE_LIBRARY[key]
            if rec["kind"] == "sd":
                se_ref = float(rec["sd"])
                per_unit = se_ref
            else:
                se_ref = float(rec["se"])
                per_unit = se_ref * math.sqrt(rec["n_ref"])
            return (per_unit, f"library:{key} ({rec['source']})", int(rec["n_ref"]))
        # fall back to binomial
        return math.sqrt(self.p * (1 - self.p)), "binomial(p)", 1


def ci_halfwidth(se_unit: float, n_eff: float) -> float:
    return Z95 * se_unit / math.sqrt(max(n_eff, 1e-9))


def mde(se_unit: float, n_eff: float, power: float = 0.80) -> float:
    z = Z80 if abs(power - 0.80) < 1e-9 else _z_for_power(power)
    return (Z95 + z) * se_unit / math.sqrt(max(n_eff, 1e-9))


def _z_for_power(power: float) -> float:
    lo, hi = 0.0, 6.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if phi(mid - Z95) < power:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def power_at(effect: float, se: float) -> float:
    if se <= 0:
        return 1.0
    return phi(effect / se - Z95) + phi(-effect / se - Z95)


def n_for_halfwidth(se_unit: float, hw_target: float) -> int:
    return int(math.ceil((Z95 * se_unit / hw_target) ** 2))


# --------------------------------------------------------------------------
# cost
# --------------------------------------------------------------------------
def llm_cost(spec: Spec) -> Dict[str, Any]:
    # pick the long-output anchor when the run is a generation task
    key = spec.model
    if spec.tokens_out >= 20 and f"{key}-long" in THROUGHPUT:
        key = f"{key}-long"
    if key not in THROUGHPUT:
        key = "qwen25-0.5b"
    t = THROUGHPUT[key]
    calls = spec.actual_calls()
    ref_out = t["ref_tokens_out"]
    # measured anchor + extra decode time for outputs longer than the anchor
    base_s = 3.6 * t["h_per_1k"]
    extra_s = max(0.0, (spec.tokens_out - ref_out)) / t["tok_s"]
    call_s = base_s + extra_s
    wall_h = calls * call_s / 3600.0
    threads = t["threads"]
    core_h = wall_h * threads
    return dict(mode="llm", model=key, calls=calls, call_s=call_s,
                wall_h=wall_h, core_h=core_h, gpu_h=wall_h if t["hw"].startswith("gpu") else 0.0,
                tok_s=t["tok_s"], anchor=t["measured"],
                assumptions=f"{t['h_per_1k']:.3f} h per 1,000 calls (measured, "
                            f"{t['slots']} slots/{t['threads']} threads); "
                            f"+{extra_s:.2f} s/call for {spec.tokens_out} output tokens")


def job_cost(spec: Spec) -> Dict[str, Any]:
    key = spec.model if spec.model in JOB_RATES else "ridge_cell"
    r = JOB_RATES[key]
    units = spec.units or spec.n
    sec = units * r["sec_per_unit"]
    if key in ("ridge_cell", "gbm_cell") and spec.bootstrap_draws:
        sec *= max(1.0, spec.bootstrap_draws / 300.0)
    wall_h = sec / 3600.0
    return dict(mode="cpu_job", model=key, units=units, wall_h=wall_h,
                core_h=wall_h * r["threads"], gpu_h=0.0, anchor=r["source"],
                assumptions=f"{r['sec_per_unit']:.2f} s/unit, {r['threads']} threads, "
                            f"bootstrap x{max(1.0, spec.bootstrap_draws/300.0):.2f}")


def estimate_cost(spec: Spec) -> Dict[str, Any]:
    if spec.mode == "cpu_job":
        return job_cost(spec)
    if spec.mode == "gpu_job":
        c = llm_cost(spec)
        c["mode"] = "gpu_job"
        c["gpu_h"] = c["wall_h"]
        return c
    return llm_cost(spec)


# --------------------------------------------------------------------------
# gate
# --------------------------------------------------------------------------
@dataclass
class Verdict:
    run_id: str
    verdict: str                       # GO | GO_AT_SMALLER_N | NO_GO
    expected_hw: float
    mde: float
    power: float
    cost_h: float
    core_h: float
    n: int
    n_eff: float
    deff: float
    decision_change: bool
    halves_ci: bool
    redundant: bool
    affordable_n: int
    affordable_hw: float
    reasons: List[str] = field(default_factory=list)
    value_per_100h: Optional[float] = None
    cost: Dict[str, Any] = field(default_factory=dict)
    assumptions: List[str] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return asdict(self)


def gate(spec: Spec) -> Verdict:
    se_unit, prov, n_ref = spec.resolve_se()
    n_eff = spec.effective_n()
    hw = ci_halfwidth(se_unit, n_eff)
    m = mde(se_unit, n_eff)
    pw = power_at(spec.effect, se_unit / math.sqrt(max(n_eff, 1e-9)))
    cost = estimate_cost(spec)
    cost_h = cost["wall_h"]
    reasons: List[str] = []

    # decision geometry ---------------------------------------------------
    thr = spec.decision_threshold if spec.decision_threshold is not None else spec.materiality
    if spec.prior_effect is None:
        resolvable = hw <= spec.materiality
        gap_txt = f"new claim; need hw <= materiality {spec.materiality:g}"
    else:
        gap = abs(spec.prior_effect - thr)
        resolvable = hw < gap
        gap_txt = f"prior effect {spec.prior_effect:g} vs threshold {thr:g}; gap {gap:g}"
    sensitive = True if spec.goal == "rule_out" else (m <= spec.materiality)
    decision_change = bool(resolvable and sensitive)
    if spec.goal == "rule_out":
        # an equivalence claim needs the CI to exclude the material effect
        resolvable = hw <= spec.materiality
        decision_change = bool(resolvable)

    halves = bool(spec.prior_hw and hw <= 0.5 * spec.prior_hw - 1e-12)
    redundant = bool(spec.prior_hw and spec.prior_hw <= spec.materiality / 2.0)

    # affordable n --------------------------------------------------------
    per_unit_h = cost_h / max(spec.actual_calls(), 1)
    affordable_n = int(math.floor(spec.max_hours / per_unit_h)) if per_unit_h > 0 else spec.n
    affordable_n = max(0, min(affordable_n, spec.actual_calls() * 8))
    # scale hw at the affordable n (same se/n_ref geometry)
    scale_n_eff = affordable_n / (n_eff / max(spec.actual_calls(), 1)) if spec.actual_calls() else 0
    affordable_hw = ci_halfwidth(se_unit, max(scale_n_eff, 1e-9))

    # verdict -------------------------------------------------------------
    if redundant:
        verdict = "NO_GO"
        reasons.append(f"redundant: prior half-width {spec.prior_hw:g} is already "
                       f"<= materiality/2 ({spec.materiality/2:g}); no decision left to move")
    elif spec.n <= 0 and not spec.units:
        verdict = "NO_GO"
        reasons.append("no n/units supplied")
    elif cost_h <= spec.max_hours and (decision_change or halves):
        verdict = "GO"
        if decision_change:
            if spec.goal == "rule_out":
                reasons.append(f"can rule out a material effect: hw {hw:.4g} <= materiality "
                               f"{spec.materiality:g} (equivalence across the CI)")
            else:
                reasons.append(f"can change a decision: {gap_txt}; MDE {m:.4g} <= materiality "
                               f"{spec.materiality:g} at 80% power")
        if halves:
            reasons.append(f"halves the CI: {spec.prior_hw:.4g} -> {hw:.4g} "
                           f"(<= {0.5*spec.prior_hw:.4g})")
    elif cost_h > spec.max_hours:
        # can a smaller n still pass the same criteria?
        if spec.goal == "rule_out":
            small_sensitive = True
            small_resolvable = affordable_hw <= spec.materiality
        else:
            small_sensitive = mde(se_unit, max(scale_n_eff, 1e-9)) <= spec.materiality
            small_resolvable = (affordable_hw <= spec.materiality) if spec.prior_effect is None \
                else (affordable_hw < abs(spec.prior_effect - thr))
        if affordable_n > 0 and small_sensitive and small_resolvable:
            verdict = "GO_AT_SMALLER_N"
            reasons.append(f"full n costs {cost_h:.2f} h > cap {spec.max_hours:g} h; "
                           f"n={affordable_n} fits and still decides (hw {affordable_hw:.4g})")
        else:
            verdict = "NO_GO"
            reasons.append(f"over budget: {cost_h:.2f} h > {spec.max_hours:g} h, and the "
                           f"affordable n={affordable_n} is underpowered "
                           f"(hw {affordable_hw:.4g}, MDE {mde(se_unit, max(scale_n_eff,1e-9)):.4g})")
    else:
        verdict = "NO_GO"
        if not sensitive:
            reasons.append(f"underpowered: MDE {m:.4g} > materiality {spec.materiality:g} "
                           f"at n={spec.n} (need n>={n_for_mde(se_unit, spec.materiality)})")
        if not resolvable:
            reasons.append(f"cannot resolve the decision: {gap_txt} vs hw {hw:.4g}")
        if not reasons:
            reasons.append("neither decision change nor CI halving")

    # value tier ----------------------------------------------------------
    vp = spec.value_points
    if vp is None:
        if decision_change and (spec.prior_hw is None or hw < (spec.prior_hw or 9e9)):
            vp = 3.0 if (spec.prior_hw and hw <= 0.5 * spec.prior_hw) else 2.0
        elif halves:
            vp = 1.0
        else:
            vp = 0.0
    value_per_100h = 100.0 * vp / cost_h if cost_h > 0 else None

    assumptions = [
        f"variance: {prov}",
        f"cluster deff {spec.design_deff():.3f} (m={spec.cluster_size:g}, icc={spec.icc:g}); "
        f"n_eff {n_eff:.1f}",
        f"cost anchor: {cost['anchor']}",
        cost.get("assumptions", ""),
        "z=1.96, 80% power, two-sided; normal approximation",
    ]
    if spec.design in ("r2", "halflife") and n_eff < 10000:
        assumptions.append("WARNING: n < 10,000 is below the calibration range of the "
                           "variance library; the sqrt projection is optimistic there")
    return Verdict(spec.run_id, verdict, hw, m, pw, cost_h, cost["core_h"], spec.n,
                   n_eff, spec.design_deff(), decision_change, halves, redundant,
                   affordable_n, affordable_hw, reasons, value_per_100h, cost,
                   [a for a in assumptions if a])


def n_for_mde(se_unit: float, target: float) -> int:
    return int(math.ceil(((Z95 + Z80) * se_unit / target) ** 2))


# --------------------------------------------------------------------------
# retrospective: the last 8 runs + the 2026-12-01 reference
# --------------------------------------------------------------------------
# cost is the measured wall time; allowed_h is what the gate would have spent
# on the smallest design that still satisfies its own decision rule.
RETRO: List[Dict[str, Any]] = [
    dict(run="hourly_propagation_20261201", date="12-01", role="reference (frozen)",
         n=107873, design="r2", effect=0.404, prior_hw=None, materiality=0.005,
         cost_h=0.42, core_h=0.42, allowed_h=0.42, verdict="GO", value=2,
         action="run as designed",
         note="first hourly panel; 1h R2 0.404 +/-0.016; 6h leak found later"),
    dict(run="data_volume_convergence_20261204", date="12-04..07", role="last 8",
         n=6400, design="proportion", effect=0.0, prior_hw=0.0065, materiality=0.02,
         cost_h=2.97, core_h=2.97, allowed_h=0.65, verdict="NO_GO", value=1,
         action="refuse 6,400-pair arm; 400 pairs already give +/-0.048",
         note="8B chance re-confirmed; stated stability rule needs 342k pairs = 53x budget"),
    dict(run="propagation_leak_audit_20261209", date="12-09", role="last 8",
         n=6, design="r2", effect=0.078, prior_hw=0.004, materiality=0.005,
         cost_h=0.383, core_h=0.383, allowed_h=0.383, verdict="GO", value=3,
         action="run immediately",
         note="found forward-shift leak; withdrew 6h R2 0.849->0.771; REVERT"),
    dict(run="propagation_expanded_20261209", date="12-09", role="last 8",
         n=128, design="r2", effect=0.0005, prior_hw=0.0015, materiality=0.005,
         cost_h=1.96, core_h=1.96, allowed_h=0.83, verdict="NO_GO", value=1,
         action="refuse 100-cell re-grid + GBM; keep LZY build, transfer, audit",
         note="0/28 raw content cells past gate; content CI already +/-0.0015"),
    dict(run="propagation_accelerated_20261209", date="12-09", role="last 8",
         n=92, design="r2", effect=0.3787, prior_hw=0.0252, materiality=0.005,
         cost_h=0.767, core_h=0.767, allowed_h=0.767, verdict="GO", value=2,
         action="run as designed",
         note="1.46-4x pipeline speedup, 92 cells, 16.8x content CI, bias 1.79x"),
    dict(run="judge_factorial_20261209", date="12-09..10", role="last 8",
         n=23790, design="proportion", effect=0.0036, prior_hw=0.02, materiality=0.02,
         cost_h=5.59, core_h=67.1, allowed_h=1.68, verdict="GO", value=3,
         action="GO but right-size to 7,203 calls (+/-0.02); 23,790 bought +/-0.0065",
         note="all CPU judges at chance -> judge line killed (REVERT); 8B blocked, 0 calls"),
    dict(run="transmission_expanded_20261209", date="12-09..10", role="last 8",
         n=36192, design="halflife", effect=19.51, prior_hw=1.16, materiality=2.0,
         cost_h=7.3, core_h=204.4, allowed_h=7.3, verdict="GO", value=2,
         action="run as designed (prereg ladder already capped)",
         note="half-life 19.51 [18.36,20.68]; temperature breakpoint 0.85 [0.5,1.1]"),
    dict(run="lean_broadened_20261211", date="12-11", role="last 8",
         n=86, design="r2", effect=1.0, prior_hw=None, materiality=0.5,
         cost_h=0.58, core_h=0.58, allowed_h=0.58, verdict="GO", value=2,
         action="run (cheapest evidence per theorem)",
         note="86 new machine-checked theorems; clean build 6.1 s; 35 min authoring"),
    dict(run="memetics_formulas_20261211", date="12-11", role="last 8",
         n=511, design="r2", effect=0.988, prior_hw=0.05, materiality=0.02,
         cost_h=0.33, core_h=0.33, allowed_h=0.33, verdict="GO", value=2,
         action="run (reanalysis of cached artifacts)",
         note="F1 validated (log-R2 0.988); F6 descriptive only; SR arm ~0"),
]


def retro_rows() -> List[Dict[str, Any]]:
    rows = []
    for r in RETRO:
        saved = max(0.0, r["cost_h"] - r["allowed_h"])
        rows.append(dict(r, saved_h=round(saved, 2),
                         value_per_100h=round(100.0 * r["value"] / r["cost_h"], 1)))
    return rows


def print_retro() -> None:
    rows = retro_rows()
    scored = [r for r in rows if r["role"] == "last 8"]
    print("\nRETROSPECTIVE - last 8 runs scored by the gate "
          "(cost in wall-hours; core-h in parentheses)\n")
    hdr = f"{'run':38s} {'n':>7s} {'cost_h':>7s} {'core_h':>8s} {'gate':>6s} " \
          f"{'value':>5s} {'v/100h':>7s} {'saved_h':>7s}  action"
    print(hdr)
    print("-" * len(hdr))
    for r in rows:
        print(f"{r['run']:38s} {r['n']:7d} {r['cost_h']:7.2f} {r['core_h']:8.1f} "
              f"{r['verdict']:>6s} {r['value']:5d} {r['value_per_100h']:7.1f} "
              f"{r['saved_h']:7.2f}  {r['action']}")
    total = sum(r["cost_h"] for r in scored)
    saved = sum(r["saved_h"] for r in scored)
    print("-" * len(hdr))
    print(f"scored cost {total:.2f} h; refused/right-sized saving {saved:.2f} h "
          f"({100*saved/total:.0f}% of the last-8 budget)")
    print("\nnotes:")
    for r in scored:
        print(f"  {r['run']}: {r['note']}")
    print("\nvalue scale: 3 = decision flip / leak found, 2 = new validated "
          "theorem/formula or capability, 1 = CI tightened or design rule, "
          "0 = null re-confirmed without tightening")


# --------------------------------------------------------------------------
# evidence curriculum: order the checks by expected decision value
# --------------------------------------------------------------------------
# The curriculum is not a training-data schedule (nothing here trains).  It is
# the order in which the *existing* gate ladder is bought: a reanalysis/audit
# first (C1, <=0.6 allowed h), then a CPU grid (C2, 0.6-2.0 h), then an LLM
# panel (C3, >2.0 h).  The survival curve is P(decision | class), estimated
# from the eight scored RETRO runs; the stop rule is the gate's own
# materiality threshold.  The recorded calibration is
# build/tmp/peer_ideas_20261212/results_curriculum.json (n=8, Wilson CIs).
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CURRICULUM_JSON = os.path.join(REPO_ROOT, "build", "tmp", "peer_ideas_20261212",
                               "results_curriculum.json")

# (key, label, predicate on the right-sized allowed_h)
CURRICULUM_CLASSES = [
    ("C1_reanalysis_audit_le_0.6h", "C1 reanalysis/audit",
     lambda r: r["allowed_h"] <= 0.60),
    ("C2_cpu_grid_0.6_2.0h", "C2 CPU grid",
     lambda r: 0.60 < r["allowed_h"] <= 2.0),
    ("C3_llm_panel_gt_2.0h", "C3 LLM panel",
     lambda r: r["allowed_h"] > 2.0),
]


def wilson_ci(k: int, n: int, z: float = Z95) -> List[float]:
    """Wilson score interval for k/n (the same interval the calibration used)."""
    if n == 0:
        return [0.0, 1.0]
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round((c - h) / d, 3), round((c + h) / d, 3)]


def curriculum_rows() -> Dict[str, Any]:
    """The evidence curriculum over the eight scored RETRO runs.

    A "decision" is a run with gate value >= 2 (a decision flip, a new
    validated theorem/formula, or a capability).  expected_h_per_decision is
    the right-sized (allowed) cost divided by P(decision); it is the number
    that prices escalation C1 -> C2 -> C3.  If the recorded calibration file is
    present it is attached under "recorded" for cross-checking; the rows are
    always recomputed from RETRO, so the tool stays self-contained.
    """
    runs = [r for r in retro_rows() if r["role"] == "last 8"]
    classes: List[Dict[str, Any]] = []
    for key, label, pred in CURRICULUM_CLASSES:
        rs = [r for r in runs if pred(r)]
        n = len(rs)
        k = sum(1 for r in rs if r["value"] >= 2)
        p = (k / n) if n else 0.0
        mean_cost = (sum(r["cost_h"] for r in rs) / n) if n else 0.0
        mean_allowed = (sum(r["allowed_h"] for r in rs) / n) if n else 0.0
        classes.append(dict(
            key=key, label=label, runs=[r["run"] for r in rs], n=n,
            decisions=k, p_decision=round(p, 3),
            p_decision_wilson95=wilson_ci(k, n),
            mean_cost_h=round(mean_cost, 2),
            mean_allowed_h=round(mean_allowed, 2),
            expected_h_per_decision=round(mean_allowed / p, 2) if p else None,
        ))
    by_key = {c["key"]: c for c in classes}
    p1 = by_key["C1_reanalysis_audit_le_0.6h"]["p_decision"]
    p2 = by_key["C2_cpu_grid_0.6_2.0h"]["p_decision"]
    c1 = by_key["C1_reanalysis_audit_le_0.6h"]["mean_allowed_h"]
    c2 = by_key["C2_cpu_grid_0.6_2.0h"]["mean_allowed_h"]
    c3 = by_key["C3_llm_panel_gt_2.0h"]["mean_allowed_h"]
    escalation = round(c1 + (1 - p1) * (c2 + (1 - p2) * c3), 2)

    # time to first decision: observed ledger order vs cheapest-class-first
    cum = 0.0
    observed = None
    for r in runs:
        cum += r["cost_h"]
        if r["value"] >= 2:
            observed = round(cum, 2)
            break
    cum = 0.0
    cheapest = None
    for r in sorted(runs, key=lambda x: (x["allowed_h"], -x["value"])):
        cum += r["allowed_h"]
        if r["value"] >= 2:
            cheapest = round(cum, 2)
            break

    total_cost = round(sum(r["cost_h"] for r in runs), 2)
    total_saved = round(sum(r["saved_h"] for r in runs), 2)
    out: Dict[str, Any] = dict(
        n_runs=len(runs), classes=classes,
        escalation=dict(
            policy="run C1; if no decision run C2; if no decision run C3",
            expected_cost_h_if_c1_answers=c1,
            expected_cost_h_new_question=escalation,
            expected_cost_h_random_order_mean=round(total_cost / len(runs), 2) if runs else None,
        ),
        time_to_first_decision_h=dict(
            observed_document_order=observed,
            cheapest_class_first=cheapest,
            reduction_pct=(round(100 * (observed - cheapest) / observed, 1)
                           if observed and cheapest is not None else None),
        ),
        gate_saving=dict(
            cost_h=total_cost, saved_h=total_saved,
            pct_of_budget=(round(100 * total_saved / total_cost, 1)
                           if total_cost else None),
        ),
        source="tools/compute_gate.py RETRO (8 scored runs); calibrated in "
               "results_curriculum.json",
        recorded=None,
    )
    if os.path.exists(CURRICULUM_JSON):
        try:
            with open(CURRICULUM_JSON, "r", encoding="utf-8") as f:
                rec = json.load(f)
            out["recorded"] = dict(
                path=os.path.relpath(CURRICULUM_JSON, REPO_ROOT),
                n_runs=rec.get("n_runs"),
                expected_h_per_decision={k: v.get("expected_cost_per_decision_h")
                                         for k, v in (rec.get("classes") or {}).items()},
                time_to_first_decision_h=rec.get("time_to_first_decision_h"),
                gate_saving=rec.get("gate_saving"),
            )
        except (OSError, ValueError):
            out["recorded"] = None
    return out


def print_curriculum() -> None:
    rows = curriculum_rows()
    print("\nEVIDENCE CURRICULUM - buy the cheapest class that can still decide "
          "(RETRO, %d scored runs)\n" % rows["n_runs"])
    hdr = (f"{'class':26s} {'runs':>4s} {'P(dec)':>7s} {'Wilson 95%':>15s} "
           f"{'mean h':>7s} {'allowed h':>9s} {'h/decision':>10s}")
    print(hdr)
    print("-" * len(hdr))
    for c in rows["classes"]:
        lo, hi = c["p_decision_wilson95"]
        exp = "-" if c["expected_h_per_decision"] is None else f"{c['expected_h_per_decision']:.2f}"
        print(f"{c['label']:26s} {c['n']:4d} {c['p_decision']:7.2f} "
              f"{('[%.3f, %.3f]' % (lo, hi)):>15s} {c['mean_cost_h']:7.2f} "
              f"{c['mean_allowed_h']:9.2f} {exp:>10s}")
    esc = rows["escalation"]
    print("\nescalation: %s" % esc["policy"])
    print("  expected cost to a first decision: %.2f h "
          "(random ledger order: %.2f h)"
          % (esc["expected_cost_h_if_c1_answers"], esc["expected_cost_h_random_order_mean"]))
    print("  a new question that C1 cannot answer: %.2f h" %
          esc["expected_cost_h_new_question"])
    tt = rows["time_to_first_decision_h"]
    if tt["reduction_pct"] is not None:
        print("time to first decision: observed %.2f h -> cheapest-class-first %.2f h "
              "(-%.1f%%)" % (tt["observed_document_order"], tt["cheapest_class_first"],
                             tt["reduction_pct"]))
    gs = rows["gate_saving"]
    if gs["pct_of_budget"] is not None:
        print("gate right-sizing: %.2f h saved of %.2f h (%.0f%%) with no decision lost"
              % (gs["saved_h"], gs["cost_h"], gs["pct_of_budget"]))
    rec = rows.get("recorded")
    if rec:
        print("\nrecorded calibration (n=%s): %s" %
              (rec["n_runs"], rec["path"]))
        for k, v in (rec["expected_h_per_decision"] or {}).items():
            print("  %-30s %s h/decision" % (k, v))
    else:
        print("\nrecorded calibration absent (%s); rows are recomputed from RETRO"
              % os.path.relpath(CURRICULUM_JSON, REPO_ROOT))
    print("\nnotes:")
    for c in rows["classes"]:
        print("  %s: %s" % (c["label"], ", ".join(c["runs"]) or "none"))
    print("\nvalue scale: a decision = RETRO value >= 2 (decision flip, validated "
          "theorem/formula, capability); 0-1 runs are CI tightening/null controls.")
    print("limits: n=8 ledger runs, so P(decision) is a bound, not a precision "
          "estimate; a training-data curriculum is NOT measurable here (nothing trains).")


def print_verdict(v: Verdict) -> None:
    print(f"\n=== {v.run_id}: {v.verdict} ===")
    print(f"n={v.n}  n_eff={v.n_eff:.1f}  deff={v.deff:.3f}")
    print(f"expected CI half-width : {v.expected_hw:.6g}")
    print(f"MDE (80% power, 95%)   : {v.mde:.6g}")
    print(f"power at effect {v.power:.3f}")
    print(f"cost                   : {v.cost_h:.3f} wall-h  ({v.core_h:.2f} core-h)")
    if v.affordable_n:
        print(f"affordable n           : {v.affordable_n} (hw {v.affordable_hw:.6g})")
    print(f"decision change        : {v.decision_change}   halves CI: {v.halves_ci}")
    if v.value_per_100h is not None:
        print(f"value per 100 h        : {v.value_per_100h:.1f}")
    for r in v.reasons:
        print(f"  - {r}")
    print("assumptions:")
    for a in v.assumptions:
        print(f"  * {a}")


# --------------------------------------------------------------------------
# demo + self-test
# --------------------------------------------------------------------------
DEMO: List[Spec] = [
    Spec(run_id="memetics/judge/repeat-precise-null",
         question="Re-run the 0.5B judge on 4,400 pairs (prior is already +/-0.006)",
         design="proportion", n=4400, p=0.5, effect=0.03, prior_effect=0.0,
         prior_hw=0.006, materiality=0.02, decision_threshold=0.0,
         model="qwen25-0.5b", mode="llm", tokens_out=2, max_hours=2.0),
    Spec(run_id="memetics/content/delta-r2",
         question="Does content add a decision-sized >=0.005 R2? (new, no prior)",
         design="r2", n=100000, variance="content_delta_r2", effect=0.005,
         prior_effect=None, prior_hw=None, materiality=0.005,
         decision_threshold=0.005, model="ridge_cell", mode="cpu_job",
         units=128, max_hours=2.0),
    Spec(run_id="memetics/transmission/halflife",
         question="Is the temperature breakpoint distinguishable from the floor?",
         design="halflife", n=4000, variance="transmission_halflife", effect=10.0,
         prior_effect=16.2, prior_hw=1.16, materiality=2.0, decision_threshold=10.0,
         clusters=0, cluster_size=0, icc=0.0,
         model="qwen25-1.5b", mode="llm", calls=36192, tokens_out=26, max_hours=8.0),
    Spec(run_id="memetics/judge/equivalence-7203",
         question="Rule out a >=2pp judge skill at 3 models x 2,401 calls",
         design="proportion", n=7203, p=0.5, effect=0.02, prior_effect=0.0,
         prior_hw=0.02, materiality=0.02, decision_threshold=0.0, goal="rule_out",
         model="qwen25-0.5b", mode="llm", tokens_out=2, max_hours=2.0),
    Spec(run_id="memetics/judge/full-8b-grid",
         question="Full 120k-call 8B judge grid when a +/-0.006 null already exists",
         design="proportion", n=120000, p=0.5, effect=0.01, prior_effect=0.0,
         prior_hw=0.006, materiality=0.02, decision_threshold=0.0,
         model="llama31-8b", mode="gpu_job", tokens_out=2, max_hours=3.0),
]


def demo() -> None:
    print("COMPUTE GATE - demo (memetics line)")
    for s in DEMO:
        print_verdict(gate(s))


def self_test() -> int:
    ok = 0
    total = 0

    def check(cond, label):
        nonlocal ok, total
        total += 1
        if cond:
            ok += 1
        else:
            print(f"self-test FAILED: {label}")

    # binomial: n=6400, p=.5 -> hw 0.01225 (doc measured 0.0117 with its own z)
    hw = ci_halfwidth(0.5, 6400)
    check(abs(hw - 0.01225) < 0.0002, f"binomial hw {hw}")
    # n for +/-0.05 at p=.5 -> 385
    n = n_for_halfwidth(0.5, 0.05)
    check(380 <= n <= 390, f"n(0.05) {n}")
    # n for +/-0.10 -> 97
    n = n_for_halfwidth(0.5, 0.10)
    check(95 <= n <= 99, f"n(0.10) {n}")
    # cluster inflation: m=10, rho=.05 -> deff 1.45
    s = Spec(n=1000, clusters=100, cluster_size=10, icc=0.05)
    check(abs(s.design_deff() - 1.45) < 1e-9, "cluster deff")
    # MDE at n=400 p=.5 (se=.025) -> 0.0700
    m = mde(0.5, 400)
    check(abs(m - 0.0700) < 0.0002, f"MDE {m}")
    # power monotone
    se = 0.5 / math.sqrt(400)
    check(power_at(0.07, se) > power_at(0.03, se), "power monotone")
    # cost: 6,400 8B GPU calls at 43.2/min -> 2.47 h
    v = gate(Spec(run_id="t", design="proportion", n=6400, p=0.5, effect=0.0,
                  prior_effect=0.0, prior_hw=0.006, materiality=0.02,
                  model="llama31-8b", mode="gpu_job", max_hours=99))
    check(abs(v.cost_h - 2.47) < 0.05, f"gpu cost {v.cost_h}")
    # cap forces smaller n or no-go, never silently GO over budget
    v = gate(Spec(run_id="t2", design="proportion", n=6400, p=0.5, effect=0.0,
                  prior_effect=0.0, prior_hw=0.006, materiality=0.02,
                  model="llama31-8b", mode="gpu_job", max_hours=1.0))
    check(v.verdict != "GO" and v.cost_h > 1.0, f"cap {v.verdict}")
    # redundant prior -> NO_GO
    v = gate(Spec(run_id="t3", design="proportion", n=1000, p=0.5, effect=0.0,
                  prior_effect=0.0, prior_hw=0.001, materiality=0.02,
                  model="qwen25-0.5b", max_hours=9))
    check(v.verdict == "NO_GO" and v.redundant, "redundant")
    # ---- evidence curriculum (new path) ----------------------------------
    cur = curriculum_rows()
    # every scored run lands in exactly one class; C1+C2+C3 = 8
    check(len(cur["classes"]) == 3 and
          sum(c["n"] for c in cur["classes"]) == cur["n_runs"] == 8,
          f"curriculum partition {[c['n'] for c in cur['classes']]}")
    # expected hours per decision match the recorded calibration
    got = {c["key"]: c["expected_h_per_decision"] for c in cur["classes"]}
    check(abs(got["C1_reanalysis_audit_le_0.6h"] - 0.43) < 1e-9 and
          abs(got["C2_cpu_grid_0.6_2.0h"] - 1.96) < 1e-9 and
          abs(got["C3_llm_panel_gt_2.0h"] - 7.30) < 1e-9,
          f"curriculum hours {got}")
    # gate right-sizing: 7.36 h of 19.88 h = 37 %
    check(abs(cur["gate_saving"]["saved_h"] - 7.36) < 1e-9 and
          abs(cur["gate_saving"]["pct_of_budget"] - 37.0) < 1e-9,
          f"curriculum saving {cur['gate_saving']}")
    # first decision: 3.35 h observed -> 0.33 h cheapest-first
    tt = cur["time_to_first_decision_h"]
    check(abs(tt["observed_document_order"] - 3.35) < 1e-9 and
          abs(tt["cheapest_class_first"] - 0.33) < 1e-9 and
          abs(tt["reduction_pct"] - 90.1) < 1e-9,
          f"curriculum first decision {tt}")
    print(f"self-test: {ok}/{total} checks passed")
    return 0 if ok == total else 1


# --------------------------------------------------------------------------
def parse_set(pairs: List[str], base: Optional[Spec] = None) -> Spec:
    s = base or Spec()
    for p in pairs:
        if "=" not in p:
            raise SystemExit(f"--set expects key=value, got {p!r}")
        k, v = p.split("=", 1)
        if k not in Spec.__dataclass_fields__:
            raise SystemExit(f"unknown spec key {k!r}")
        tp = Spec.__dataclass_fields__[k].type
        # with `from __future__ import annotations` these are strings
        if tp == "bool":
            val: Any = v.lower() in ("1", "true", "yes")
        elif tp == "int":
            val = int(float(v))
        elif tp == "float":
            val = float(v)
        elif tp == "Optional[float]":
            val = None if v.lower() in ("none", "null", "") else float(v)
        elif tp == "Optional[int]":
            val = None if v.lower() in ("none", "null", "") else int(float(v))
        else:
            val = v
        setattr(s, k, val)
    return s


def load_spec(path: str) -> Spec:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    known = set(Spec.__dataclass_fields__)
    unknown = set(data) - known
    if unknown:
        raise SystemExit(f"unknown spec keys: {sorted(unknown)}")
    return Spec(**data)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Pre-flight compute gate (GO/NO-GO).")
    ap.add_argument("--spec", help="JSON spec file")
    ap.add_argument("--set", nargs="*", default=None, help="key=value overrides")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--retro", action="store_true")
    ap.add_argument("--curriculum", action="store_true",
                    help="evidence curriculum C1/C2/C3 with expected hours per decision")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    if a.self_test:
        return self_test()
    if a.retro:
        print_retro()
        return 0
    if a.curriculum:
        if a.json:
            print(json.dumps(curriculum_rows(), indent=1, ensure_ascii=False, default=str))
        else:
            print_curriculum()
        return 0
    if a.demo:
        demo()
        return 0
    if a.spec or a.set:
        s = load_spec(a.spec) if a.spec else Spec()
        if a.set:
            s = parse_set(a.set, s)
        v = gate(s)
        if a.json:
            print(json.dumps(v.as_dict(), indent=2, ensure_ascii=False, default=str))
        else:
            print_verdict(v)
        return 0

    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
