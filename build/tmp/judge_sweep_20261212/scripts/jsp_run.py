# -*- coding: utf-8 -*-
"""Resumable runner for the 2026-12-12 judge parameter sweep.

One model resident at a time. Every call is appended to raw/ledger_<model>.jsonl
(flush per row, fsync every 50). Restart resumes by call_id. Checkpoint every 250.

Task order is wave-major: 50-pair blocks, and inside a block cell-major. A clock
cut therefore leaves every cell with the same set of completed 50-pair blocks
(plus at most one partial block), which keeps achieved N balanced.

Usage:
  python jsp_run.py --model qwen25-1.5b --port 8100 --conc 10 \
      --deadline 2026-12-12T17:30:00+08:00
"""
import argparse
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import os
import sys
import threading
import time

import pandas as pd
import requests

ROOT = r"E:\079\v6.0Alixander\phoenix\build\tmp\judge_sweep_20261212"
ART = os.path.join(ROOT, "artifacts")
RAW = os.path.join(ROOT, "raw")
CKPT = os.path.join(ROOT, "checkpoints")
LOGS = os.path.join(ROOT, "logs")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import jsp_prompts as P  # noqa: E402

WAVE_PAIRS = 40


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def load_design():
    with open(os.path.join(ART, "design.json"), encoding="utf-8") as fh:
        return json.load(fh)


def ordered_pairs(pairs, per_stratum):
    """Round-robin over the 20 (board x decile) strata by within-stratum md5 rank.

    A prefix of the resulting list therefore contains the same number of pairs
    from every stratum, so a wave-aligned clock cut cannot bias board or decile.
    """
    parts = []
    for (b, d), g in pairs.groupby(["board", "rank_dec"]):
        g = g.assign(h=g.pair_id.map(lambda s: hashlib.md5(s.encode()).hexdigest()))
        g = g.sort_values("h").head(per_stratum)
        g = g.assign(_r=range(len(g)))
        parts.append(g)
    allp = pd.concat(parts)
    out = []
    for r in range(per_stratum):
        layer = allp[allp["_r"] == r].sort_values(["board", "rank_dec"])
        out.append(layer)
    res = pd.concat(out).drop(columns=["h", "_r"]).reset_index(drop=True)
    return res


def build_tasks(design, pairs, model, per_stratum):
    cells = design["cells"]
    pairs = ordered_pairs(pairs, per_stratum)
    cells = [dict(c, cell_id=f"c{i:02d}") for i, c in enumerate(cells)]
    waves = [list(range(i, min(i + WAVE_PAIRS, len(pairs))))
             for i in range(0, len(pairs), WAVE_PAIRS)]
    tasks = []
    for w, idxs in enumerate(waves):
        for c in cells:
            for i in idxs:
                r = pairs.iloc[i]
                for order in ("AB", "BA"):
                    a = r.title_surv if order == "AB" else r.title_non
                    b = r.title_non if order == "AB" else r.title_surv
                    tasks.append(dict(
                        call_id=f"{model}|{c['cell_id']}|{r.pair_id}|{order}",
                        model=model, cell_id=c["cell_id"], wave=w,
                        language=c["language"], rubric=c["rubric"],
                        temperature=float(c["temperature"]), top_p=float(c["top_p"]),
                        repetition_penalty=float(c["repetition_penalty"]),
                        system=c["system"], max_tokens=int(c["max_tokens"]),
                        pair_id=r.pair_id, order=order, board=r.board,
                        rank_dec=int(r.rank_dec), heat_dec=int(r.heat_dec),
                        window=str(r.window), category=str(r.catg_cell),
                        split=str(r.split), title_a=str(a), title_b=str(b),
                        title_surv=str(r.title_surv), title_non=str(r.title_non),
                        slot_a_is_survivor=(order == "AB"),
                        wlen_a=len(str(a)), wlen_b=len(str(b)),
                        wlen_surv=int(r.wlen_surv), wlen_non=int(r.wlen_non),
                        dlen=int(r.wlen_surv) - int(r.wlen_non),
                        dheat=float(r.dheat), drank=float(r.drank),
                        same_date=int(r.same_date), same_hour=int(r.same_hour),
                        same_catg=int(r.same_catg), same_window=int(r.same_window),
                    ))
    return tasks, cells


def correct_value(score_surv):
    """1 correct, 0 wrong, 0.5 tie (score rubric exactly 50); None if unparsed."""
    if score_surv is None:
        return None
    if score_surv > 50:
        return 1.0
    if score_surv < 50:
        return 0.0
    return 0.5


class Runner:
    def __init__(self, model, port, conc, deadline, max_seconds=None, per_stratum=10):
        self.model = model
        self.port = port
        self.conc = conc
        self.deadline = deadline
        self.max_seconds = max_seconds
        self.t0 = time.time()
        self.design = load_design()
        pairs = pd.read_parquet(os.path.join(ART, "pairs200.parquet"))
        self.tasks, self.cells = build_tasks(self.design, pairs, model, per_stratum)
        self.run_pairs = sorted({t["pair_id"] for t in self.tasks})
        self.ledger = os.path.join(RAW, f"ledger_{model}.jsonl")
        with open(os.path.join(ART, f"run_plan_{model}.json"), "w", encoding="utf-8") as fh:
            json.dump(dict(model=model, per_stratum=int(per_stratum),
                           n_pairs=len(self.run_pairs), n_calls=len(self.tasks),
                           wave_pairs=WAVE_PAIRS, pair_ids=self.run_pairs),
                      fh, ensure_ascii=False, indent=1)
        os.makedirs(RAW, exist_ok=True)
        os.makedirs(CKPT, exist_ok=True)
        os.makedirs(LOGS, exist_ok=True)
        self.lock = threading.Lock()
        self.done = self.load_done()
        self.n_new = 0
        self.errors = 0
        self.parse_err = 0
        self.inflight_n = 0

    def load_done(self):
        done = set()
        if not os.path.exists(self.ledger):
            return done
        with open(self.ledger, encoding="utf-8") as fh:
            for line in fh:
                try:
                    done.add(json.loads(line)["call_id"])
                except Exception:  # noqa: BLE001
                    continue
        return done

    def call(self, t):
        user = P.render(t["language"], t["rubric"], t["board"], t["title_a"], t["title_b"])
        msgs = []
        sp = P.system_for(t["system"], t["language"])
        if sp:
            msgs.append({"role": "system", "content": sp})
        msgs.append({"role": "user", "content": user})
        body = {
            "messages": msgs,
            "temperature": t["temperature"],
            "top_p": t["top_p"],
            "max_tokens": t["max_tokens"],
            "repeat_penalty": t["repetition_penalty"],
            "repeat_last_n": -1,
            "stream": False,
        }
        last = ""
        for attempt in range(3):
            t1 = time.time()
            try:
                r = requests.post(f"http://127.0.0.1:{self.port}/v1/chat/completions",
                                  json=body, timeout=120)
                dt_ms = int((time.time() - t1) * 1000)
                if r.status_code != 200:
                    last = f"http_{r.status_code}"
                    time.sleep(1.0 + attempt)
                    continue
                j = r.json()
                out = (j["choices"][0]["message"]["content"] or "").strip()
                u = j.get("usage") or {}
                parsed, score_surv, err = P.parse_answer(
                    out, t["rubric"], t["slot_a_is_survivor"])
                return dict(text=out[:400], parsed=parsed, score_surv=score_surv,
                            parse_err=err, latency_ms=dt_ms,
                            prompt_tokens=u.get("prompt_tokens"),
                            completion_tokens=u.get("completion_tokens"), error="",
                            prompt_chars=len(user) + (len(sp) if sp else 0))
            except Exception as exc:  # noqa: BLE001
                last = f"{type(exc).__name__}: {exc}"[:180]
                time.sleep(1.0 + attempt)
        return dict(text="", parsed=None, score_surv=None, parse_err="",
                    latency_ms=None, prompt_tokens=None, completion_tokens=None,
                    error=last, prompt_chars=len(user))

    def append(self, row):
        line = json.dumps(row, ensure_ascii=False) + "\n"
        with self.lock:
            with open(self.ledger, "a", encoding="utf-8") as fh:
                fh.write(line)
                fh.flush()
                self.n_new += 1
                if self.n_new % 50 == 0:
                    os.fsync(fh.fileno())
            self.done.add(row["call_id"])
            if row.get("error"):
                self.errors += 1
            if row.get("parse_err"):
                self.parse_err += 1
            if self.n_new % 250 == 0:
                self.checkpoint()

    def sha_ledger(self):
        if not os.path.exists(self.ledger):
            return None
        return sha256_file(self.ledger)

    def stats(self):
        n = len(self.done)
        return dict(model=self.model, achieved_n=n, planned_n=len(self.tasks),
                    design_sha256=self.design_sha, n_new=self.n_new,
                    errors=self.errors, parse_errors=self.parse_err,
                    elapsed_min=round((time.time() - self.t0) / 60, 2),
                    rate_per_min=round(self.n_new / max((time.time() - self.t0) / 60, 1e-9), 2),
                    ledger_sha256=self.sha_ledger(),
                    ts=time.strftime("%Y-%m-%dT%H:%M:%S%z"))

    def checkpoint(self, final=False):
        st = self.stats()
        tag = "final" if final else f"{st['achieved_n']:06d}"
        p = os.path.join(CKPT, f"ckpt_{self.model}_{tag}.json")
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(st, fh, indent=1, ensure_ascii=False)
        with open(os.path.join(CKPT, "sha256.txt"), "a", encoding="utf-8") as fh:
            fh.write(f"{st['ledger_sha256']}  {os.path.basename(p)}  n={st['achieved_n']}\n")
        print(f"[ckpt] {self.model} n={st['achieved_n']} rate={st['rate_per_min']}/min "
              f"err={st['errors']} parse={st['parse_errors']}", flush=True)

    def deadline_hit(self):
        if self.max_seconds and time.time() - self.t0 > self.max_seconds:
            return True
        return dt.datetime.now().astimezone() >= self.deadline

    def run(self):
        self.design_sha = sha256_file(os.path.join(ART, "design.json"))
        # server identity check: never write a ledger against the wrong model
        try:
            props = requests.get(f"http://127.0.0.1:{self.port}/props", timeout=15).json()
            served = str(props.get("model_path") or "")
            want = os.path.basename(self.design["models"][self.model]["file"])
            if served and os.path.basename(served).lower() != want.lower():
                print(f"[fatal] port {self.port} serves {served!r} not {want!r}", flush=True)
                sys.exit(2)
            print(f"[server] {self.model} serves {os.path.basename(served)}", flush=True)
        except SystemExit:
            raise
        except Exception as exc:  # noqa: BLE001
            print(f"[warn] identity check: {exc}", flush=True)
        pend = [t for t in self.tasks if t["call_id"] not in self.done]
        print(f"[plan] {self.model} planned={len(self.tasks)} done={len(self.done)} "
              f"pending={len(pend)} cells={len(self.cells)} conc={self.conc}", flush=True)
        if not pend:
            self.checkpoint(final=True)
            return
        ex = cf.ThreadPoolExecutor(max_workers=self.conc)
        inflight = {}
        it = iter(pend)
        exhausted = False
        last_report = time.time()
        while inflight or not exhausted:
            if self.deadline_hit():
                print("[stop] deadline reached; not submitting further calls", flush=True)
                break
            while len(inflight) < self.conc and not exhausted:
                try:
                    t = next(it)
                except StopIteration:
                    exhausted = True
                    break
                inflight[ex.submit(self.call, t)] = t
            if not inflight:
                break
            fin, _ = cf.wait(list(inflight), timeout=5, return_when=cf.FIRST_COMPLETED)
            for fut in fin:
                t = inflight.pop(fut)
                try:
                    res = fut.result()
                except Exception as exc:  # noqa: BLE001
                    res = dict(text="", parsed=None, score_surv=None, parse_err="",
                               latency_ms=None, prompt_tokens=None,
                               completion_tokens=None, error=f"future:{exc}"[:180],
                               prompt_chars=None)
                row = dict(t)
                row.update(res)
                row["correct"] = correct_value(res["score_surv"])
                row["choose_a"] = P.choose_a_from(res["parsed"], t["rubric"])
                row["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
                self.append(row)
            if time.time() - last_report > 120:
                last_report = time.time()
                el = (time.time() - self.t0) / 60
                print(f"[progress] n={len(self.done)} new={self.n_new} "
                      f"elapsed={el:.1f}min rate={self.n_new/max(el,1e-9):.1f}/min "
                      f"err={self.errors} parse_err={self.parse_err}", flush=True)
        ex.shutdown(wait=False)
        self.checkpoint(final=True)
        print(f"[done] {self.model} new={self.n_new} total={len(self.done)}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--conc", type=int, default=10)
    ap.add_argument("--deadline", default="2026-12-12T19:30:00+08:00")
    ap.add_argument("--max-seconds", type=int, default=None)
    ap.add_argument("--pairs-per-stratum", type=int, default=10,
                    help="pairs per (board x rank_decile) stratum; 6 -> 120 pairs")
    a = ap.parse_args()
    dl = dt.datetime.fromisoformat(a.deadline) if a.deadline else dt.datetime.max.astimezone()
    Runner(a.model, a.port, a.conc, dl, a.max_seconds, a.pairs_per_stratum).run()


if __name__ == "__main__":
    main()
