#!/usr/bin/env python3
"""memetic_corpus_collect.py - legal, aggregate-only public corpus (v2, multi-source).

DEFENSIVE memetics only. GET requests to public endpoints; no login, no cookies, no
writes to any external service; nothing is posted or scheduled anywhere.

Sources (>=3 legally distinct source TYPES, each with licence + robots/ToS recorded):
  1. modelscope_hotsearch  - public Apache-2.0 hot-search lifecycle dataset
                             (aggregate trend/decay tables; no posts, no user ids).
  2. rss_news              - public RSS headline feeds; robots.txt parsed and
                             recorded BEFORE every fetch, crawl-delay honoured.
  3. openalex_works        - OpenAlex scholarly metadata (CC0 1.0): title +
                             abstract + citation counts + per-year citation series.
  4. hackernews_stories    - Hacker News public read-only API (Algolia mirror of
                             the official public API): story titles + points.
  5. stackexchange_q       - Stack Exchange public API (CC BY-SA 4.0 content):
                             question titles + view/score counts.

Every item is reduced to: hashed id + numeric features + numeric outcome
(peak/decay/citations/score/views). Since v3 the collector ALSO keeps the raw
public text in a local provenance-stamped archive (`--keep-raw`, default ON):
`doc/v10.1/memetic_data/raw/<source>/<sha256>.jsonl.gz` + `raw/manifest.json`
(source, licence, url, fetched_utc, sha256, bytes). Raw is kept because public
endpoints rot and later analysis views (word graph / meme graph) need the actual
text; the archive is local, never uploaded, and contains no usernames. Pass
`--no-keep-raw` to suppress archiving (existing archives are never deleted).

Provenance (URL, licence, bytes, sha256, UTC time, robots/ToS status) also stays
in `corpus_manifest.json`; `--verify-raw` / `--restore-raw <path>` check or
re-materialise the archive.

Deliberately skipped (documented, never bypassed):
  * zh.wikipedia.org / en.wikipedia.org REST API: connection times out from this
    host (no response) -> unavailable, not bypassed.
  * huggingface.co: unreachable from this host (DNS/TCP fail); the mirror
    hf-mirror.com answers but no dataset was needed given the four sources above.
  * Weibo hot-search page (visitor gate, robots.txt not retrievable), Zhihu hot
    API (HTTP 401), X/Twitter (unreachable), GDELT DOC API (HTTP 429 rate gate).

Run:
  runtime_store\\intent_train_venv\\Scripts\\python.exe tools\\memetic_corpus_collect.py
  (that venv has pandas+pyarrow+numpy; --skip-modelscope avoids the parquet path)
  runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_corpus_collect.py --verify-raw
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

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import memetic_features as MF  # noqa: E402
import memetic_raw_archive as RA  # noqa: E402

UA = "phoenix-defensive-memetics-research/3.0 (public aggregate analysis; no crawler)"
RAW_DIR = os.path.join(ROOT, "tmp", "memetic_raw")
OUT_DIR = os.path.join(ROOT, "doc", "v10.1", "memetic_data", "latest")
OUTAGE = [{"source": "zh.wikipedia.org", "reason": "connection timeout"},
          {"source": "en.wikipedia.org", "reason": "connection timeout"},
          {"source": "huggingface.co", "reason": "unreachable"},
          {"source": "api.gdeltproject.org", "reason": "HTTP 429 rate gate"}]


def log(m):
    print("[collect] %s" % m, flush=True)


def utcnow():
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def http_get(url, timeout=60, max_bytes=None, headers=None):
    h = {"User-Agent": UA}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read(max_bytes) if max_bytes else r.read()
        return r.status, body, (r.headers.get("content-type") or "")


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def save_raw(name, body):
    os.makedirs(RAW_DIR, exist_ok=True)
    p = os.path.join(RAW_DIR, name)
    with open(p, "wb") as f:
        f.write(body)
    return p


def robots_report(url, timeout=20):
    """Fetch/parse robots.txt; returns dict with status + explicit allow decision."""
    p = urllib.parse.urlparse(url)
    robots_url = "%s://%s/robots.txt" % (p.scheme, p.netloc)
    out = {"robots_url": robots_url, "user_agent": UA, "checked_utc": utcnow()}
    try:
        st, body, ctype = http_get(robots_url, timeout=timeout)
        text = body.decode("utf-8", "replace")
        out.update({"http_status": st, "content_type": ctype, "bytes": len(body),
                    "is_html_not_robots": bool(ctype.startswith("text/html") and
                                               "User-agent" not in text)})
        if ctype.startswith("text/html") and "User-agent" not in text:
            out["decision"] = "skipped: robots.txt returned an HTML gate page"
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


# ---------------------------------------------------------------------------
# 1. ModelScope hot-search lifecycle dataset (Apache-2.0, aggregate tables)
# ---------------------------------------------------------------------------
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


def download_dataset_files():
    os.makedirs(RAW_DIR, exist_ok=True)
    files = []
    for key, rel in DATASET["files"].items():
        url = DATASET["raw_url"] + urllib.parse.quote(rel)
        st, body, ct = http_get(url, timeout=180)
        dst = os.path.join(RAW_DIR, os.path.basename(rel))
        with open(dst, "wb") as f:
            f.write(body)
        files.append({"key": key, "path_in_repo": rel, "url": url,
                      "http_status": st, "content_type": ct, "bytes": len(body),
                      "sha256": sha256_bytes(body), "fetched_utc": utcnow()})
        log("downloaded %s (%d bytes)" % (rel, len(body)))
    return files


def _num(v):
    try:
        if v is None:
            return None
        f = float(v)
        return None if f != f else f
    except Exception:
        return None


def collect_modelscope(n_items, seed=20261122):
    import pandas as pd
    files = download_dataset_files()
    lifecycle = pd.read_parquet(os.path.join(RAW_DIR, os.path.basename(
        DATASET["files"]["lifecycle"])))
    units = pd.read_parquet(os.path.join(RAW_DIR, os.path.basename(
        DATASET["files"]["units"])))
    log("lifecycle=%d rows, units=%d rows" % (len(lifecycle), len(units)))

    # event -> chain: units carry "date|topic"; chains are cid groups.
    chain_sizes = units.groupby("cid").size().to_dict()
    chain_acts = units.groupby("cid")["n_acts"].sum().to_dict()
    ev_chain = {}
    for u, cid in zip(units["unit"].astype(str), units["cid"].tolist()):
        key = u.replace("|", "_", 1)
        ev_chain[key] = (int(chain_sizes.get(cid, 1)),
                         int(chain_acts.get(cid, 0)))

    rng = random.Random(seed)
    years = sorted(lifecycle["year"].dropna().astype(str).unique().tolist())
    per_year = max(1, n_items // max(1, len(years)))
    idx = []
    for y in years:
        sub = lifecycle[lifecycle["year"].astype(str) == y]
        idx.extend(rng.sample(list(sub.index), min(per_year, len(sub))))
    if len(idx) < n_items:
        rest = [i for i in lifecycle.index if i not in set(idx)]
        idx.extend(rng.sample(rest, min(n_items - len(idx), len(rest))))

    rows, n_missing_topic = [], 0
    for _, r in lifecycle.loc[idx].iterrows():
        eid = str(r["event_id"])
        if "_" not in eid:
            n_missing_topic += 1
            continue
        date, topic = eid.split("_", 1)
        if not topic.strip():
            n_missing_topic += 1
            continue
        f = MF.item_features(topic, dup_flag=0)
        f["text"] = MF.normalize(topic)
        f["_fetched_utc"] = utcnow()
        f["url"] = DATASET["page"]
        csize, cacts = ev_chain.get(eid, (1, 0))
        f["source"] = "modelscope_hotsearch"
        f["date"] = date
        f["year"] = int(_num(r["year"])) if _num(r["year"]) is not None else None
        f["out_peak"] = _num(r["peak"])
        f["out_half_min"] = _num(r["half_exp"])
        f["out_lambda"] = _num(r["lambda"])
        f["out_r2"] = _num(r["r2_exp"])
        f["out_n_pts"] = _num(r["n_pts"])
        f["out_chain_size"] = int(csize)
        f["out_chain_followers"] = float(min(max(0, csize - 1), MF.R0_CHAIN_CAP))
        f["out_chain_acts"] = float(cacts)
        rows.append(f)
    log("hot-search feature rows: %d (%d skipped, no topic)" %
        (len(rows), n_missing_topic))

    fin = MF.finalize_corpus(rows)
    rep = fin["replication"]

    halves = np.array([r["out_half_min"] for r in rows if r["out_half_min"]],
                      dtype=float)
    surv_by_dt = {}
    for dt in (30.0, 60.0, 120.0):
        s = MF.survival_per_generation(halves, dt)
        surv_by_dt["%dmin" % int(dt)] = {
            "median": round(float(np.median(s)), 4),
            "mean": round(float(s.mean()), 4),
            "p75": round(float(np.quantile(s, 0.75)), 4),
            "p90": round(float(np.quantile(s, 0.90)), 4),
            "n": int(s.size)}
    daily = {}
    for r in rows:
        daily[r["date"]] = daily.get(r["date"], 0) + 1
    full_daily = lifecycle.groupby(
        lifecycle["event_id"].astype(str).str.split("_").str[0]).size()

    stats = {
        "id": "modelscope_hotsearch",
        "type": "aggregate social hot-search trend/decay tables",
        "licence": DATASET["licence"],
        "page": DATASET["page"],
        "n_items": len(rows),
        "rows_available": {"lifecycle": int(len(lifecycle)),
                           "unit_chain": int(len(units))},
        "years": sorted({r["year"] for r in rows if r["year"]}),
        "replication": rep,
        "burstiness_daily_sample": MF.burstiness_from_counts(list(daily.values())),
        "burstiness_daily_full_corpus": MF.burstiness_from_counts(
            full_daily.tolist()),
        "half_life_min": {
            "p10": round(float(np.quantile(halves, 0.1)), 1),
            "p50": round(float(np.median(halves)), 1),
            "p75": round(float(np.quantile(halves, 0.75)), 1),
            "p90": round(float(np.quantile(halves, 0.9)), 1),
            "n": int(halves.size)},
        "attention_survival_per_generation": surv_by_dt,
        "chain": {"n_units": int(len(units)), "n_chains": int(len(chain_sizes)),
                  "mean_followers": round(float(sum(
                      min(max(0, int(s) - 1), MF.R0_CHAIN_CAP)
                      for s in chain_sizes.values()) / max(1, len(chain_sizes))), 4)},
    }
    return stats, rows, files


# ---------------------------------------------------------------------------
# 2. Public RSS feeds (robots-checked)
# ---------------------------------------------------------------------------
RSS_SOURCES = [
    {"id": "xinhua_politics", "url": "http://www.xinhuanet.com/politics/news_politics.xml",
     "site": "xinhuanet.com"},
    {"id": "xinhua_world", "url": "https://www.xinhuanet.com/world/news_world.xml",
     "site": "xinhuanet.com"},
    {"id": "people_politics", "url": "http://www.people.com.cn/rss/politics.xml",
     "site": "people.com.cn"},
    {"id": "people_world", "url": "http://www.people.com.cn/rss/world.xml",
     "site": "people.com.cn"},
    {"id": "chinanews_scroll", "url": "https://www.chinanews.com.cn/rss/scroll-news.xml",
     "site": "chinanews.com.cn"},
    {"id": "chinanews_china", "url": "https://www.chinanews.com.cn/rss/china.xml",
     "site": "chinanews.com.cn"},
    {"id": "chinanews_society", "url": "https://www.chinanews.com.cn/rss/society.xml",
     "site": "chinanews.com.cn"},
    {"id": "chinanews_finance", "url": "https://www.chinanews.com.cn/rss/finance.xml",
     "site": "chinanews.com.cn"},
    {"id": "chinanews_world", "url": "https://www.chinanews.com.cn/rss/world.xml",
     "site": "chinanews.com.cn"},
    {"id": "chinanews_sports", "url": "https://www.chinanews.com.cn/rss/sports.xml",
     "site": "chinanews.com.cn"},
    {"id": "chinanews_edu", "url": "http://www.chinanews.com.cn/rss/edu.xml",
     "site": "chinanews.com.cn"},
    {"id": "solidot", "url": "https://www.solidot.org/index.rss",
     "site": "solidot.org"},
    {"id": "sspai", "url": "https://sspai.com/feed", "site": "sspai.com"},
]


def collect_rss():
    rows, feeds, ts_all = [], [], []
    for src in RSS_SOURCES:
        rob = robots_report(src["url"])
        meta = {"id": src["id"], "url": src["url"], "robots": rob,
                "licence": "public RSS feed (site terms apply); headline text only"}
        feeds.append(meta)
        if rob["decision"] != "allowed":
            log("RSS skip %s (%s)" % (src["id"], rob["decision"]))
            continue
        if rob.get("crawl_delay_sec"):
            time.sleep(min(5, float(rob["crawl_delay_sec"])))
        try:
            st, body, ct = http_get(src["url"], timeout=40)
        except Exception as exc:
            meta["error"] = "%s: %s" % (type(exc).__name__, exc)
            continue
        meta.update({"http_status": st, "bytes": len(body),
                     "sha256": sha256_bytes(body), "fetched_utc": utcnow()})
        try:
            root = ET.fromstring(body)
        except Exception as exc:
            meta["error"] = "XML parse: %s" % exc
            continue
        n = 0
        for it in root.iter("item"):
            title = (it.findtext("title") or "").strip()
            if not title:
                continue
            f = MF.item_features(title, dup_flag=0)
            f["text"] = MF.normalize(title)
            f["_fetched_utc"] = utcnow()
            f["url"] = src["url"]
            f["source"] = "rss_news"
            f["feed"] = src["id"]
            pub = it.findtext("pubDate") or it.findtext("published") or ""
            ts = None
            try:
                ts = email.utils.parsedate_to_datetime(pub).timestamp() * 1000.0
            except Exception:
                pass
            f["pub_ms"] = ts
            if ts:
                ts_all.append(ts)
            rows.append(f)
            n += 1
        meta["n_items"] = n
        log("RSS %s: %d public headlines (%d bytes)" % (src["id"], n, len(body)))

    # cross-feed replication: how many *other* feeds carry a near-identical headline
    for r in rows:
        r["out_feed_replication"] = 0
    by_feed = {}
    for r in rows:
        by_feed.setdefault(r["feed"], []).append(r)
    idxs = list(range(len(rows)))
    H = MF.hamming_matrix([r["simhash"] for r in rows])
    for i, r in enumerate(rows):
        feeds_with = {r["feed"]}
        for j in np_nonzero_lt(H[i], MF.NEAR_DUP_HAMMING):
            if rows[j]["feed"] != r["feed"]:
                feeds_with.add(rows[j]["feed"])
        r["out_feed_replication"] = len(feeds_with) - 1

    fin = MF.finalize_corpus(rows)
    rep = fin["replication"]
    stats = {
        "id": "rss_news", "type": "public RSS news headlines",
        "licence": "public RSS feed headline text; site terms + robots.txt apply; "
                   "feed-level status recorded below",
        "terms": "robots.txt parsed before each fetch; one request per feed; "
                 "crawl-delay honoured",
        "n_items": len(rows),
        "feeds": feeds,
        "replication": rep,
        "burstiness_publish_intervals": MF.burstiness_from_intervals(sorted(ts_all)),
    }
    return stats, rows


def np_nonzero_lt(v, thr):
    return [i for i, x in enumerate(v) if 0 < int(x) <= thr]


# ---------------------------------------------------------------------------
# 3. OpenAlex works (CC0 metadata): title + abstract + citation series
# ---------------------------------------------------------------------------
OA_SELECT = ("id,title,publication_date,publication_year,cited_by_count,"
             "counts_by_year,abstract_inverted_index,language,type,"
             "referenced_works_count")


def oa_abstract(inv, max_chars=900):
    if not inv:
        return ""
    pos = []
    for w, idxs in inv.items():
        for p in idxs:
            pos.append((p, w))
    pos.sort()
    words = [w for _, w in pos]
    return " ".join(words)[:max_chars]


def collect_openalex(n_items=3000, seed=20261122):
    """Randomly sample works across year cohorts via OpenAlex `sample=`."""
    rng = random.Random(seed)
    years = list(range(1998, 2026))
    per = max(10, n_items // len(years))
    rows, reqs, cost = [], [], 0.0
    for y in years:
        got = 0
        while got < per:
            take = min(100, per - got)
            url = ("https://api.openalex.org/works?filter=language:zh,"
                   "has_abstract:true,publication_year:%d&sample=%d&select=%s"
                   % (y, take, OA_SELECT))
            try:
                st, body, _ct = http_get(url, timeout=90)
            except Exception as exc:
                log("openalex %d request failed: %s" % (y, exc))
                break
            payload = json.loads(body.decode("utf-8", "replace"))
            reqs.append({"year": y, "url": url, "http_status": st,
                         "bytes": len(body), "sha256": sha256_bytes(body),
                         "fetched_utc": utcnow()})
            cost += float(payload.get("meta", {}).get("cost_usd", 0.0) or 0.0)
            res = payload.get("results") or []
            if not res:
                break
            for w in res:
                title = (w.get("title") or "").strip()
                abstract = oa_abstract(w.get("abstract_inverted_index"))
                text = (title + " " + abstract).strip()
                if len(text) < 20:
                    continue
                f = MF.item_features(text, dup_flag=0)
                f["text"] = MF.normalize(text)
                f["_fetched_utc"] = utcnow()
                f["url"] = url
                cy = {int(c["year"]): int(c["cited_by_count"])
                      for c in (w.get("counts_by_year") or [])}
                f["source"] = "openalex_works"
                f["pub_year"] = int(w["publication_year"]) if w.get("publication_year") else y
                f["out_citations"] = float(w.get("cited_by_count") or 0)
                f["out_counts_by_year"] = [[k, v] for k, v in sorted(cy.items())]
                f["out_refs"] = float(w.get("referenced_works_count") or 0)
                f["out_work_type"] = (w.get("type") or "")[:24]
                f["pub_date"] = (w.get("publication_date") or "")[:10]
                f["oa_id_hash"] = hashlib.sha256(
                    (w.get("id") or "").encode("utf-8")).hexdigest()[:16]
                rows.append(f)
                got += 1
            time.sleep(0.15)
    log("openalex rows: %d (cost_usd=%.4f, %d requests)" % (len(rows), cost, len(reqs)))

    # per-work citation growth: next-year/peak-year ratio + burstiness of series
    for r in rows:
        cy = list(r.get("out_counts_by_year") or [])
        vals = [v for _, v in cy]
        if len(vals) >= 2:
            k = int(np_argmax(vals))
            nxt = vals[k + 1] if k + 1 < len(vals) else 0
            r["out_growth_ratio"] = float(nxt) / max(1.0, float(vals[k]))
            r["out_series_burstiness"] = MF.burstiness_from_counts(vals)["B"]
            r["out_active_years"] = int(sum(1 for v in vals if v > 0))
            r["out_peak_year"] = cy[k][0]
        else:
            r["out_growth_ratio"] = None
            r["out_series_burstiness"] = None
            r["out_active_years"] = len([v for v in vals if v > 0])
            r["out_peak_year"] = None

    fin = MF.finalize_corpus(rows)
    rep = fin["replication"]
    stats = {
        "id": "openalex_works",
        "type": "scholarly metadata (title+abstract+citation series)",
        "licence": "CC0 1.0 (OpenAlex metadata)",
        "page": "https://openalex.org",
        "terms": "https://help.openalex.org/ (public read API, no account used)",
        "n_items": len(rows),
        "requests": len(reqs), "cost_usd": round(cost, 4),
        "replication": rep,
    }
    return stats, rows, reqs


def np_argmax(v):
    m = max(range(len(v)), key=lambda i: v[i])
    return m


# ---------------------------------------------------------------------------
# 4. Hacker News stories (public read-only API)
# ---------------------------------------------------------------------------
def collect_hackernews(n_items=2000):
    rows, reqs = [], []
    page = 0
    while len(rows) < n_items and page < 6:
        url = ("https://hn.algolia.com/api/v1/search_by_date?tags=story"
               "&numericFilters=" + urllib.parse.quote("points>5") +
               "&hitsPerPage=1000&page=%d" % page)
        try:
            st, body, _ct = http_get(url, timeout=90)
        except Exception as exc:
            log("hn page %d failed: %s" % (page, exc))
            break
        d = json.loads(body.decode("utf-8", "replace"))
        reqs.append({"page": page, "url": url, "http_status": st,
                     "bytes": len(body), "sha256": sha256_bytes(body),
                     "fetched_utc": utcnow()})
        hits = d.get("hits") or []
        if not hits:
            break
        for h in hits:
            title = (h.get("title") or "").strip()
            if len(title) < 8:
                continue
            f = MF.item_features(title, dup_flag=0)
            f["text"] = MF.normalize(title)
            f["_fetched_utc"] = utcnow()
            f["url"] = url
            f["source"] = "hackernews_stories"
            f["out_points"] = float(h.get("points") or 0)
            f["out_comments"] = float(h.get("num_comments") or 0)
            ts = h.get("created_at_i")
            f["pub_ms"] = float(ts) * 1000.0 if ts else None
            f["hn_id_hash"] = hashlib.sha256(
                str(h.get("objectID")).encode("utf-8")).hexdigest()[:16]
            rows.append(f)
            if len(rows) >= n_items:
                break
        page += 1
        time.sleep(0.5)
    log("hackernews rows: %d (%d requests)" % (len(rows), len(reqs)))
    fin = MF.finalize_corpus(rows)
    stats = {
        "id": "hackernews_stories",
        "type": "tech link-aggregator story titles",
        "licence": "public read-only API (https://github.com/HackerNews/API); "
                   "user-submitted content not stored",
        "n_items": len(rows),
        "replication": fin["replication"],
        "requests": len(reqs),
    }
    return stats, rows, reqs


# ---------------------------------------------------------------------------
# 5. Stack Exchange questions (CC BY-SA 4.0 content)
# ---------------------------------------------------------------------------
def collect_stackexchange(n_items=1000, seed=20261122):
    rng = random.Random(seed)
    rows, reqs, quota = [], [], None
    base = int(_dt.datetime(2012, 1, 1, tzinfo=_dt.timezone.utc).timestamp())
    windows = sorted(rng.sample(range(0, 690), k=min(20, max(1, n_items // 50))))
    for w in windows:
        if len(rows) >= n_items:
            break
        frm = base + w * 7 * 86400
        to = frm + 7 * 86400
        url = ("https://api.stackexchange.com/2.3/questions?site=stackoverflow"
               "&pagesize=50&order=desc&sort=votes&fromdate=%d&todate=%d"
               "&filter=default" % (frm, to))
        try:
            st, body, _ct = http_get(url, timeout=60)
        except Exception as exc:
            log("stackexchange window %d failed: %s" % (w, exc))
            time.sleep(1.0)
            continue
        d = json.loads(body.decode("utf-8", "replace"))
        quota = d.get("quota_remaining", quota)
        reqs.append({"window_week": w, "url": url, "http_status": st,
                     "bytes": len(body), "sha256": sha256_bytes(body),
                     "fetched_utc": utcnow()})
        for q in d.get("items") or []:
            title = (q.get("title") or "").strip()
            if len(title) < 10:
                continue
            f = MF.item_features(title, dup_flag=0)
            f["text"] = MF.normalize(title)
            f["_fetched_utc"] = utcnow()
            f["url"] = url
            f["source"] = "stackexchange_q"
            f["out_views"] = float(q.get("view_count") or 0)
            f["out_score"] = float(q.get("score") or 0)
            f["out_answers"] = float(q.get("answer_count") or 0)
            f["pub_ms"] = float(q.get("creation_date") or 0) * 1000.0 or None
            f["se_id_hash"] = hashlib.sha256(
                str(q.get("question_id")).encode("utf-8")).hexdigest()[:16]
            rows.append(f)
        time.sleep(0.6)
    log("stackexchange rows: %d (quota_remaining=%s)" % (len(rows), quota))
    fin = MF.finalize_corpus(rows)
    stats = {
        "id": "stackexchange_q",
        "type": "Q&A question titles (programming)",
        "licence": "CC BY-SA 4.0 (content); API terms: https://api.stackexchange.com/",
        "n_items": len(rows),
        "replication": fin["replication"],
        "requests": len(reqs), "quota_remaining": quota,
    }
    return stats, rows, reqs


# ---------------------------------------------------------------------------
# outcome normalisation + persistence
# ---------------------------------------------------------------------------
def derive_outcome(r):
    """Source-specific measured spread proxy. Returns (name, value) or (None,None)."""
    s = r["source"]
    if s == "modelscope_hotsearch":
        return "hotsearch_peak", r.get("out_peak")
    if s == "openalex_works":
        return "openalex_citations", r.get("out_citations")
    if s == "hackernews_stories":
        return "hn_points", r.get("out_points")
    if s == "stackexchange_q":
        return "se_views", r.get("out_views")
    if s == "rss_news":
        return "rss_feed_replication", r.get("out_feed_replication")
    return None, None


def serialise_items(rows):
    out = []
    for r in rows:
        name, value = derive_outcome(r)
        rec = {"item_hash": r["item_hash"], "source": r["source"],
               "chars": r["chars"], "z": r["z"],
               "template_hash": r["template_hash"],
               "simhash": "%016x" % r["simhash"],
               "novelty": r.get("novelty"),
               "nearest_hamming": r.get("nearest_hamming"),
               "brevity": r["brevity"], "concreteness": r["concreteness"],
               "retellability": r["retellability"],
               "self_contained": r["self_contained"],
               "outcome_name": name, "outcome": value}
        for k in ("year", "pub_year", "date", "pub_date", "pub_ms", "feed"):
            if r.get(k) is not None:
                rec[k] = r[k]
        if r["source"] == "openalex_works":
            rec["out_growth_ratio"] = r.get("out_growth_ratio")
            rec["out_series_burstiness"] = r.get("out_series_burstiness")
            rec["out_active_years"] = r.get("out_active_years")
            rec["out_peak_year"] = r.get("out_peak_year")
        if r["source"] == "modelscope_hotsearch":
            rec["out_half_min"] = r.get("out_half_min")
            rec["out_chain_followers"] = r.get("out_chain_followers")
            rec["out_chain_size"] = r.get("out_chain_size")
            rec["out_n_pts"] = r.get("out_n_pts")
        out.append(rec)
    return out


# ---------------------------------------------------------------------------
# raw preservation (v3): local, provenance-stamped text archive
# ---------------------------------------------------------------------------
# Only public aggregate text + per-source outcome numerics are archived. Hashed
# platform ids are kept (already hashed); no usernames, comments or profiles.
RAW_META_KEYS = ("year", "pub_year", "date", "pub_date", "pub_ms", "feed")
RAW_ID_KEYS = ("oa_id_hash", "hn_id_hash", "se_id_hash")

# Source-level provenance for the archive manifest (licence + canonical URL).
RAW_SOURCE_META = {
    "modelscope_hotsearch": {
        "url": DATASET["page"],
        "licence": "Apache-2.0 (ModelScope dataset xys12356/weibo-hotsearch-decay-corpus)",
        "notes": "aggregate hot-search topic strings + lifecycle/decay outcome numerics; "
                 "original parquet source files archived as source_file entries",
    },
    "rss_news": {
        "url": "public RSS feeds (13; per-feed URL + robots status in corpus_manifest.json)",
        "licence": "public RSS headline text; site terms apply; robots.txt parsed "
                   "before each fetch",
        "notes": "headline text only",
    },
    "openalex_works": {
        "url": "https://api.openalex.org/works",
        "licence": "CC0 1.0 (OpenAlex metadata)",
        "notes": "title + reconstructed abstract text (CC0 metadata)",
    },
    "hackernews_stories": {
        "url": "https://hn.algolia.com/api/v1/search_by_date",
        "licence": "public read-only HN API; user-submitted titles only, no user ids",
        "notes": "story titles + points/comments numerics",
    },
    "stackexchange_q": {
        "url": "https://api.stackexchange.com/2.3/questions",
        "licence": "CC BY-SA 4.0 (content); API terms apply",
        "notes": "question titles + views/score numerics",
    },
}


def raw_record(r, fetched_utc):
    """One archived row: public text + provenance + outcome numerics (no personal data)."""
    name, value = derive_outcome(r)
    rec = {"item_hash": r["item_hash"], "text": r.get("text", ""),
           "source": r["source"], "url": r.get("url"),
           "fetched_utc": fetched_utc,
           "outcome_name": name, "outcome": value}
    for k in RAW_META_KEYS + RAW_ID_KEYS:
        if r.get(k) is not None:
            rec[k] = r[k]
    for k, v in r.items():
        if k.startswith("out_") and v is not None:
            rec[k] = v
    return rec


def archive_corpus(all_rows, source_entries, modelscope_files, raw_root):
    """Write `raw/<source>/<sha256>.jsonl.gz` + update `raw/manifest.json`."""
    by_src = {}
    for r in all_rows:
        by_src.setdefault(r["source"], []).append(r)
    entries = []
    for sid, rows in sorted(by_src.items()):
        meta = RAW_SOURCE_META.get(sid, {})
        fetched = sorted({r.get("_fetched_utc") or "" for r in rows} - {""})
        RA.register_source({
            "source": sid,
            "url": meta.get("url") or source_entries.get(sid, {}).get("page") or "",
            "licence": meta.get("licence")
            or source_entries.get(sid, {}).get("licence") or "",
            "notes": meta.get("notes", ""),
            "fetched_utc": (fetched[0] if fetched else utcnow()),
        }, root=raw_root)
        entries.append(RA.add_text_archive(
            sid,
            [raw_record(r, r.get("_fetched_utc") or utcnow()) for r in rows],
            url=meta.get("url") or source_entries.get(sid, {}).get("page") or "",
            licence=meta.get("licence") or source_entries.get(sid, {}).get("licence") or "",
            fetched_utc=(fetched[0] if fetched else utcnow()),
            notes=meta.get("notes", ""),
            root=raw_root))
    # original binary source files (ModelScope parquet) - full re-derivability
    for f in modelscope_files or []:
        name = os.path.basename(f.get("path_in_repo") or f.get("url", ""))
        local = os.path.join(RAW_DIR, name)
        if not os.path.exists(local):
            continue
        with open(local, "rb") as fh:
            body = fh.read()
        entries.append(RA.add_file_archive(
            "modelscope_hotsearch", name, body, url=f["url"],
            licence=RAW_SOURCE_META["modelscope_hotsearch"]["licence"],
            fetched_utc=f.get("fetched_utc"),
            notes="original parquet (lifecycle/chain tables) - re-derivable source file",
            root=raw_root, content_type=f.get("content_type")))
    return entries


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--n-hotsearch", type=int, default=6000)
    ap.add_argument("--n-openalex", type=int, default=3000)
    ap.add_argument("--n-hackernews", type=int, default=2000)
    ap.add_argument("--n-stackexchange", type=int, default=1000)
    ap.add_argument("--skip-modelscope", action="store_true")
    ap.add_argument("--skip-openalex", action="store_true")
    ap.add_argument("--skip-hackernews", action="store_true")
    ap.add_argument("--skip-stackexchange", action="store_true")
    ap.add_argument("--skip-rss", action="store_true")
    ap.add_argument("--keep-raw", dest="keep_raw", action="store_true", default=True,
                    help="keep raw public text in the local provenance archive "
                         "(default: true)")
    ap.add_argument("--no-keep-raw", dest="keep_raw", action="store_false",
                    help="do not archive raw text this run (existing archives are kept)")
    ap.add_argument("--raw-root", default=None,
                    help="raw archive root (default doc/v10.1/memetic_data/raw)")
    ap.add_argument("--verify-raw", action="store_true",
                    help="verify the existing raw archive and exit")
    ap.add_argument("--restore-raw", default=None, metavar="OUT.jsonl",
                    help="restore a verified JSONL corpus from the archive and exit")
    args = ap.parse_args(argv)
    raw_root = os.path.abspath(args.raw_root or RA.DEFAULT_ROOT)

    if args.verify_raw:
        rep = RA.verify(raw_root)
        print(json.dumps(rep, ensure_ascii=False, indent=1))
        return 0 if rep["ok"] else 1
    if args.restore_raw:
        rep = RA.restore(args.restore_raw, root=raw_root)
        print(json.dumps(rep, ensure_ascii=False, indent=1))
        return 0

    os.makedirs(OUT_DIR, exist_ok=True)

    t0 = time.time()
    sources, all_rows, downloads = [], [], {}

    if not args.skip_modelscope:
        st, rows, files = collect_modelscope(args.n_hotsearch)
        sources.append(st)
        all_rows += rows
        downloads["modelscope_hotsearch"] = files
    if not args.skip_rss:
        st, rows = collect_rss()
        sources.append(st)
        all_rows += rows
    if not args.skip_openalex:
        st, rows, reqs = collect_openalex(args.n_openalex)
        sources.append(st)
        all_rows += rows
        downloads["openalex_works"] = reqs
    if not args.skip_hackernews:
        st, rows, reqs = collect_hackernews(args.n_hackernews)
        sources.append(st)
        all_rows += rows
        downloads["hackernews_stories"] = reqs
    if not args.skip_stackexchange:
        st, rows, reqs = collect_stackexchange(args.n_stackexchange)
        sources.append(st)
        all_rows += rows
        downloads["stackexchange_q"] = reqs

    probes = []
    for pid, url in [
            ("weibo_hot_search_page", "https://s.weibo.com/top/summary"),
            ("weibo_robots", "https://s.weibo.com/robots.txt"),
            ("zhihu_hot_api",
             "https://www.zhihu.com/api/v3/feed/topstory/hot-lists/total?limit=20"),
            ("x_twitter", "https://x.com/robots.txt"),
            ("wikipedia_zh_api",
             "https://zh.wikipedia.org/api/rest_v1/page/summary/%E6%B4%97%E6%89%8B")]:
        p = {"id": pid, "url": url}
        try:
            st, body, ct = http_get(url, timeout=12)
            p.update({"http_status": st, "bytes": len(body), "content_type": ct})
        except Exception as exc:
            p.update({"error": "%s: %s" % (type(exc).__name__, exc),
                      "http_status": getattr(exc, "code", None)})
        probes.append(p)

    total = len(all_rows)
    types = sorted({s["type"] for s in sources})
    src_by_id = {s["id"]: s for s in sources}
    raw_entries, raw_block = [], None
    if args.keep_raw:
        raw_entries = archive_corpus(all_rows, src_by_id,
                                     downloads.get("modelscope_hotsearch"), raw_root)
        raw_block = {
            "enabled": True,
            "root": os.path.relpath(raw_root, ROOT).replace("\\", "/"),
            "manifest": os.path.join(
                os.path.relpath(raw_root, ROOT), RA.MANIFEST_NAME).replace("\\", "/"),
            "layout": "<source>/<sha256>.jsonl.gz (id = sha256 of uncompressed payload)",
            "n_files": len(raw_entries),
            "raw_bytes": sum(int(e.get("uncompressed_bytes") or 0)
                             for e in raw_entries),
            "stored_bytes": sum(int(e.get("stored_bytes") or 0)
                                for e in raw_entries),
            "by_source": {
                sid: {"records": sum(int(e.get("records") or 0)
                                     for e in raw_entries
                                     if e["source"] == sid and e["kind"] == RA.TEXT_KIND),
                      "files": sum(1 for e in raw_entries if e["source"] == sid),
                      "raw_bytes": sum(int(e.get("uncompressed_bytes") or 0)
                                       for e in raw_entries if e["source"] == sid),
                      "stored_bytes": sum(int(e.get("stored_bytes") or 0)
                                          for e in raw_entries if e["source"] == sid)}
                for sid in sorted({e["source"] for e in raw_entries})},
            "verify": "python tools/memetic_corpus_collect.py --verify-raw",
            "restore": "python tools/memetic_corpus_collect.py --restore-raw OUT.jsonl",
            "why": "public endpoints rot; later views (word/meme graph) need raw text; "
                   "hashed features alone cannot be re-tokenised",
        }
    manifest = {
        "tool": "tools/memetic_corpus_collect.py",
        "version": "3.0",
        "purpose": "DEFENSIVE memetics: public, legal, aggregate-only corpus. "
                   "Nothing was posted or scheduled. No usernames/personal data stored.",
        "createdUtc": utcnow(),
        "boundaries": {
            "purpose": "detect/prebunk spread patterns; not targeting or amplification",
            "access": "GET only; no login; no cookies; no paywalls; no private data",
            "robots": "robots.txt parsed and recorded before each RSS fetch",
            "storage": "hashed ids + numeric features/outcomes in items_features_hashed.json; "
                       "raw PUBLIC text kept locally in raw/ with provenance so views are "
                       "re-derivable; no usernames/user ids/comments archived",
            "raw": "local only; never uploaded, posted or scheduled",
        },
        "sources": sources,
        "skipped_or_failed_probes": probes,
        "unavailable_this_round": OUTAGE,
        "downloads": downloads,
        "raw_archive": raw_block,
        "raw_deleted_after_extraction": False,
        "totals": {"n_items": total, "n_sources": len(sources),
                   "source_types": types, "runtime_seconds": round(time.time() - t0, 1),
                   "raw_archive_bytes": (raw_block or {}).get("raw_bytes", 0)},
    }
    agg = {
        "schema": "memetic_aggregate_v3",
        "corpus": {"n_items": total, "n_sources": len(sources),
                   "source_types": types,
                   "createdUtc": manifest["createdUtc"],
                   "raw_archive": (raw_block or {}).get("root"),
                   "raw_archive_bytes": (raw_block or {}).get("raw_bytes", 0)},
        "sources": sources,
        # legacy keys (kept for the v1 demo tool / earlier docs)
        "source_1": next((s for s in sources if s["id"] == "modelscope_hotsearch"), {}),
        "source_2": next((s for s in sources if s["id"] == "rss_news"), {}),
        "runtime_seconds": round(time.time() - t0, 1),
    }
    items = serialise_items(all_rows)
    json.dump(manifest, open(os.path.join(OUT_DIR, "corpus_manifest.json"), "w",
                             encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(agg, open(os.path.join(OUT_DIR, "aggregate_features.json"), "w",
                        encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump({"schema": "memetic_items_v2", "n_items": len(items),
               "items": items},
              open(os.path.join(OUT_DIR, "items_features_hashed.json"), "w",
                   encoding="utf-8"), ensure_ascii=False)
    log("TOTAL items: %d across %d sources / %d types" %
        (total, len(sources), len(types)))
    for s in sources:
        log("  %-24s n=%-5d %s" % (s["id"], s["n_items"], s["type"]))
    if not args.keep_raw:
        shutil.rmtree(RAW_DIR, ignore_errors=True)
        log("--no-keep-raw: raw not archived this run (existing raw/ archive untouched)")
    else:
        log("raw archive: %d files, %.2f MB raw / %.2f MB stored -> %s" % (
            raw_block["n_files"], raw_block["raw_bytes"] / 1e6,
            raw_block["stored_bytes"] / 1e6, raw_block["root"]))
    log("output: %s" % OUT_DIR)
    return 0


if __name__ == "__main__":
    sys.exit(main())
