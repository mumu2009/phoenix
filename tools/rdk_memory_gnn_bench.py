#!/usr/bin/env python3
"""Compare raw context vs CCM / GNN / both on standard long-context tasks.

Datasets are pulled from China-reachable mirrors (not huggingface.co):
  HF_ENDPOINT  default https://hf-mirror.com
  ModelScope   https://www.modelscope.cn  (fallback for LongBench jsonl)

This is not the in-repo phoenix/test corpus. Tasks:
  niah       — synthetic needle-in-a-haystack (RULER-style)
  longbench  — LongBench hotpotqa / multifieldqa_en / triviaqa (subset)

Conditions (same model, same question):
  raw        — haystack + question in one prompt
  memory     — first turn deposits haystack (CCM write), second turn asks only
  gnn        — same as raw but includeGnnSummary / graph path left on
  memory+gnn — deposit then ask, GNN on

Usage (Windows, board at 192.168.0.107):
  set HF_ENDPOINT=https://hf-mirror.com
  python phoenix/tools/rdk_memory_gnn_bench.py --host 192.168.0.107 --port 5080 --mode niah --limit 8
  python phoenix/tools/rdk_memory_gnn_bench.py --host 192.168.0.107 --port 5080 --mode longbench --limit 6
  python phoenix/tools/rdk_memory_gnn_bench.py --host 192.168.0.107 --port 5080 --mode all --limit 4 --no-llm
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HF_MIRROR = os.environ.get("HF_ENDPOINT", "https://hf-mirror.com").rstrip("/")
MS_BASE = "https://www.modelscope.cn/datasets"

# LongBench jsonl.gz on the HF mirror (THUDM/LongBench data/ tree).
LONGBENCH_FILES = {
    "hotpotqa": "hotpotqa.jsonl.gz",
    "multifieldqa_en": "multifieldqa_en.jsonl.gz",
    "triviaqa": "triviaqa.jsonl.gz",
}

LONGBENCH_URLS = [
    HF_MIRROR + "/datasets/THUDM/LongBench/resolve/main/data/{name}",
    "https://www.modelscope.cn/datasets/ZhipuAI/LongBench/resolve/master/data/{name}",
]


def get_json(url: str, timeout: float = 60.0) -> dict:
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def post_json(url: str, payload: dict, timeout: float = 600.0) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, method="POST", headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def download(url: str, dest: Path, timeout: float = 120.0) -> bool:
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "phoenix-bench/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp, dest.open("wb") as out:
            out.write(resp.read())
        return dest.stat().st_size > 64
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        print(f"[download] fail {url}: {e}")
        return False


def load_longbench(cache: Path, task: str, limit: int) -> list[dict]:
    name = LONGBENCH_FILES[task]
    local = cache / name
    if not local.is_file():
        ok = False
        for tmpl in LONGBENCH_URLS:
            url = tmpl.format(name=name)
            print(f"[longbench] fetch {url}")
            if download(url, local):
                ok = True
                break
        if not ok:
            print(f"[longbench] skip {task}: no reachable mirror")
            return []
    opener = gzip.open if name.endswith(".gz") else open
    rows: list[dict] = []
    with opener(local, "rt", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            ctx = rec.get("context") or rec.get("input") or ""
            q = rec.get("input") if rec.get("context") else rec.get("question") or ""
            if rec.get("context") and rec.get("input"):
                q = rec["input"]
            ans = rec.get("answers") or rec.get("answer") or []
            if isinstance(ans, str):
                ans = [ans]
            if not ctx or not q or not ans:
                continue
            rows.append({"id": rec.get("_id") or rec.get("id") or task, "context": ctx, "question": q, "answers": ans})
            if len(rows) >= limit:
                break
    return rows


def make_niah(n: int, hay_chars: int, rng: random.Random) -> list[dict]:
    cities = ["Zanthis", "Korell", "Heliox", "Praxis-9", "Nimora"]
    numbers = [rng.randint(10000, 99999) for _ in range(n)]
    fillers = (
        "The station log records routine thermal cycling and dust accumulation. "
        "Telemetry checksums passed. No ground command was required in this window. "
    )
    out = []
    for i in range(n):
        needle = f"The secret code for {cities[i % len(cities)]} is {numbers[i]}."
        pad = fillers * (hay_chars // len(fillers) + 2)
        pad = pad[:hay_chars]
        insert_at = rng.randint(len(pad) // 5, max(len(pad) // 5 + 1, 4 * len(pad) // 5))
        ctx = pad[:insert_at] + " " + needle + " " + pad[insert_at:]
        out.append(
            {
                "id": f"niah-{i}",
                "context": ctx,
                "question": f"What is the secret code for {cities[i % len(cities)]}? Reply with the number only.",
                "answers": [str(numbers[i])],
            }
        )
    return out


def normalize(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def score_reply(reply: str, answers: list[str]) -> float:
    r = normalize(reply)
    if not r:
        return 0.0
    for a in answers:
        a_n = normalize(str(a))
        if not a_n:
            continue
        if a_n in r or r in a_n:
            return 1.0
    # token overlap F1 vs first answer
    gold = set(normalize(str(answers[0])).split())
    pred = set(r.split())
    if not gold or not pred:
        return 0.0
    hit = len(gold & pred)
    p = hit / len(pred)
    rec = hit / len(gold)
    if p + rec == 0:
        return 0.0
    return 2 * p * rec / (p + rec)


def extract_reply(obj: dict) -> str:
    if not isinstance(obj, dict):
        return ""
    for k in ("reply", "text", "content"):
        v = obj.get(k)
        if isinstance(v, str) and v.strip():
            return v
    res = obj.get("result")
    if isinstance(res, dict):
        return extract_reply(res)
    if isinstance(res, str):
        return res
    return ""


def chat(base: str, text: str, session: str, timeout: float, gnn: bool) -> str:
    payload = {
        "text": text,
        "sessionId": session,
        "includeGnnSummary": bool(gnn),
    }
    try:
        r = post_json(f"{base}/api/chat", payload, timeout=timeout)
    except Exception as e:
        return f"[llm-error] {e}"
    return extract_reply(r)


def run_item(base: str, item: dict, cond: str, timeout: float, tag: str) -> dict:
    sid = f"bench-{tag}-{item['id']}-{cond}".replace("/", "_")[:80]
    q = item["question"]
    ctx = item["context"]
    gnn = cond in ("gnn", "memory+gnn")
    t0 = time.time()
    if cond in ("memory", "memory+gnn"):
        # Deposit only. Question is asked in a follow-up so raw haystack
        # is not sitting in the same user turn.
        chat(
            base,
            "Remember the following source for later questions. Do not answer yet.\n\n" + ctx[:12000],
            sid + "-mem",
            timeout,
            gnn,
        )
        reply = chat(base, q, sid + "-ask", timeout, gnn)
    else:
        reply = chat(base, ctx[:12000] + "\n\nQuestion: " + q, sid, timeout, gnn)
    sc = score_reply(reply, item["answers"])
    return {
        "id": item["id"],
        "cond": cond,
        "score": round(sc, 4),
        "secs": round(time.time() - t0, 1),
        "reply_head": (reply or "")[:180],
    }


def summarize(rows: list[dict]) -> dict:
    by: dict[str, list[float]] = {}
    for r in rows:
        by.setdefault(r["cond"], []).append(float(r["score"]))
    out = {}
    for k, vs in by.items():
        out[k] = {"n": len(vs), "mean": round(sum(vs) / len(vs), 4) if vs else 0.0}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="GNN + three-layer/CCM context bench")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=5080)
    ap.add_argument("--mode", choices=("niah", "longbench", "all"), default="niah")
    ap.add_argument("--limit", type=int, default=6)
    ap.add_argument("--hay-chars", type=int, default=4000)
    ap.add_argument("--timeout", type=float, default=180.0)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument(
        "--cache",
        default=str(Path(__file__).resolve().parents[1] / "runtime_store" / "bench_cache"),
    )
    ap.add_argument(
        "--no-llm",
        action="store_true",
        help="download / build items only; print sizes, do not call the board",
    )
    ap.add_argument(
        "--conds",
        default="raw,memory,gnn,memory+gnn",
        help="comma list: raw,memory,gnn,memory+gnn",
    )
    args = ap.parse_args()
    rng = random.Random(args.seed)
    cache = Path(args.cache)
    cache.mkdir(parents=True, exist_ok=True)
    conds = [c.strip() for c in args.conds.split(",") if c.strip()]

    items: list[tuple[str, dict]] = []
    if args.mode in ("niah", "all"):
        for it in make_niah(args.limit, args.hay_chars, rng):
            items.append(("niah", it))
    if args.mode in ("longbench", "all"):
        for task in LONGBENCH_FILES:
            for it in load_longbench(cache, task, max(1, args.limit // 3)):
                items.append((task, it))

    print(
        f"=== memory/gnn bench host={args.host}:{args.port} "
        f"items={len(items)} conds={conds} hf={HF_MIRROR} ==="
    )
    if args.no_llm:
        for src, it in items:
            print(f"  {src} {it['id']} ctx={len(it['context'])} q={it['question'][:80]!r}")
        return 0 if items else 2

    base = f"http://{args.host}:{args.port}"
    try:
        h = get_json(f"{base}/api/health", timeout=15)
        print(f"[health] {h.get('ok')} {h.get('service')}")
    except Exception as e:
        print(f"[health] FAILED {e}")
        return 1

    results: list[dict] = []
    for src, it in items:
        for cond in conds:
            print(f"-- {src} {it['id']} cond={cond} ctx={len(it['context'])}")
            row = run_item(base, it, cond, args.timeout, src)
            row["task"] = src
            results.append(row)
            print(f"   score={row['score']} secs={row['secs']} head={row['reply_head']!r}")

    summary = summarize(results)
    print("\n=== SUMMARY (mean score) ===")
    for k, v in summary.items():
        print(f"  {k:12} n={v['n']} mean={v['mean']}")
    raw = summary.get("raw", {}).get("mean")
    mem = summary.get("memory", {}).get("mean")
    gnn = summary.get("gnn", {}).get("mean")
    both = summary.get("memory+gnn", {}).get("mean")
    if raw is not None and mem is not None:
        print(f"  delta memory-raw     = {round(mem - raw, 4)}")
    if raw is not None and gnn is not None:
        print(f"  delta gnn-raw        = {round(gnn - raw, 4)}")
    if raw is not None and both is not None:
        print(f"  delta memory+gnn-raw = {round(both - raw, 4)}")

    outp = cache / "last_memory_gnn_bench.json"
    outp.write_text(json.dumps({"summary": summary, "rows": results}, indent=2), encoding="utf-8")
    print(f"[wrote] {outp}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
