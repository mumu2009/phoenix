"""Acceptance gate for vendor patch PHOENIX_UNIT_POSITION ("tip".

Reads A2 rig JSONL results produced with ``--placement tip`` (native
content+context_units+unit_position seam) and applies the pre-registered gate:

  G1  overall  acc(gold) - acc(shuffled) >= +10 pp  AND Newcombe 95% CI lower > 0
      on BOTH K=8 and K=16;
  G2  hygiene  |acc(zero) - acc(no_units)| <= 5 pp (point estimate) on BOTH K;
  G3  provenance: every row-bearing record reports unit_position="tip" and
      unit_tip_repeated=1, context_units_used==K, skipped==0;
  G4  rows-only (arbitrary family) acc(gold) - acc(shuffled) >= +10 pp with
      Newcombe CI lower > 0 on BOTH K (replication at n>=50 of the n=25 A2 run).

Usage:
  python tools/unit_row_tip_gate.py \
      --items build/tmp/unit_row_rig/items.json \
      --results build/tmp/append_tip_impl/results_tip_k8.jsonl \
                build/tmp/append_tip_impl/results_tip_k16.jsonl \
      --out build/tmp/append_tip_impl/gate.json
"""
import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from unit_row_rig import newcombe_diff, mcnemar_exact, paired_bootstrap  # noqa: E402

ARMS = ["no_units", "gold", "shuffled", "zero", "random_scaled",
        "gold_scaled", "gold_norm25"]


def load_jsonl(paths):
    recs = []
    for p in paths:
        p = Path(p)
        if not p.exists():
            continue
        with open(p, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        recs.append(json.loads(line))
                    except Exception:
                        pass
    return recs


def by_item_table(recs, placement, k, families=None):
    sel = [r for r in recs if r.get("placement") == placement and r.get("k") == k]
    if families is not None:
        sel = [r for r in sel if r.get("family") in families]
    table = {}
    for r in sel:
        table.setdefault(r["item_id"], {})[r["arm"]] = bool(r["correct"])
    return sel, table


def pair_stats(table, a1, a2):
    pairs = []
    for v in table.values():
        if a1 in v and a2 in v:
            pairs.append((int(v[a1]), int(v[a2])))
    n = len(pairs)
    if not n:
        return {"n": 0}
    k1 = sum(a for a, _ in pairs)
    k2 = sum(b for _, b in pairs)
    lo, hi = newcombe_diff(k1, n, k2, n)
    b = sum(1 for a, c in pairs if a == 1 and c == 0)
    c = sum(1 for a, c in pairs if a == 0 and c == 1)
    blo, bhi = paired_bootstrap([a for a, _ in pairs], [b for _, b in pairs])
    return {
        "n": n,
        "acc_a_pct": round(100.0 * k1 / n, 2),
        "acc_b_pct": round(100.0 * k2 / n, 2),
        "diff_pp": round(100.0 * (k1 - k2) / n, 2),
        "newcombe_ci95_pp": [round(lo * 100, 2), round(hi * 100, 2)],
        "ci_lower_gt_zero": bool(lo > 0),
        "mcnemar_exact_p": float(mcnemar_exact(b, c)),
        "bootstrap95_pp": [round(blo * 100, 2), round(bhi * 100, 2)],
        "a_only": b,
        "b_only": c,
    }


def table_acc(sel):
    out = {}
    for arm in ARMS:
        vals = [bool(r["correct"]) for r in sel if r["arm"] == arm]
        if vals:
            out[arm] = {"correct": sum(vals), "n": len(vals),
                        "acc_pct": round(100.0 * sum(vals) / len(vals), 2)}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--items", required=True)
    ap.add_argument("--results", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--placement", default="tip")
    args = ap.parse_args()

    items_doc = json.loads(Path(args.items).read_text(encoding="utf-8"))
    fam = {it["item_id"]: it["family"] for it in items_doc["items"]}
    recs = load_jsonl(args.results)
    ks = sorted({r["k"] for r in recs if r.get("placement") == args.placement})

    report = {"placement": args.placement, "n_records": len(recs), "ks": {}}
    gate_overall = True
    gate_hygiene = True
    gate_provenance = True
    gate_rows_only = True

    for k in ks:
        sel, table = by_item_table(recs, args.placement, k)
        overall = table_acc(sel)
        gs = pair_stats(table, "gold", "shuffled")
        zn = pair_stats(table, "zero", "no_units")
        sn = pair_stats(table, "shuffled", "no_units")
        gn = pair_stats(table, "gold", "no_units")
        rn = pair_stats(table, "random_scaled", "no_units")
        rs = pair_stats(table, "random_scaled", "shuffled")
        gsc = pair_stats(table, "gold_scaled", "shuffled")
        gsn = pair_stats(table, "gold_scaled", "no_units")

        sel_ro, table_ro = by_item_table(recs, args.placement, k, {"arbitrary"})
        ro = table_acc(sel_ro)
        gs_ro = pair_stats(table_ro, "gold", "shuffled")
        zn_ro = pair_stats(table_ro, "zero", "no_units")
        rn_ro = pair_stats(table_ro, "random_scaled", "no_units")

        per_family = {}
        for f in ("arbitrary", "arith", "factual"):
            s, t = by_item_table(recs, args.placement, k, {f})
            per_family[f] = {"arms": table_acc(s),
                             "gold_minus_shuffled": pair_stats(t, "gold", "shuffled")}

        # provenance / accounting
        row_recs = [r for r in sel if r["arm"] != "no_units"]
        pos_ok = sum(1 for r in row_recs
                     if r.get("unit_position") == "tip"
                     and int(r.get("unit_tip_repeated", 0)) == 1
                     and int(r.get("context_units_used", -1)) == k
                     and int(r.get("context_units_skipped", -1)) == 0)
        prov = {
            "row_bearing_records": len(row_recs),
            "native_tip_ok": pos_ok,
            "native_tip_rate": round(pos_ok / len(row_recs), 4) if row_recs else None,
            "context_units_used_mean": round(
                sum(r.get("context_units_used", 0) for r in sel) / len(sel), 3) if sel else None,
            "context_units_skipped_total": sum(
                int(r.get("context_units_skipped", 0)) for r in sel),
        }

        k_ok = (gs["diff_pp"] >= 10.0 and gs["ci_lower_gt_zero"])
        h_ok = abs(zn["diff_pp"]) <= 5.0
        p_ok = prov["native_tip_rate"] == 1.0
        ro_ok = (gs_ro.get("diff_pp", -999) >= 10.0
                 and bool(gs_ro.get("ci_lower_gt_zero")))
        gate_overall = gate_overall and k_ok
        gate_hygiene = gate_hygiene and h_ok
        gate_provenance = gate_provenance and p_ok
        gate_rows_only = gate_rows_only and ro_ok

        report["ks"][str(k)] = {
            "n_items": len({r["item_id"] for r in sel}),
            "accuracy": overall,
            "gold_minus_shuffled": gs,
            "gold_minus_no_units": gn,
            "zero_minus_no_units": zn,
            "shuffled_minus_no_units": sn,
            "random_scaled_minus_no_units": rn,
            "random_scaled_minus_shuffled": rs,
            "gold_scaled_minus_shuffled": gsc,
            "gold_scaled_minus_no_units": gsn,
            "rows_only": {
                "n_items": len({r["item_id"] for r in sel_ro}),
                "accuracy": ro,
                "gold_minus_shuffled": gs_ro,
                "zero_minus_no_units": zn_ro,
                "random_scaled_minus_no_units": rn_ro,
            },
            "per_family": per_family,
            "provenance": prov,
            "checks": {"overall_gate": k_ok, "hygiene": h_ok,
                       "provenance": p_ok, "rows_only_gate": ro_ok},
        }

    report["gate"] = {
        "overall_gold_minus_shuffled": gate_overall,
        "hygiene_zero_minus_no_units": gate_hygiene,
        "provenance_native_tip": gate_provenance,
        "rows_only_gold_minus_shuffled": gate_rows_only,
        "PASS": bool(gate_overall and gate_hygiene and gate_provenance),
    }

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1), encoding="utf-8")

    print(f"placement={args.placement} records={len(recs)} K={ks}")
    for k in ks:
        r = report["ks"][str(k)]
        gs = r["gold_minus_shuffled"]
        zn = r["zero_minus_no_units"]
        gsr = r["rows_only"]["gold_minus_shuffled"]
        print(f"\nK={k}  n={r['n_items']}  native_tip={r['provenance']['native_tip_rate']}")
        for arm in ARMS:
            a = r["accuracy"].get(arm, {})
            print(f"  {arm:9s} {a.get('correct','?')}/{a.get('n','?')}"
                  f" = {a.get('acc_pct','?')}%")
        print(f"  gold-shuffled: {gs['diff_pp']:+.2f} pp  CI{gs['newcombe_ci95_pp']}"
              f"  McNemar p={gs['mcnemar_exact_p']:.3g}  gate={'PASS' if r['checks']['overall_gate'] else 'FAIL'}")
        print(f"  zero-no_units: {zn['diff_pp']:+.2f} pp  CI{zn['newcombe_ci95_pp']}"
              f"  hygiene={'PASS' if r['checks']['hygiene'] else 'FAIL'}")
        print(f"  shuffled-no_units: {sn['diff_pp']:+.2f} pp  CI{sn['newcombe_ci95_pp']}")
        if rn.get("n"):
            print(f"  [exploratory] random_scaled-no_units: {rn['diff_pp']:+.2f} pp"
                  f"  CI{rn['newcombe_ci95_pp']}")
        gsc = r["gold_scaled_minus_shuffled"]
        gsn = r["gold_scaled_minus_no_units"]
        if gsc.get("n"):
            print(f"  [exploratory] gold_scaled-shuffled: {gsc['diff_pp']:+.2f} pp"
                  f"  CI{gsc['newcombe_ci95_pp']}")
        if gsn.get("n"):
            print(f"  [exploratory] gold_scaled-no_units: {gsn['diff_pp']:+.2f} pp"
                  f"  CI{gsn['newcombe_ci95_pp']}")
        print(f"  rows-only n={r['rows_only']['n_items']}: gold-shuffled "
              f"{gsr['diff_pp']:+.2f} pp CI{gsr['newcombe_ci95_pp']}"
              f"  gate={'PASS' if r['checks']['rows_only_gate'] else 'FAIL'}")
    print(f"\nGATE PASS={report['gate']['PASS']}  {report['gate']}")
    print(f"wrote {out}")
    return 0 if report["gate"]["PASS"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
