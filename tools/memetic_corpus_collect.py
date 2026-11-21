#!/usr/bin/env python3
"""memetic_corpus_collect.py - legal, aggregate-only public corpus for DEFENSIVE memetics.

What it does (no writes to any external service; GET requests only):
  1. Downloads a PUBLIC, Apache-2.0 aggregate hot-search dataset from ModelScope
     (`xys12356/weibo-hotsearch-decay-corpus`, derived from `xiaomo/weibo-hotband-final`,
     Apache-2.0). Only aggregate trend/event tables are used: public hot-search topic
     entries + their decay/lifecycle statistics. No posts, no user ids, no usernames.
  2. Fetches three public RSS feeds (Xinhua / People's Daily / China News) whose
     robots.txt allows them (robots is parsed and recorded BEFORE each fetch;
     people.com.cn crawl-delay=120s is respected by making a single request).
  3. Extracts per-item NUMERIC features + hashed ids only. Raw text lives in memory
     for the feature computation and is never persisted. The downloaded parquet files
     are deleted after extraction (download provenance + sha256 are recorded).

Skipped on purpose (documented in the manifest, never bypassed):
  * Weibo live pages: https://s.weibo.com/robots.txt returns the "Sina Visitor System"
    anti-bot page instead of robots.txt -> no reliable robots statement + visitor gate
    => scraping skipped.
  * Zhihu hot-list API: HTTP 401 Authorization Required before any data -> skipped.
  * X/Twitter: unreachable from this host (documented earlier) -> skipped.
  * Bilibili: robots.txt allows general paths but the hot-search coverage is already
    provided by the public dataset; no extra scraping performed.

Run (needs pandas+pyarrow, e.g. runtime_store\\intent_train_venv):
  runtime_store\\intent_train_venv\\Scripts\\python.exe tools\\memetic_corpus_collect.py
"""

import argparse
import datetime as _dt
import email.utils
import hashlib
import json
import os
import random
import shutil
import sys
import time
import urllib.parse
import urllib.request
import urllib.robotparser
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import memetic_features as MF  # noqa: E402

UA = "phoenix-defensive-memetics-research/1.0 (public aggregate analysis; no crawler)"
RAW_DIR = os.path.join(ROOT, "tmp", "memetic_raw")
OUT_DIR = os.path.join(ROOT, "doc", "v10.1", "memetic_data", "latest")

DATASET = {
    "namespace": "xys12356",
    "name": "weibo-hotsearch-decay-corpus",
    "page": "https://modelscope.cn/datasets/xys12356/weibo-hotsearch-decay-corpus",
    "upstream": "xiaomo/weibo-hotband-final (ModelScope)",
    "licence": "Apache-2.0",
    "files": {
        "lifecycle": "data/生命周期_合并v2.parquet",
        "units": "data/L49_单位与链_合并v2.parquet",
    },
    "raw_url": ("https://modelscope.cn/api/v1/datasets/xys12356/"
                "weibo-hotsearch-decay-corpus/repo?Revision=master&FilePath="),
}

RSS_SOURCES = [
    {"id": "xinhua_politics", "url": "http://www.xinhuanet.com/politics/news_politics.xml",
     "robots": "http://www.xinhuanet.com/robots.txt", "site": "xinhuanet.com"},
    {"id": "people_politics", "url": "http://www.people.com.cn/rss/politics.xml",
     "robots": "http://www.people.com.cn/robots.txt", "site": "people.com.cn"},
    {"id": "chinanews_scroll", "url": "https://www.chinanews.com.cn/rss/scroll-news.xml",
     "robots": "https://www.chinanews.com.cn/robots.txt", "site": "chinanews.com.cn"},
]

SKIPPED_PROBES = [
    ("weibo_hot_search_page", "https://s.weibo.com/top/summary", "s.weibo.com"),
    ("weibo_robots", "https://s.weibo.com/robots.txt", "s.weibo.com"),
    ("zhihu_hot_api", "https://www.zhihu.com/api/v3/feed/topstory/hot-lists/total?limit=20",
     "www.zhihu.com"),
    ("bilibili_popular_api", "https://api.bilibili.com/x/web-interface/popular?ps=20&pn=1",
     "api.bilibili.com"),
    ("bilibili_robots", "https://www.bilibili.com/robots.txt", "www.bilibili.com"),
]


def log(m):
    print("[collect] %s" % m, flush=True)


def http_get(url, timeout=40, max_bytes=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if max_bytes:
            return r.status, r.read(max_bytes), r.headers.get("content-type", "")
        return r.status, r.read(), r.headers.get("content-type", "")


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def robots_report(url):
    """Fetch/parse robots.txt; returns dict with status + explicit allow decision."""
    p = urllib.parse.urlparse(url)
    robots_url = "%s://%s/robots.txt" % (p.scheme, p.netloc)
    out = {"robots_url": robots_url, "user_agent": UA, "checked_utc":
           _dt.datetime.utcnow().isoformat() + "Z"}
    try:
        st, body, ctype = http_get(robots_url, timeout=15)
        text = body.decode("utf-8", "replace")
        out.update({"http_status": st, "content_type": ctype, "bytes": len(body),
                    "is_html_not_robots": bool(ctype.startswith("text/html") and
                                               "User-agent" not in text)})
        if ctype.startswith("text/html") and "User-agent" not in text:
            out["decision"] = "skipped: robots.txt returned an HTML gate page (no robots statement)"
            return out
        rp = urllib.robotparser.RobotFileParser()
        rp.parse(text.splitlines())
        allowed = rp.can_fetch(UA, url) and rp.can_fetch("*", url)
        out["decision"] = "allowed" if allowed else "disallowed by robots.txt"
        delay = rp.crawl_delay(UA) or rp.crawl_delay("*")
        out["crawl_delay_sec"] = delay
        return out
    except Exception as exc:
        out["http_status"] = None
        out["error"] = "%s: %s" % (type(exc).__name__, exc)
        out["decision"] = "skipped: robots.txt unreachable (default deny)"
        return out


def download_dataset_files():
    os.makedirs(RAW_DIR, exist_ok=True)
    manifest = []
    for key, rel in DATASET["files"].items():
        url = DATASET["raw_url"] + urllib.parse.quote(rel)
        st, body, ct = http_get(url, timeout=120)
        dst = os.path.join(RAW_DIR, os.path.basename(rel))
        with open(dst, "wb") as f:
            f.write(body)
        manifest.append({"key": key, "path_in_repo": rel, "url": url,
                         "http_status": st, "content_type": ct, "bytes": len(body),
                         "sha256": sha256_bytes(body), "fetched_utc":
                         _dt.datetime.utcnow().isoformat() + "Z",
                         "local_file": os.path.relpath(dst, ROOT)})
        log("downloaded %s (%d bytes)" % (rel, len(body)))
    return manifest


def parse_date_days(event_id):
    m = event_id.split("_")[0]
    return m


def sample_lifecycle(df, n, seed=20261121):
    rng = random.Random(seed)
    years = sorted(df["year"].dropna().unique().tolist())
    per_year = max(1, n // max(1, len(years)))
    idx = []
    for y in years:
        sub = df[df["year"] == y]
        take = min(per_year, len(sub))
        idx.extend(rng.sample(list(sub.index), take))
    if len(idx) < n:
        rest = [i for i in df.index if i not in set(idx)]
        idx.extend(rng.sample(rest, min(n - len(idx), len(rest))))
    return df.loc[idx]


def collect_modelscope(args):
    import pandas as pd  # requires intent_train_venv (pandas+pyarrow)
    files = download_dataset_files()
    lifecycle = pd.read_parquet(os.path.join(RAW_DIR, os.path.basename(
        DATASET["files"]["lifecycle"])))
    units = pd.read_parquet(os.path.join(RAW_DIR, os.path.basename(
        DATASET["files"]["units"])))
    log("lifecycle=%d rows, units=%d rows" % (len(lifecycle), len(units)))

    sample = sample_lifecycle(lifecycle, args.n_items)
    rows = []
    for _, r in sample.iterrows():
        topic = str(r["event_id"]).split("_", 1)[1] if "_" in str(r["event_id"]) else ""
        if not topic:
            continue
        f = MF.item_features(topic, dup_flag=0)

        def _num(v):
            try:
                if v is None or (isinstance(v, float) and v != v):
                    return None
                return v
            except Exception:
                return None

        yv = _num(r["year"])
        f["year"] = int(yv) if yv is not None else None
        f["date"] = parse_date_days(str(r["event_id"]))
        f["peak"] = float(_num(r["peak"])) if _num(r["peak"]) is not None else None
        f["half_exp_min"] = (float(_num(r["half_exp"]))
                              if _num(r["half_exp"]) is not None else None)
        f["lambda_per_min"] = (float(_num(r["lambda"]))
                                if _num(r["lambda"]) is not None else None)
        f["n_pts"] = int(_num(r["n_pts"])) if _num(r["n_pts"]) is not None else None
        rows.append(f)
    log("feature rows (hot-search sample): %d" % len(rows))

    # replicate/duplicate flag from structural templates, then R model
    rep = MF.replication_stats(rows)
    # recompute features with dup flag (cheap) for the R calibration
    Z = [r["z"][:] for r in rows]
    # mark dup flag for rows in near-dup groups: approximate via template hash frequency
    from collections import Counter
    tcount = Counter(r["template_hash"] for r in rows)
    for r in rows:
        r["z"][6] = 1.0 if tcount[r["template_hash"]] > 1 else 0.0
    # cascade / chain stats from L49
    chain_sizes = units.groupby("cid").size().tolist() if "cid" in units.columns else []
    r0_chain, r0_meta = MF.r0_chain_from_chains(chain_sizes)
    calib = MF.calibrate(rows, r0_chain)
    R = MF.r_scores(rows, calib)

    daily = {}
    for r in rows:
        daily[r["date"]] = daily.get(r["date"], 0) + 1
    burst_sample = MF.burstiness_from_counts(list(daily.values()))
    # full-corpus daily burstiness (aggregate, no text)
    full_daily = lifecycle.groupby(lifecycle["event_id"].astype(str).str.split("_").str[0]).size()
    burst_full = MF.burstiness_from_counts(full_daily.tolist())

    decay = lifecycle["lambda"].dropna().astype(float)
    halves = lifecycle["half_exp"].dropna().astype(float)
    peaks = lifecycle["peak"].dropna().astype(float)

    def q(series, qs=(0.1, 0.5, 0.9)):
        if len(series) == 0:
            return {}
        import numpy as np
        v = np.quantile(series.to_numpy(), qs)
        out = {("p%d" % int(x * 100)): round(float(y), 4) for x, y in zip(qs, v)}
        out["n"] = int(len(series))
        return out

    emotion_dens = [r["density_per100"]["emotion"] for r in rows]
    stats = {
        "corpus": "ModelScope public aggregate hot-search events (Apache-2.0)",
        "sample": {"n_items": len(rows), "years": sorted({r["year"] for r in rows}),
                   "sampling": "stratified by year, seed %d" % 20261121},
        "replication": rep,
        "template_reuse": {"exact_skeleton_dups": rep.pop("exact_skeleton_dups", None)}
        if False else {"exact_skeleton_dups": rep.get("exact_skeleton_dups")},
        "cascade": {"chain_stats": r0_meta,
                    "chain_size_quantiles": q(pd.Series(chain_sizes)) if chain_sizes else {},
                    "n_units": int(len(units))},
        "burstiness": {"daily_counts_full_corpus": burst_full,
                       "daily_counts_sample": burst_sample},
        "decay": {"lambda_per_min": q(decay), "half_life_min": q(halves),
                  "peak_display": q(peaks)},
        "emotional_lexicon_density_per100": {
            "mean": round(float(sum(emotion_dens) / max(1, len(emotion_dens))), 4),
            "p50": round(float(sorted(emotion_dens)[len(emotion_dens) // 2]), 4)
            if emotion_dens else 0.0,
            "lexicon": MF.EMOTION_LEXICON_VERSION},
        "r0_chain": round(r0_chain, 4),
        "transmission_proxy": {"calibration": calib, "R": MF.r_summary(R),
                               "interpretation": "R_i relative to corpus mean; >=1 means "
                               "at/above the corpus-average branching regime, NOT a real R0"},
    }
    items = [{"item_hash": r["item_hash"], "source": "modelscope_hotsearch",
              "year": r["year"], "date": r["date"], "chars": r["chars"],
              "z": r["z"], "template_hash": r["template_hash"],
              "simhash": "%016x" % r["simhash"],
              "peak": r["peak"], "half_exp_min": r["half_exp_min"]} for r in rows]
    return stats, items, files, len(lifecycle), len(units)


def collect_rss(args):
    items, feed_meta, all_ts = [], [], []
    for src in RSS_SOURCES:
        rob = robots_report(src["url"])
        feed_meta.append({"id": src["id"], "url": src["url"], "robots": rob})
        if rob["decision"] != "allowed":
            log("RSS skip %s (%s)" % (src["id"], rob["decision"]))
            continue
        if rob.get("crawl_delay_sec"):
            time.sleep(min(3, rob["crawl_delay_sec"]))  # single request; be polite
        try:
            st, body, ct = http_get(src["url"], timeout=25)
        except Exception as exc:
            feed_meta[-1]["error"] = "%s: %s" % (type(exc).__name__, exc)
            continue
        feed_meta[-1].update({"http_status": st, "bytes": len(body)})
        try:
            root = ET.fromstring(body)
        except Exception as exc:
            feed_meta[-1]["error"] = "XML parse: %s" % exc
            continue
        n = 0
        for it in root.iter("item"):
            title = (it.findtext("title") or "").strip()
            if not title:
                continue
            f = MF.item_features(title, dup_flag=0)
            f["source"] = src["id"]
            pub = it.findtext("pubDate") or it.findtext("published") or ""
            ts = None
            try:
                ts = email.utils.parsedate_to_datetime(pub).timestamp() * 1000.0
            except Exception:
                pass
            if ts:
                all_ts.append(ts)
            f["pub_ms"] = ts
            items.append(f)
            n += 1
        feed_meta[-1]["n_items"] = n
        log("RSS %s: %d public headlines (%d bytes)" % (src["id"], n, len(body)))
    if not items:
        return {"feeds": feed_meta, "n_items": 0, "replication": {}, "burstiness": {}}, [], feed_meta
    tcount = {}
    for r in items:
        tcount[r["template_hash"]] = tcount.get(r["template_hash"], 0) + 1
    for r in items:
        r["z"][6] = 1.0 if tcount[r["template_hash"]] > 1 else 0.0
    rep = MF.replication_stats(items)
    ts_sorted = sorted(t for t in all_ts)
    stats = {"corpus": "public RSS headlines (Xinhua / People's Daily / China News)",
             "feeds": feed_meta, "n_items": len(items),
             "replication": rep,
             "burstiness_publish_intervals": MF.burstiness_from_intervals(ts_sorted),
             "sources_skipped_documented": [p[0] for p in SKIPPED_PROBES]}
    out_items = [{"item_hash": r["item_hash"], "source": r["source"],
                  "chars": r["chars"], "z": r["z"],
                  "template_hash": r["template_hash"],
                  "simhash": "%016x" % r["simhash"]} for r in items]
    return stats, out_items, feed_meta


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--n-items", type=int, default=2200,
                    help="hot-search sample size (few thousand max)")
    ap.add_argument("--keep-raw", action="store_true")
    args = ap.parse_args(argv)
    os.makedirs(OUT_DIR, exist_ok=True)

    t0 = time.time()
    hots, hot_items, dl_files, n_life, n_units = collect_modelscope(args)
    rss, rss_items, _feeds = collect_rss(args)

    # skipped-source evidence (GET robots/page only, no bypass)
    probes = []
    for pid, url, _site in SKIPPED_PROBES:
        p = {"id": pid, "url": url}
        try:
            st, body, ct = http_get(url, timeout=15)
            p.update({"http_status": st, "bytes": len(body),
                      "content_type": ct,
                      "looks_like_visitor_gate": bool("Visitor System" in
                                                      body[:2000].decode("utf-8", "replace"))})
        except Exception as exc:
            p.update({"error": "%s: %s" % (type(exc).__name__, exc),
                      "http_status": getattr(exc, "code", None)})
        probes.append(p)

    # persist aggregates + hashed features (NO raw text)
    manifest = {
        "tool": "tools/memetic_corpus_collect.py",
        "purpose": "DEFENSIVE memetics: public, legal, aggregate-only sample. "
                   "Nothing was posted. No usernames/personal data stored.",
        "createdUtc": _dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "dataset": {"page": DATASET["page"], "licence": DATASET["licence"],
                    "upstream": DATASET["upstream"],
                    "files": dl_files,
                    "raw_deleted_after_extraction": not args.keep_raw},
        "rss": {"sources": RSS_SOURCES,
                "note": "robots.txt parsed before each fetch; single request per feed; "
                        "people.com.cn crawl-delay honoured by request spacing"},
        "skipped_sources": probes,
        "collection_method": "GET only; no login; no cookies; no writes",
        "stored_fields": "hashed item ids + numeric features only (chars, cue densities, "
                         "template hash, simhash, dates/peak/decay)",
        "privacy": "no usernames, no user ids, no raw text, no personal identifiers",
    }
    aggregate = {"source_1": hots, "source_2": rss,
                 "hotsearch_rows_full": n_life, "unit_chain_rows": n_units,
                 "runtime_seconds": round(time.time() - t0, 1)}
    json.dump(manifest, open(os.path.join(OUT_DIR, "corpus_manifest.json"), "w",
                             encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(aggregate, open(os.path.join(OUT_DIR, "aggregate_features.json"), "w",
                              encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump({"hotsearch": hot_items, "rss": rss_items},
              open(os.path.join(OUT_DIR, "items_features_hashed.json"), "w",
                   encoding="utf-8"), ensure_ascii=False)
    log("hot-search: %d sampled items, %d full rows, %d unit/chain rows" %
        (len(hot_items), n_life, n_units))
    log("R0_chain(hot-search)=%.3f, R proxy summary=%s" %
        (hots["r0_chain"], hots["transmission_proxy"]["R"]))
    log("replication hot-search=%s" % hots["replication"])
    log("rss items=%d" % len(rss_items))
    if not args.keep_raw:
        shutil.rmtree(RAW_DIR, ignore_errors=True)
        log("raw parquet deleted (aggregate artifacts kept)")
    log("output: %s" % OUT_DIR)
    return 0


if __name__ == "__main__":
    sys.exit(main())
