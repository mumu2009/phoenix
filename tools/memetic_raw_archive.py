#!/usr/bin/env python3
"""memetic_raw_archive.py - local, provenance-stamped RAW archive for the public corpus.

Why this exists
---------------
The v2 collector deleted raw downloads after feature extraction ("hashed ids +
numeric features only").  Public endpoints rot: a source that was reachable in
one round can be gated or gone in the next, and hashed features cannot be
re-tokenised when a new analysis view (word graph / meme graph) needs the actual
text.  This module keeps the raw public text *locally* with full provenance so
any later view can be re-derived offline without another network fetch.

Layout (default root `doc/v10.1/memetic_data/raw/`):

    raw/<source>/<sha256>.jsonl.gz      one text corpus file per collection run
    raw/<source>/<sha256>.<ext>.gz      original source files (e.g. parquet)
    raw/manifest.json                   provenance + integrity manifest

`<sha256>` is the SHA-256 of the **uncompressed** payload, so the id is stable
and verifiable; the compressed file's own digest is stored as `file_sha256`.
Gzip mtime is pinned to 0 and JSON is written with sorted keys, so archiving the
same payload twice is byte-identical.

Boundaries (same as the rest of the memetic pipeline)
-----------------------------------------------------
* public, legally accessible aggregate text only (hot-search topics, RSS
  headlines, OpenAlex titles/abstracts, HN story titles, SE question titles);
* no usernames, user ids, profiles, comments or any personal data are archived;
* nothing is uploaded, posted or scheduled; no network code lives in this module
  (the collector is the only place that fetches, and it is GET-only);
* every file carries source + licence + url + fetched_utc in the manifest.

CLI
---
    python tools/memetic_raw_archive.py --ls
    python tools/memetic_raw_archive.py --verify
    python tools/memetic_raw_archive.py --restore --out tmp/restored_corpus.jsonl
    python tools/memetic_raw_archive.py --verify --json out.json
"""

import argparse
import datetime as _dt
import gzip
import hashlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_ROOT = os.path.join(ROOT, "doc", "v10.1", "memetic_data", "raw")
MANIFEST_NAME = "manifest.json"
SCHEMA = "memetic_raw_archive_v1"

TEXT_KIND = "text_jsonl"
FILE_KIND = "source_file"


def utcnow():
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def log(m):
    print("[raw-archive] %s" % m, flush=True)


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def _norm_root(root=None):
    return os.path.abspath(root or DEFAULT_ROOT)


def manifest_path(root=None):
    return os.path.join(_norm_root(root), MANIFEST_NAME)


def empty_manifest(root=None):
    return {
        "schema": SCHEMA,
        "createdUtc": utcnow(),
        "updatedUtc": utcnow(),
        "archive_root": os.path.relpath(_norm_root(root), ROOT).replace("\\", "/"),
        "id_rule": "file id = sha256 of the uncompressed payload; gzip mtime pinned",
        "policy": {
            "purpose": "preserve public aggregate source text so analysis views can be "
                       "re-derived offline after endpoints rot (defensive research only)",
            "data": "public aggregate text: hot-search topics, RSS headlines, OpenAlex "
                    "titles/abstracts, HN story titles, SE question titles",
            "excluded": "usernames, user ids, profiles, comments, private or gated data",
            "writes": "none - the archive is local; nothing is uploaded or posted",
            "access": "GET-only collection (tools/memetic_corpus_collect.py); robots.txt "
                      "parsed and recorded per feed before each fetch",
        },
        "sources": {},
        "files": [],
    }


def load_manifest(root=None, create=True):
    p = manifest_path(root)
    if not os.path.exists(p):
        if not create:
            return empty_manifest(root)
        m = empty_manifest(root)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        save_manifest(m, root)
        return m
    with open(p, "r", encoding="utf-8") as f:
        m = json.load(f)
    m.setdefault("sources", {})
    m.setdefault("files", [])
    return m


def save_manifest(m, root=None):
    m["updatedUtc"] = utcnow()
    p = manifest_path(root)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(m, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def _jsonl_bytes(records):
    buf = io.BytesIO()
    for r in records:
        buf.write(json.dumps(r, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":")).encode("utf-8"))
        buf.write(b"\n")
    return buf.getvalue()


def _gzip_bytes(payload, name=""):
    bio = io.BytesIO()
    # mtime=0 + no embedded filename -> deterministic bytes
    with gzip.GzipFile(fileobj=bio, mode="wb", compresslevel=9, mtime=0) as gz:
        gz.write(payload)
    return bio.getvalue()


def _write_atomic(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def register_source(meta, root=None):
    """Record/refresh source-level provenance (licence, page, robots status)."""
    m = load_manifest(root)
    sid = meta["source"]
    cur = m["sources"].get(sid, {})
    cur.update({k: v for k, v in meta.items() if k != "source"})
    cur.setdefault("first_seen_utc", cur.get("fetched_utc") or utcnow())
    cur["last_seen_utc"] = utcnow()
    m["sources"][sid] = cur
    save_manifest(m, root)
    return cur


def add_text_archive(source, records, url, licence, fetched_utc=None,
                     notes=None, root=None, extra=None):
    """Archive one source's text corpus as `<source>/<sha256>.jsonl.gz`.

    Each record must be JSON-serialisable and should carry at least
    `item_hash` and `text`.  Returns the manifest entry (also persisted).
    """
    root = _norm_root(root)
    recs = list(records)
    payload = _jsonl_bytes(recs)
    digest = sha256_bytes(payload)
    gz = _gzip_bytes(payload)
    rel = os.path.join(source, digest + ".jsonl.gz")
    path = os.path.join(root, rel)
    _write_atomic(path, gz)
    entry = {
        "source": source,
        "kind": TEXT_KIND,
        "path": rel.replace("\\", "/"),
        "url": url,
        "licence": licence,
        "fetched_utc": fetched_utc or utcnow(),
        "sha256": digest,
        "bytes": len(payload),
        "uncompressed_bytes": len(payload),
        "stored_bytes": len(gz),
        "file_sha256": sha256_bytes(gz),
        "records": len(recs),
        "fields": sorted({k for r in recs for k in r.keys()}),
        "notes": notes or "",
    }
    if extra:
        entry.update(extra)
    m = load_manifest(root)
    # idempotent: same payload -> same path/entry, refresh timestamp only
    m["files"] = [f for f in m["files"]
                  if not (f["source"] == source and f["sha256"] == digest)]
    m["files"].append(entry)
    save_manifest(m, root)
    log("archived %-22s %d records  %8d -> %7d B  sha256=%s" %
        (source, len(recs), len(payload), len(gz), digest[:16]))
    return entry


def add_file_archive(source, filename, body, url, licence, fetched_utc=None,
                     notes=None, root=None, content_type=None):
    """Archive an original binary source file (e.g. the ModelScope parquet)."""
    root = _norm_root(root)
    digest = sha256_bytes(body)
    ext = os.path.splitext(filename)[1] or ".bin"
    rel = os.path.join(source, digest + ext + ".gz")
    path = os.path.join(root, rel)
    gz = _gzip_bytes(body)
    _write_atomic(path, gz)
    entry = {
        "source": source,
        "kind": FILE_KIND,
        "path": rel.replace("\\", "/"),
        "original_name": filename,
        "url": url,
        "licence": licence,
        "content_type": content_type or "",
        "fetched_utc": fetched_utc or utcnow(),
        "sha256": digest,
        "bytes": len(body),
        "uncompressed_bytes": len(body),
        "stored_bytes": len(gz),
        "file_sha256": sha256_bytes(gz),
        "notes": notes or "",
    }
    m = load_manifest(root)
    m["files"] = [f for f in m["files"]
                  if not (f["source"] == source and f["sha256"] == digest
                          and f["kind"] == FILE_KIND)]
    m["files"].append(entry)
    save_manifest(m, root)
    log("archived file %-18s %d -> %d B  sha256=%s" %
        (os.path.basename(filename), len(body), len(gz), digest[:16]))
    return entry


def _read_entry(entry, root=None, verify=True):
    path = os.path.join(_norm_root(root), entry["path"])
    with open(path, "rb") as f:
        gz = f.read()
    if verify and entry.get("file_sha256"):
        if sha256_bytes(gz) != entry["file_sha256"]:
            raise ValueError("compressed digest mismatch: %s" % path)
    payload = gzip.decompress(gz)
    if verify and sha256_bytes(payload) != entry["sha256"]:
        raise ValueError("payload digest mismatch: %s" % path)
    return payload


def iter_records(source=None, root=None, verify=True):
    """Yield archived text records (optionally for one source)."""
    m = load_manifest(root, create=False)
    for e in m["files"]:
        if e["kind"] != TEXT_KIND:
            continue
        if source and e["source"] != source:
            continue
        payload = _read_entry(e, root=root, verify=verify)
        for line in payload.decode("utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                rec.setdefault("source", e["source"])
                rec["_archive_path"] = e["path"]
                yield rec


def iter_raw_files(source=None, root=None):
    """Yield (entry, bytes) for archived original source files."""
    m = load_manifest(root, create=False)
    for e in m["files"]:
        if e["kind"] != FILE_KIND:
            continue
        if source and e["source"] != source:
            continue
        yield e, _read_entry(e, root=root, verify=True)


def verify(root=None, full=True):
    """Check every manifest entry: exists, gz digest, payload digest, record count."""
    root = _norm_root(root)
    m = load_manifest(root, create=False)
    report = {"archive_root": os.path.relpath(root, ROOT).replace("\\", "/"),
              "checked_utc": utcnow(), "n_files": len(m["files"]),
              "sources": {}, "ok": True, "errors": []}
    if not os.path.exists(manifest_path(root)):
        report["ok"] = False
        report["errors"].append("manifest missing: %s" % manifest_path(root))
        return report
    total_stored = total_raw = 0
    for e in m["files"]:
        sid = e["source"]
        st = report["sources"].setdefault(
            sid, {"files": 0, "records": 0, "raw_bytes": 0, "stored_bytes": 0,
                  "sha256": [], "licence": e.get("licence"),
                  "urls": [], "fetched_utc": []})
        st["files"] += 1
        st["raw_bytes"] += int(e.get("uncompressed_bytes") or 0)
        st["stored_bytes"] += int(e.get("stored_bytes") or 0)
        st["sha256"].append(e["sha256"][:16])
        st["urls"].append(e.get("url"))
        st["fetched_utc"].append(e.get("fetched_utc"))
        if e["kind"] == TEXT_KIND:
            st["records"] += int(e.get("records") or 0)
        total_stored += int(e.get("stored_bytes") or 0)
        total_raw += int(e.get("uncompressed_bytes") or 0)
        path = os.path.join(root, e["path"])
        if not os.path.exists(path):
            report["ok"] = False
            report["errors"].append("missing file: %s" % e["path"])
            continue
        if full:
            try:
                payload = _read_entry(e, root=root, verify=True)
            except Exception as exc:                      # noqa: BLE001
                report["ok"] = False
                report["errors"].append("%s: %s" % (e["path"], exc))
                continue
            if e["kind"] == TEXT_KIND:
                n = payload.count(b"\n")
                if int(e.get("records") or 0) != n:
                    report["ok"] = False
                    report["errors"].append(
                        "%s: record count %d != manifest %s" %
                        (e["path"], n, e.get("records")))
    report["total_raw_bytes"] = total_raw
    report["total_stored_bytes"] = total_stored
    report["n_sources"] = len(report["sources"])
    report["n_records"] = sum(d["records"] for d in report["sources"].values())
    return report


def restore(out_path, sources=None, root=None):
    """Write a verified, uncompressed JSONL corpus from the archive."""
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    counts = {}
    n = 0
    with open(out_path, "w", encoding="utf-8") as f:
        for rec in iter_records(root=root, verify=True):
            if sources and rec.get("source") not in sources:
                continue
            counts[rec["source"]] = counts.get(rec["source"], 0) + 1
            f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
            n += 1
    log("restored %d records -> %s  %s" % (n, out_path, counts))
    return {"path": out_path, "records": n, "by_source": counts}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=None, help="archive root (default: %s)" % DEFAULT_ROOT)
    ap.add_argument("--ls", action="store_true", help="list archived files")
    ap.add_argument("--verify", action="store_true", help="verify digests + record counts")
    ap.add_argument("--restore", action="store_true", help="restore verified JSONL corpus")
    ap.add_argument("--out", default=None, help="restore output path")
    ap.add_argument("--source", action="append", default=None,
                    help="restrict to a source id (repeatable)")
    ap.add_argument("--json", default=None, help="write the verify/list report here")
    args = ap.parse_args(argv)

    if args.ls:
        m = load_manifest(args.root, create=False)
        for e in m["files"]:
            print("%-22s %-11s %8d rec %8d B  %s" % (
                e["source"], e["kind"], int(e.get("records") or 0),
                int(e.get("stored_bytes") or 0), e["path"]))
        print("total files: %d" % len(m["files"]))
        return 0
    if args.verify:
        rep = verify(args.root)
        print(json.dumps(rep, ensure_ascii=False, indent=1))
        if args.json:
            with open(args.json, "w", encoding="utf-8") as f:
                json.dump(rep, f, ensure_ascii=False, indent=1)
        return 0 if rep["ok"] else 1
    if args.restore:
        if not args.out:
            ap.error("--restore needs --out")
        rep = restore(args.out, sources=args.source, root=args.root)
        if args.json:
            with open(args.json, "w", encoding="utf-8") as f:
                json.dump(rep, f, ensure_ascii=False, indent=1)
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
