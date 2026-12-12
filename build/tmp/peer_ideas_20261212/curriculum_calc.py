"""Curriculum (stage-ordering) benefit computed from the existing gate ledger.

Source of truth: tools/compute_gate.py RETRO (8 scored runs, cost_h, allowed_h, value, verdict),
mirrored in doc/v10.1/compute_gate_20261211.md section 5.  This script does NOT re-derive the
runs; it reads the ledger out of compute_gate.py by import (no writes, stdlib only) and prints:

  * evidence-class survival curve: P(decision | class), Wilson 95% CI, mean cost;
  * expected cost per decision under cheapest-class-first escalation;
  * time-to-first-decision under the observed document order vs the class order;
  * the gate's own saving (cost_h - allowed_h).

Run: python build/tmp/peer_ideas_20261212/curriculum_calc.py
"""
import json
import math
import sys

sys.path.insert(0, "tools")
import compute_gate as cg  # noqa: E402


def wilson(k, n, z=1.959963984540054):
    if n == 0:
        return [0.0, 1.0]
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round((c - h) / d, 3), round((c + h) / d, 3)]


def main():
    rows = cg.retro_rows()
    rows = [r for r in rows if r["role"] == "last 8"]
    # evidence classes by right-sized (allowed) cost
    cls = {
        "C1_reanalysis_audit_le_0.6h": [r for r in rows if r["allowed_h"] <= 0.60],
        "C2_cpu_grid_0.6_2.0h": [r for r in rows if 0.60 < r["allowed_h"] <= 2.0],
        "C3_llm_panel_gt_2.0h": [r for r in rows if r["allowed_h"] > 2.0],
    }
    out = {"n_runs": len(rows), "total_cost_h": round(sum(r["cost_h"] for r in rows), 2),
           "total_saved_h": round(sum(r["saved_h"] for r in rows), 2), "classes": {}}
    for name, rs in cls.items():
        k = sum(1 for r in rs if r["value"] >= 2)
        cost = sum(r["cost_h"] for r in rs) / len(rs)
        allowed = sum(r["allowed_h"] for r in rs) / len(rs)
        out["classes"][name] = {
            "runs": [r["run"] for r in rs],
            "n": len(rs),
            "decisions_v_ge_2": k,
            "p_decision": round(k / len(rs), 3),
            "p_decision_wilson95": wilson(k, len(rs)),
            "mean_cost_h": round(cost, 2),
            "mean_allowed_h": round(allowed, 2),
            "expected_cost_per_decision_h": round(allowed / (k / len(rs)), 2) if k else None,
        }
    # expected cost to first decision escalating C1 -> C2 -> C3
    p1 = out["classes"]["C1_reanalysis_audit_le_0.6h"]["p_decision"]
    p2 = out["classes"]["C2_cpu_grid_0.6_2.0h"]["p_decision"]
    c1 = out["classes"]["C1_reanalysis_audit_le_0.6h"]["mean_allowed_h"]
    c2 = out["classes"]["C2_cpu_grid_0.6_2.0h"]["mean_allowed_h"]
    c3 = out["classes"]["C3_llm_panel_gt_2.0h"]["mean_allowed_h"]
    out["escalation"] = {
        "policy": "run C1; if no decision run C2; if no decision run C3",
        "expected_cost_h_if_c1_answers": c1,
        "expected_cost_h_new_question": round(c1 + (1 - p1) * (c2 + (1 - p2) * c3), 2),
        "expected_cost_h_random_order_mean": round(out["total_cost_h"] / len(rows), 2),
    }
    # observed document order vs class order: time to first decision
    order = [r["run"] for r in rows]
    cum = 0.0
    first_doc = None
    for r in rows:
        cum += r["cost_h"]
        if r["value"] >= 2:
            first_doc = round(cum, 2)
            break
    cheapest_first = sorted(rows, key=lambda r: (r["allowed_h"], -r["value"]))
    cum = 0.0
    first_cls = None
    for r in cheapest_first:
        cum += r["allowed_h"]
        if r["value"] >= 2:
            first_cls = round(cum, 2)
            break
    out["time_to_first_decision_h"] = {
        "observed_document_order": first_doc,
        "cheapest_class_first": first_cls,
        "reduction_pct": round(100 * (first_doc - first_cls) / first_doc, 1),
    }
    out["gate_saving"] = {
        "cost_h": out["total_cost_h"], "saved_h": out["total_saved_h"],
        "pct_of_budget": round(100 * out["total_saved_h"] / out["total_cost_h"], 1),
    }
    out["order"] = order
    print(json.dumps(out, indent=1))
    with open("build/tmp/peer_ideas_20261212/results_curriculum.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)


if __name__ == "__main__":
    main()
