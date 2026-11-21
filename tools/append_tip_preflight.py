"""Pre-flight for vendor unit_position=tip: compare native server placement
against the A2 rig's client-side hidden simulation, and confirm the default
stays prepend.

Usage: python tools/append_tip_preflight.py --server http://127.0.0.1:8103
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import unit_row_rig as rig_mod  # noqa: E402

WORK = Path(__file__).resolve().parent.parent / "build" / "tmp" / "unit_row_rig"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default="http://127.0.0.1:8103")
    ap.add_argument("--items", default=str(WORK / "items.json"))
    ap.add_argument("--item", default="A020")
    ap.add_argument("--k", type=int, default=16)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    doc = rig_mod.load_items(Path(args.items))
    rig = rig_mod.Rig(args.server, doc)
    rig.load_gold_cache()
    it = rig.by_id[args.item]

    out = {"server": args.server, "item_id": args.item, "answer": it["answer"],
           "k": args.k, "cases": {}}

    cases = {}
    # 1) native tip path (production seam)
    p_tip = rig.payload_tip(args.item, "gold", args.k)
    cases["native_tip_gold"] = (p_tip, rig_mod.generate(args.server, p_tip))
    # 2) client-side hidden simulation (old A2 append arm)
    p_app = rig.payload_append(args.item, "gold", args.k)
    cases["hidden_append_gold"] = (p_app, rig_mod.generate(args.server, p_app))
    # 3) default prepend (no unit_position field)
    p_pre = rig.payload_prepend(args.item, "gold", args.k)
    cases["default_prepend_gold"] = (p_pre, rig_mod.generate(args.server, p_pre))
    # 4) explicit instruction_head
    p_head = rig.payload_prepend(args.item, "gold", args.k)
    p_head["unit_position"] = "instruction_head"
    cases["explicit_head_gold"] = (p_head, rig_mod.generate(args.server, p_head))
    # 5) no units under tip mode
    p_none = rig.payload_tip(args.item, "no_units", args.k)
    cases["native_tip_no_units"] = (p_none, rig_mod.generate(args.server, p_none))

    for name, (payload, resp) in cases.items():
        row = {
            "payload_keys": sorted(k for k in payload.keys()
                                   if k in ("content", "hidden", "context_units",
                                            "unit_position")),
            "unit_position": resp.get("unit_position"),
            "context_units_used": resp.get("context_units_used"),
            "context_units_skipped": resp.get("context_units_skipped"),
            "unit_tip_repeated": resp.get("unit_tip_repeated"),
            "text": resp.get("text"),
            "correct": rig_mod.is_correct(resp.get("text", ""), it["answer"]),
        }
        out["cases"][name] = row
        print(f"{name:24s} pos={row['unit_position']!s:16s} used={row['context_units_used']}"
              f" skipped={row['context_units_skipped']} tip_rep={row['unit_tip_repeated']}"
              f" text={row['text']!r} correct={row['correct']}")

    tip_txt = out["cases"]["native_tip_gold"]["text"]
    app_txt = out["cases"]["hidden_append_gold"]["text"]
    out["tip_equals_hidden_append"] = (tip_txt == app_txt)
    print(f"tip_equals_hidden_append={out['tip_equals_hidden_append']}")

    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(out, indent=1), encoding="utf-8")
        print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
