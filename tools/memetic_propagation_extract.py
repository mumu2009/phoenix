#!/usr/bin/env python3
"""memetic_propagation_extract.py - turn the ModelScope `data-factory` daily
hot-list snapshots into a tidy per-item panel + propagation series.

OFFLINE-ONLY ANALYSIS TOOL.  CPU.  No network at run time (the clone is done
beforehand by hand), no production code touched, no git commit.

Input : doc/v10.1/memetic_data/raw/modelscope_datafactory/
          datafactory/run_<YYYYMMDD_HHMMSS>/{douyin_hot,modelscope_datasets,
                                            fanqie_rank,zhihu_hot}_*.csv
          datafactory/health.json
Output: doc/v10.1/memetic_data/propagation/
          panel.parquet      one row per (snapshot, board, item)
          items.parquet      one row per (board, item) with series summaries
          extract_manifest.json  file hashes, row counts, coverage

Board semantics (read from the raw CSVs, not assumed):
  douyin_hot          hot_value   = platform heat score for THAT snapshot
                                     (a stock, not a cumulative counter)
  modelscope_datasets downloads   = cumulative download counter
                      likes       = cumulative like counter
  fanqie_rank         read_count  = cumulative read counter
                      collect_count = cumulative collect counter
  zhihu_hot           vote_up     = cumulative upvote counter
                      answer_count = cumulative answer counter
"""
import glob
import hashlib
import json
import os
import re
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "doc", "v10.1", "memetic_data", "raw",
                   "modelscope_datafactory", "datafactory")
OUT = os.path.join(ROOT, "doc", "v10.1", "memetic_data", "propagation")


def log(m):
    print("[prop-extract] %s" % m, flush=True)


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def run_dirs():
    out = []
    for d in sorted(glob.glob(os.path.join(RAW, "run_*"))):
        m = re.search(r"run_(\d{8})_(\d{6})$", d)
        if not m:
            continue
        ts = pd.Timestamp("%s %s" % (m.group(1), m.group(2)))
        out.append((ts, d))
    return out


def find_one(d, stem):
    g = glob.glob(os.path.join(d, stem + "_*.csv"))
    return g[0] if g else None


def read_csv_any(p):
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return pd.read_csv(p, encoding=enc)
        except UnicodeDecodeError:
            continue
    return pd.read_csv(p, encoding="utf-8", errors="replace")


# ---------------------------------------------------------------------------
# per-board normalisation
# ---------------------------------------------------------------------------
def norm_douyin(df, ts):
    df = df.copy()
    df.columns = [c.strip().lower() for c in df.columns]
    out = pd.DataFrame({
        "snapshot": ts,
        "board": "douyin_hot",
        "item_id": df["group_id"].astype(str),
        "text": df["word"].astype(str).str.strip(),
        "rank": pd.to_numeric(df["position"], errors="coerce"),
        "primary": pd.to_numeric(df["hot_value"], errors="coerce"),
        "secondary": np.nan,
        "meta": df["tag"].fillna("").astype(str),
        "meta2": "",
    })
    return out


def norm_modelscope(df, ts):
    df = df.copy()
    df.columns = [c.strip().lower() for c in df.columns]
    out = pd.DataFrame({
        "snapshot": ts,
        "board": "modelscope_datasets",
        "item_id": df["name"].astype(str).str.strip(),
        "text": df["name"].astype(str).str.strip(),
        "rank": np.nan,
        "primary": pd.to_numeric(df["downloads"], errors="coerce"),
        "secondary": pd.to_numeric(df["likes"], errors="coerce"),
        "meta": df.get("tags", pd.Series([""] * len(df))).fillna("").astype(str),
        "meta2": "",
    })
    return out


def norm_fanqie(df, ts):
    df = df.copy()
    df.columns = [c.strip().lower() for c in df.columns]
    col = lambda c: df[c] if c in df.columns else pd.Series([np.nan] * len(df))
    out = pd.DataFrame({
        "snapshot": ts,
        "board": "fanqie_rank",
        "item_id": df["book_id"].astype(str),
        "text": df["bookname"].astype(str).str.strip(),
        "rank": np.nan,
        "primary": pd.to_numeric(col("read_count"), errors="coerce"),
        "secondary": pd.to_numeric(col("collect_count"), errors="coerce"),
        "meta": col("category").fillna("").astype(str),
        "meta2": (df["author"].astype(str).fillna("") if "author" in df.columns
                  else pd.Series([""] * len(df))),
    })
    return out


def norm_zhihu(df, ts):
    df = df.copy()
    df.columns = [c.strip().lower() for c in df.columns]
    m = df["url"].astype(str).str.extract(r"/question/(\d+)")
    item_id = m[0].fillna(df["title"].astype(str))
    out = pd.DataFrame({
        "snapshot": ts,
        "board": "zhihu_hot",
        "item_id": item_id.astype(str),
        "text": df["title"].astype(str).str.strip(),
        "rank": pd.to_numeric(df["rank"], errors="coerce"),
        "primary": pd.to_numeric(df["vote_up"], errors="coerce"),
        "secondary": pd.to_numeric(df["answer_count"], errors="coerce"),
        "meta": "",
        "meta2": "",
    })
    return out


NORM = {"douyin_hot": norm_douyin, "modelscope_datasets": norm_modelscope,
        "fanqie_rank": norm_fanqie, "zhihu_hot": norm_zhihu}


def main():
    os.makedirs(OUT, exist_ok=True)
    rds = run_dirs()
    log("runs found: %d  (%s .. %s)" % (len(rds), rds[0][0], rds[-1][0]))

    frames, file_meta, health = [], [], {}
    for ts, d in rds:
        for board, fn in NORM.items():
            p = find_one(d, board)
            if p is None:
                continue
            try:
                df = read_csv_any(p)
            except Exception as e:  # noqa: BLE001 - record, do not hide
                log("READ FAIL %s: %s" % (p, e))
                continue
            if len(df) == 0:
                continue
            try:
                n = fn(df, ts)
            except Exception as e:  # noqa: BLE001
                log("NORM FAIL %s: %s" % (p, e))
                continue
            n["src_file"] = os.path.basename(p)
            frames.append(n)
            file_meta.append({"file": os.path.relpath(p, ROOT),
                              "sha256": sha256_file(p), "rows": int(len(n)),
                              "snapshot": str(ts), "board": board})

    panel = pd.concat(frames, ignore_index=True)
    # A day can have two runs (a retry).  Keep ONE snapshot per (board, date):
    # the one with the most rows, then the latest timestamp.  Documented in the
    # pre-registration; keeps the panel at daily resolution.
    panel["date"] = panel["snapshot"].dt.normalize()
    cnt = (panel.groupby(["board", "date"])["snapshot"]
                .transform("max").notna())
    keep = (panel.groupby(["board", "date"])["snapshot"]
                 .transform(lambda s: s == s.max()))
    panel_multi = panel[~keep].copy()
    panel = panel[keep].copy()
    log("dropped %d rows from same-day duplicate runs" % len(panel_multi))
    # The dropped runs are the ONLY sub-daily observations in this source
    # (a retry roughly 5.5-7.2 h after the 08:30 run).  Keep them in a separate
    # table so the 6-7 h growth rate can be measured where it exists at all.
    if len(panel_multi):
        panel_multi.to_parquet(os.path.join(OUT, "panel_subday.parquet"),
                               index=False)
        log("subday rows kept: %d" % len(panel_multi))
        # What the 6-7 h interval actually looks like: the between-run log change
        # for items observed in BOTH runs of the same day.
        sd = pd.concat([panel_multi, panel], ignore_index=True)
        sd = sd[sd.duplicated(["board", "date"], keep=False)].copy()
        rows = []
        for (b, d), g in sd.groupby(["board", "date"]):
            runs = sorted(g["snapshot"].unique())
            if len(runs) < 2:
                continue
            first, last = runs[0], runs[-1]
            a = g[g["snapshot"] == first].set_index("item_id")["primary"]
            z = g[g["snapshot"] == last].set_index("item_id")["primary"]
            common = a.index.intersection(z.index)
            hrs = (last - first).total_seconds() / 3600.0
            for iid in common:
                if a[iid] > 0 and z[iid] > 0:
                    rows.append({"board": b, "date": str(d.date()),
                                 "hours": hrs, "item_id": iid,
                                 "log_change_per_day":
                                     float(np.log(z[iid] / a[iid]) / (hrs / 24.0)),
                                 "log_change_raw": float(np.log(z[iid] / a[iid]))})
        sdf = pd.DataFrame(rows)
        if len(sdf):
            sdf.to_parquet(os.path.join(OUT, "subday_pairs.parquet"), index=False)
            log("subday pairs: %d over %d days, median gap %.2f h, median "
                "log-change/day %.4f"
                % (len(sdf), sdf["date"].nunique(), sdf["hours"].median(),
                   sdf["log_change_per_day"].median()))

    # dedupe within snapshot (same item listed twice, e.g. two fanqie categories)
    before = len(panel)
    agg = {"text": "first", "rank": "min", "primary": "max",
           "secondary": "max", "meta": "first", "meta2": "first",
           "src_file": "first"}
    panel = (panel.sort_values(["board", "date", "primary"],
                              ascending=[True, True, False])
                  .groupby(["board", "date", "item_id"], as_index=False)
                  .agg(agg))
    log("dedupe within snapshot: %d -> %d rows" % (before, len(panel)))

    panel = panel.sort_values(["board", "item_id", "date"]).reset_index(drop=True)
    panel.to_parquet(os.path.join(OUT, "panel.parquet"), index=False)

    # ------------------------- series summaries -------------------------
    log("panel rows=%d  items=%d" % (
        len(panel), panel.groupby(["board", "item_id"]).ngroups))
    rows = []
    for (board, iid), g in panel.groupby(["board", "item_id"], sort=False):
        g = g.sort_values("date")
        v = g["primary"].to_numpy(dtype=float)
        v2 = g["secondary"].to_numpy(dtype=float)
        d = g["date"].to_numpy()
        n = len(g)
        # per-step day gaps and deltas
        gaps = np.diff(d).astype("timedelta64[s]").astype(float) / 86400.0
        dv = np.diff(v)
        dv2 = np.diff(v2)
        rows.append({
            "board": board, "item_id": iid,
            "text": g["text"].iloc[0],
            "meta": g["meta"].iloc[0], "meta2": g["meta2"].iloc[0],
            "first_date": g["date"].iloc[0],
            "last_date": g["date"].iloc[-1],
            "n_obs": n,
            "rank_first": g["rank"].iloc[0],
            "rank_last": g["rank"].iloc[-1],
            "rank_best": g["rank"].min(),
            "v_first": v[0], "v_last": v[-1],
            "v_max": np.nanmax(v) if n else np.nan,
            "v2_first": v2[0], "v2_last": v2[-1],
            "dv1": dv[0] if n > 1 else np.nan,
            "dv2": dv[1] if n > 2 else np.nan,
            "gap1": gaps[0] if n > 1 else np.nan,
            "gap2": gaps[1] if n > 2 else np.nan,
            "dv1_sec": dv2[0] if n > 1 else np.nan,
            "dv_total": (v[-1] - v[0]) if n > 1 else np.nan,
            "span_days": float((d[-1] - d[0]) / np.timedelta64(1, "D")),
        })
    items = pd.DataFrame(rows)
    items.to_parquet(os.path.join(OUT, "items.parquet"), index=False)

    # ------------------------- coverage report -------------------------
    cov = {}
    for b, g in panel.groupby("board"):
        gg = items[items["board"] == b]
        cov[b] = {
            "rows": int(len(g)),
            "items": int(len(gg)),
            "days": int(g["date"].nunique()),
            "first_day": str(g["date"].min().date()),
            "last_day": str(g["date"].max().date()),
            "items_with_2plus_obs": int((gg["n_obs"] >= 2).sum()),
            "items_with_3plus_obs": int((gg["n_obs"] >= 3).sum()),
            "obs_hist": {str(k): int(v) for k, v in
                         gg["n_obs"].value_counts().sort_index().items()},
            "text_len_chars_median": float(gg["text"].str.len().median()),
        }
    days = sorted({str(t.date()) for t, _ in rds})
    man = {
        "generated_by": "tools/memetic_propagation_extract.py",
        "source_repo": "modelscope:zuiqingfeng6/data-factory",
        "source_license": "Apache-2.0",
        "source_head_commit": None,
        "n_runs_dirs": len(rds),
        "n_snapshot_days": len(days),
        "snapshot_days": days,
        "day_gaps_over_1": [{"from": a, "to": b} for a, b in
                            zip(days[:-1], days[1:])
                            if (pd.Timestamp(b) - pd.Timestamp(a)).days > 1],
        "panel_rows": int(len(panel)),
        "items": int(len(items)),
        "coverage": cov,
        "files": file_meta,
        "no_series_note": ("daily snapshots only: NO sub-daily (6h) points exist "
                           "in this source"),
    }
    with open(os.path.join(OUT, "extract_manifest.json"), "w",
              encoding="utf-8") as f:
        json.dump(man, f, ensure_ascii=False, indent=1)
    log(json.dumps(cov, ensure_ascii=False, indent=1))
    log("wrote %s" % OUT)


if __name__ == "__main__":
    sys.exit(main())
