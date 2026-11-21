"""Dose-response analysis for the exploratory production-norm controls.

Reads:
  * primary 5-arm tip results (no_units/gold/shuffled/zero/random_scaled)
  * results_goldscaled_k{8,16}.jsonl   (arm: gold_scaled, L2 norm 0.55)
  * results_goldnorm25_k{8,16}.jsonl   (arm: gold_norm25, L2 norm 2.5)
and reports, on the pre-registered 50-item subset (indices 0,4,...,196), per K:
per-arm accuracy and Newcombe 95% CI for each arm minus no_units, overall and
rows-only (arbitrary).  Raw `gold` (norm ~24) comes from the primary files.
Descriptive/exploratory only.
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from unit_row_tip_gate import load_jsonl, table_acc, pair_stats, by_item_table  # noqa: E402

NORM_ARMS = ["no_units", "shuffled", "gold", "gold_scaled", "gold_norm25"]
LABEL = {"gold": "raw ~24", "gold_scaled": "0.55", "gold_norm25": "2.5"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--items", required=True)
    ap.add_argument("--primary", nargs="+", required=True)
    ap.add_argument("--goldscaled", nargs="+", default=[])
    ap.add_argument("--norm25", nargs="+", default=[])
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    doc = json.loads(Path(args.items).read_text(encoding="utf-8"))
    items = doc["items"]
    subset_ids = {items[i]["item_id"] for i in range(0, len(items), 4)}
    recs = load_jsonl(args.primary + args.goldscaled + args.norm25)
    recs = [r for r in recs if r.get("placement") == "tip"
            and r["item_id"] in subset_ids]
    ks = sorted({r["k"] for r in recs})

    report = {"subset": "indices 0,4,...,196", "n_subset": len(subset_ids),
              "ks": {}}
    for k in ks:
        _, table = by_item_table(recs, "tip", k)

        def arm_rows(tbl):
            out = {}
            for arm in NORM_ARMS:
                pairs = [(int(v.get(arm)), int(v.get("no_units")))
                         for v in tbl.values()
                         if arm in v and "no_units" in v]
                n = len(pairs)
                if not n:
                    continue
                k1 = sum(a for a, _ in pairs)
                k2 = sum(b for _, b in pairs)
                out[arm] = {
                    "correct": k1, "n": n,
                    "acc_pct": round(100.0 * k1 / n, 2),
                    "vs_no_units": pair_stats(tbl, arm, "no_units"),
                }
            return out

        overall = arm_rows(table)
        _, ro_tbl = by_item_table(recs, "tip", k, {"arbitrary"})
        rows_only = arm_rows(ro_tbl)
        report["ks"][str(k)] = {"overall": overall, "rows_only": rows_only}

        print(f"\nK={k}  subset n={len(table)}")
        print("  overall:")
        for arm in NORM_ARMS:
            a = overall.get(arm)
            if a:
                print(f"    {arm:12s} ({LABEL.get(arm,'-')}) {a['correct']}/{a['n']}"
                      f" = {a['acc_pct']}%  vs no_units "
                      f"{a['vs_no_units']['diff_pp']:+.2f} pp"
                      f" {a['vs_no_units']['newcombe_ci95_pp']}")
        print("  rows-only:")
        for arm in NORM_ARMS:
            a = rows_only.get(arm)
            if a:
                print(f"    {arm:12s} ({LABEL.get(arm,'-')}) {a['correct']}/{a['n']}"
                      f" = {a['acc_pct']}%  vs no_units "
                      f"{a['vs_no_units']['diff_pp']:+.2f} pp"
                      f" {a['vs_no_units']['newcombe_ci95_pp']}")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(f"\nwrote {out}")


if __name__ == "__main__":
    main()
