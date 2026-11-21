#!/usr/bin/env python3
"""Read-only probe for runtime_store/emotion_states.db (v10.1 A5 evidence).

Answers, without writing to the DB (opened `mode=ro`):
  * does the file exist / how big is it / when was it last written?
  * which tables exist, their full schema, indices and row counts?
  * is there an append-only history table (A5) and how wide is it?
  * per-session breadth: distinct sessions, sessions with >=5 turns,
    rows/session, time span, and whether any PAD dimension is constant.
  * the storage stats sidecar written by SQLiteEmotionStorage
    (<db>.stats.json): lock_errors / busy_retries / WAL state.

A5 schema expected: emotion_states (legacy snapshot) + emotion_history
(append-only: id, session_id, ts_ms, turn_number, PAD, trust/joy/fear/anger/
surprise, intensity, stability, baseline PAD, pressure, source, mission_id).

For a live writer the WAL DB may not be openable read-only; pass --copy to
read a temporary copy of db/-wal/-shm instead (never modifies the source).

Usage:
    python tools/emotion_db_probe.py [--db runtime_store/emotion_states.db]
                                     [--json build/tmp/emotion_db_probe.json]
                                     [--copy]

Never writes to the DB; only writes the optional JSON report.
"""
import argparse
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time

DEFAULT_DB = os.path.join("runtime_store", "emotion_states.db")

HISTORY_COLUMNS = [
    "id", "session_id", "ts_ms", "turn_number", "valence", "arousal",
    "dominance", "trust", "joy", "fear", "anger", "surprise", "intensity",
    "stability", "baseline_valence", "baseline_arousal", "baseline_dominance",
    "pressure", "source", "mission_id", "schema_version",
]


def _open_ro(db_path, copy):
    uri = "file:%s?mode=ro" % db_path.replace("\\", "/")
    try:
        return sqlite3.connect(uri, uri=True), None
    except sqlite3.Error as exc:
        if not copy:
            raise
        # Live WAL writer: read a throw-away copy (source is never modified).
        tmpdir = tempfile.mkdtemp(prefix="emotion_probe_")
        dst = os.path.join(tmpdir, "emotion_states.db")
        for suffix in ("", "-wal", "-shm"):
            src = db_path + suffix
            if os.path.exists(src):
                shutil.copy2(src, dst + suffix)
        return sqlite3.connect("file:%s?mode=ro" % dst.replace("\\", "/"),
                               uri=True), tmpdir


def _stats_sidecar(db_path):
    path = db_path + ".stats.json"
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError) as exc:
        return {"error": str(exc)}


def _history_summary(con, table):
    out = {}
    cols = [r[1] for r in con.execute('PRAGMA table_info("%s")' % table)]
    out["columns"] = cols
    out["has_a5_columns"] = [c for c in HISTORY_COLUMNS if c in cols]
    out["missing_a5_columns"] = [c for c in HISTORY_COLUMNS if c not in cols]
    out["schema_version_1"] = "schema_version" in cols
    out["rows"] = con.execute('SELECT COUNT(*) FROM "%s"' % table).fetchone()[0]
    try:
        q = ('SELECT COUNT(DISTINCT session_id), MIN(ts_ms), MAX(ts_ms) '
             'FROM "%s"' % table)
        sessions, tmin, tmax = con.execute(q).fetchone()
        out["sessions"] = sessions
        out["span_ms"] = (tmax - tmin) if (tmin is not None and tmax is not None) else 0
    except sqlite3.Error as exc:
        out["session_error"] = str(exc)
    try:
        q = ('SELECT COUNT(*) FROM (SELECT session_id FROM "%s" '
             'GROUP BY session_id HAVING COUNT(*) >= 5)' % table)
        out["sessions_ge5_turns"] = con.execute(q).fetchone()[0]
    except sqlite3.Error as exc:
        out["turns5_error"] = str(exc)
    # Is at least one trajectory dimension non-constant? (A5 data gate)
    for dim in ("valence", "arousal", "dominance"):
        if dim not in cols:
            continue
        try:
            q = ('SELECT MAX(v) - MIN(v) FROM (SELECT %s AS v FROM "%s")' % (dim, table))
            spread = con.execute(q).fetchone()[0]
            out["spread_" + dim] = spread
        except sqlite3.Error:
            pass
    try:
        q = ('SELECT COUNT(*) FROM "%s" WHERE source IS NOT NULL AND source != ""' % table)
        out["rows_with_source"] = con.execute(q).fetchone()[0]
    except sqlite3.Error:
        pass
    return out


def probe(db_path, copy=False):
    out = {"db": os.path.abspath(db_path), "exists": os.path.isfile(db_path)}
    if not out["exists"]:
        out["verdict"] = "MISSING"
        return out
    st = os.stat(db_path)
    out["bytes"] = st.st_size
    out["mtime_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(st.st_mtime))
    out["age_days"] = round((time.time() - st.st_mtime) / 86400.0, 2)
    out["stats_sidecar"] = _stats_sidecar(db_path)
    tmpdir = None
    try:
        con, tmpdir = _open_ro(db_path, copy)
    except sqlite3.Error as exc:                      # pragma: no cover
        out["error"] = "open: %s" % exc
        out["verdict"] = "UNOPENABLE"
        return out
    if tmpdir:
        out["read_from_copy"] = True
    try:
        rows = con.execute(
            "select name, type, sql from sqlite_master order by name").fetchall()
        out["objects"] = [{"name": n, "type": t, "sql": s} for n, t, s in rows]
        tables = [n for n, t, _ in rows if t == "table"]
        out["tables"] = tables
        out["indices"] = [n for n, t, _ in rows if t == "index"]
        counts = {}
        columns = {}
        for t in tables:
            try:
                counts[t] = con.execute('select count(*) from "%s"' % t).fetchone()[0]
                columns[t] = [r[1] for r in con.execute('PRAGMA table_info("%s")' % t)]
            except sqlite3.Error as exc:              # pragma: no cover
                counts[t] = "error: %s" % exc
        out["row_counts"] = counts
        out["columns"] = columns
        hist = [t for t in tables
                if any(k in t.lower() for k in ("history", "log", "trajectory", "series"))]
        out["history_tables"] = hist
        out["history"] = _history_summary(con, hist[0]) if hist else None
        out["new_schema"] = bool(hist) and bool(
            (out["history"] or {}).get("schema_version_1"))
        total = sum(v for v in counts.values() if isinstance(v, int))
        out["total_rows"] = total
        hist_rows = (out["history"] or {}).get("rows", 0)
        if not hist:
            out["verdict"] = "EMPTY" if total == 0 else "SNAPSHOT-ONLY"
        elif hist_rows == 0:
            out["verdict"] = "EMPTY-HISTORY-SCHEMA" if total == 0 else "SNAPSHOT-ONLY"
        else:
            out["verdict"] = "HAS-HISTORY"
    finally:
        con.close()
        if tmpdir:
            shutil.rmtree(tmpdir, ignore_errors=True)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--json", default="")
    ap.add_argument("--copy", action="store_true",
                    help="read a temp copy when a live WAL writer blocks ro access")
    args = ap.parse_args(argv)
    rep = probe(args.db, args.copy)
    print(json.dumps(rep, indent=2, ensure_ascii=False))
    if args.json:
        os.makedirs(os.path.dirname(args.json) or ".", exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(rep, fh, indent=2, ensure_ascii=False)
        print("wrote %s" % args.json, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
