#!/usr/bin/env python3
"""Read-only probe for runtime_store/emotion_states.db (v10.1 backlog evidence).

Answers, without touching the live DB (opened `mode=ro`):
  * does the file exist / how big is it / when was it last written?
  * which tables exist (and their schema)?
  * how many rows does emotion_states hold?
  * is there any history-like table (append-only) at all?

Usage:
    python tools/emotion_db_probe.py [--db runtime_store/emotion_states.db]
                                     [--json build/tmp/emotion_db_probe.json]

Never writes to the DB; only writes the optional JSON report.
"""
import argparse
import json
import os
import sqlite3
import sys
import time

DEFAULT_DB = os.path.join("runtime_store", "emotion_states.db")


def probe(db_path):
    out = {"db": os.path.abspath(db_path), "exists": os.path.isfile(db_path)}
    if not out["exists"]:
        out["verdict"] = "MISSING"
        return out
    st = os.stat(db_path)
    out["bytes"] = st.st_size
    out["mtime_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(st.st_mtime))
    out["age_days"] = round((time.time() - st.st_mtime) / 86400.0, 2)
    try:
        con = sqlite3.connect("file:%s?mode=ro" % db_path.replace("\\", "/"), uri=True)
    except sqlite3.Error as exc:                      # pragma: no cover
        out["error"] = "open: %s" % exc
        out["verdict"] = "UNOPENABLE"
        return out
    try:
        rows = con.execute(
            "select name, type, sql from sqlite_master order by name").fetchall()
        out["objects"] = [{"name": n, "type": t, "sql": s} for n, t, s in rows]
        tables = [n for n, t, _ in rows if t == "table"]
        out["tables"] = tables
        counts = {}
        for t in tables:
            try:
                counts[t] = con.execute('select count(*) from "%s"' % t).fetchone()[0]
            except sqlite3.Error as exc:              # pragma: no cover
                counts[t] = "error: %s" % exc
        out["row_counts"] = counts
        hist = [t for t in tables
                if any(k in t.lower() for k in ("history", "log", "trajectory", "series"))]
        out["history_tables"] = hist
        total = sum(v for v in counts.values() if isinstance(v, int))
        out["total_rows"] = total
        out["verdict"] = ("EMPTY" if total == 0 else
                          "SNAPSHOT-ONLY" if not hist else "HAS-HISTORY")
    finally:
        con.close()
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--json", default="")
    args = ap.parse_args(argv)
    rep = probe(args.db)
    print(json.dumps(rep, indent=2, ensure_ascii=False))
    if args.json:
        os.makedirs(os.path.dirname(args.json) or ".", exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(rep, fh, indent=2, ensure_ascii=False)
        print("wrote %s" % args.json, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
