#!/usr/bin/env python3
"""unit_row_rig.py -- offline row-utility rig for Phoenix unit rows (proposal A2).

Drives the patched llama-server ``/phx/generate`` endpoint (isolated port only)
with four payload arms on a deterministic known-answer item bank:

    (a) no_units  -- no context_units at all
    (b) gold      -- K rows derived from THIS item's correct answer
    (c) shuffled  -- K rows derived from ANOTHER item's correct answer (fixed derangement)
    (d) zero      -- K rows of zeros

Rows are 4096-d hidden-space vectors: gold[i] is the last-token hidden state of
``/phx/enc("The answer is: " + answer_i)`` (the strongest un-trained "answer
content" construction available offline; see doc/v10.1/unit_row_utility_rig.md).

Modes
-----
  build-items   deterministic item generation + tokenizer verification
  run           core four-arm run (K=16, prepend), K sweep, or append placement
  determinism   repeat temp-0 requests and compare text byte-for-byte
  analyze       Newcombe / McNemar / bootstrap summary + pre-registered verdict

Safety
------
* Refuses production ports (5096 gateway, 8082/8093/8100 llama-servers,
  5081 frontend, 8110 matrix service) unless explicitly overridden.
* No build, no product source changes, no git.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import random
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "build" / "tmp" / "unit_row_rig"
DEFAULT_SERVER = "http://127.0.0.1:8102"
FORBIDDEN_PORTS = {5096, 8082, 8093, 8100, 5081, 8110}
N_EMBD_8B = 4096
K_PRIMARY = 16
MAX_TOKENS = 2
PRIMARY_GATE_PP = 10.0
HYGIENE_BAND_PP = 5.0
SHUFFLE_BAND_PP = 10.0

# ---------------------------------------------------------------------------
# item bank (deterministic; no outcome-based selection)
# ---------------------------------------------------------------------------

ARB_PREFIXES = ["Zor", "Vel", "Quen", "Drav", "Thal",
                "Orm", "Kae", "Van", "Ser", "Brax"]
ARB_SUFFIXES = ["blax", "mora", "nith", "enok", "ix",
                "und", "ith", "tus", "vor", "il"]

# 110 candidates; the builder keeps the first 100 whose " "+word is <=2 tokens.
ARB_WORDS = [
    "cobalt", "falcon", "granite", "maple", "copper", "silver", "violet",
    "harbor", "meadow", "ember", "quartz", "willow", "raven", "cedar", "amber",
    "onyx", "topaz", "crimson", "indigo", "marble", "basalt", "flint", "hazel",
    "ivory", "jade", "pearl", "coral", "saffron", "azure", "garnet", "opal",
    "agate", "slate", "iron", "nickel", "zinc", "argon", "neon", "xenon",
    "radon", "sable", "heron", "osprey", "kestrel", "cheetah", "panther",
    "jaguar", "ocelot", "lynx", "bison", "walrus", "narwhal", "orca", "mantis",
    "beetle", "hornet", "cicada", "moth", "termite", "spider", "cactus",
    "orchid", "fern", "moss", "thistle", "clover", "tulip", "daisy", "poppy",
    "lotus", "birch", "aspen", "poplar", "alder", "spruce", "larch", "mango",
    "guava", "papaya", "lychee", "almond", "walnut", "pecan", "cashew",
    "ginger", "clove", "nutmeg", "cardamom", "fennel", "sorrel", "rosemary",
    "thyme", "sage", "basil", "oregano", "parsley", "dill", "mint", "chive",
    "cumin", "cinnamon", "paprika", "anise", "caraway", "juniper",
    "safflower", "turmeric", "wasabi", "tamarind", "vanilla",
    # extra short candidates (the builder keeps the first 100 that pass <=2 tokens)
    "silk", "wool", "linen", "cotton", "leather", "glass", "stone", "brick",
    "steel", "brass", "bronze", "chrome", "crystal", "ruby", "diamond",
    "platinum", "titanium", "chalk", "clay", "sand", "salt", "wax", "soap",
    "rope", "twine", "thread", "cloth", "felt", "fur", "bone", "horn",
    "shell", "claw", "wing", "beak", "nest", "hive", "web", "egg", "seed",
    "bud", "stem", "root", "bark", "leaf", "thorn", "vine", "reed", "cane",
    "straw", "hay", "grain", "wheat", "barley", "oats", "rye", "corn",
    "rice", "bean", "pea", "nut", "fig", "plum", "pear", "peach", "cherry",
    "berry", "grape", "melon", "lemon", "lime", "orange", "apple",
]

CAPITALS = [
    ("France", "Paris"), ("Germany", "Berlin"), ("Italy", "Rome"),
    ("Spain", "Madrid"), ("Portugal", "Lisbon"), ("Austria", "Vienna"),
    ("Greece", "Athens"), ("Ireland", "Dublin"), ("Norway", "Oslo"),
    ("Sweden", "Stockholm"), ("Finland", "Helsinki"), ("Poland", "Warsaw"),
    ("Czechia", "Prague"), ("Hungary", "Budapest"), ("Russia", "Moscow"),
    ("Japan", "Tokyo"), ("China", "Beijing"), ("South Korea", "Seoul"),
    ("Thailand", "Bangkok"), ("Egypt", "Cairo"), ("Canada", "Ottawa"),
    ("Australia", "Canberra"), ("Kenya", "Nairobi"), ("Turkey", "Ankara"),
    ("Chile", "Santiago"),
]

SYMBOLS = [
    ("gold", "Au"), ("silver", "Ag"), ("iron", "Fe"), ("copper", "Cu"),
    ("zinc", "Zn"), ("lead", "Pb"), ("tin", "Sn"), ("mercury", "Hg"),
    ("sodium", "Na"), ("potassium", "K"), ("calcium", "Ca"),
    ("magnesium", "Mg"), ("aluminium", "Al"), ("silicon", "Si"),
    ("helium", "He"),
]


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------

def assert_isolated(server: str, allow_production: bool = False) -> None:
    if allow_production:
        return
    port = 80
    try:
        tail = server.rstrip("/").rsplit(":", 1)[-1]
        port = int(tail)
    except ValueError:
        pass
    if port in FORBIDDEN_PORTS:
        raise SystemExit(
            f"refusing to drive production port {port} ({server}); "
            "this rig is isolated-only (see doc/v10.1/unit_row_utility_rig.md)")


def http_json(url: str, payload: dict, timeout: float = 600.0,
              retries: int = 3) -> dict:
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    last_err = None
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(
            url, data=body, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            last_err = f"HTTP {exc.code}: {exc.read()[:300]!r}"
            if exc.code < 500:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            last_err = str(exc)
        time.sleep(1.5 * attempt)
    raise RuntimeError(f"request failed after {retries} attempts: {last_err}")


def tokenize(server: str, text: str, add_special: bool = True) -> list[int]:
    r = http_json(f"{server}/tokenize",
                  {"content": text, "add_special": add_special}, timeout=120)
    return r.get("tokens", [])


def encode(server: str, text: str, add_special: bool = False) -> list[list[float]]:
    r = http_json(f"{server}/phx/enc",
                  {"content": text, "add_special": add_special}, timeout=600)
    return r["hidden"]


def generate(server: str, payload: dict) -> dict:
    return http_json(f"{server}/phx/generate", payload, timeout=900)


# ---------------------------------------------------------------------------
# item generation
# ---------------------------------------------------------------------------

def _unique_arith(rng: random.Random, n: int, used: set[str]) -> list[tuple[str, str]]:
    out = []
    tries = 0
    while len(out) < n and tries < 10000:
        tries += 1
        if len(out) < n // 2:
            kind = "add"
        elif len(out) < int(n * 0.85):
            kind = "sub"
        else:
            kind = "mul"
        if kind == "add":
            a, b = rng.randint(11, 48), rng.randint(11, 48)
            text, ans = f"{a} + {b} = ?", str(a + b)
        elif kind == "sub":
            a = rng.randint(31, 99)
            b = rng.randint(2, a - 1)
            text, ans = f"{a} - {b} = ?", str(a - b)
        else:
            a, b = rng.randint(3, 9), rng.randint(3, 11)
            text, ans = f"{a} * {b} = ?", str(a * b)
        if ans in used:
            continue
        used.add(ans)
        out.append((text, ans))
    if len(out) < n:
        raise SystemExit("arith generator could not find unique answers")
    return out


def build_items(seed: int, server: str | None = None) -> dict:
    rng = random.Random(seed)
    items: list[dict] = []
    used_answers: set[str] = set()

    # --- arbitrary / rows-only: 100 unique entity prompts + unique words ---
    entities = [p + s for p in ARB_PREFIXES for s in ARB_SUFFIXES]
    rng.shuffle(entities)
    word_iter = list(ARB_WORDS)
    rng.shuffle(word_iter)
    picked_words: list[str] = []
    for w in word_iter:
        if w in used_answers:
            continue
        if server is not None:
            try:
                if len(tokenize(server, " " + w, add_special=False)) > 2:
                    continue
            except Exception:
                pass
        picked_words.append(w)
        used_answers.add(w)
        if len(picked_words) == 100:
            break
    if len(picked_words) < 100:
        raise SystemExit(f"only {len(picked_words)} arbitrary words available")
    for i, (ent, word) in enumerate(zip(entities[:100], picked_words)):
        items.append({
            "item_id": f"A{i:03d}",
            "family": "arbitrary",
            "prompt": f"Q: What is the {ent} codeword?\nA: ",
            "answer": word,
            "gold_text": f"The answer is: {word}",
        })

    # --- arithmetic: 60 unique numeric answers in [1, 99] ---
    for i, (text, ans) in enumerate(_unique_arith(rng, 60, used_answers)):
        items.append({
            "item_id": f"B{i:03d}",
            "family": "arith",
            "prompt": f"Q: {text}\nA: ",
            "answer": ans,
            "gold_text": f"The answer is: {ans}",
        })

    # --- factual: 40 single-token answers (25 capitals + 15 symbols) ---
    facts = ([("What is the capital of %s?" % c, a) for c, a in CAPITALS] +
             [("What is the chemical symbol for %s?" % m, a) for m, a in SYMBOLS])
    rng.shuffle(facts)
    nf = 0
    for q, a in facts:
        if a.lower() in used_answers:
            continue
        used_answers.add(a.lower())
        items.append({
            "item_id": f"C{nf:03d}",
            "family": "factual",
            "prompt": f"Q: {q}\nA: ",
            "answer": a,
            "gold_text": f"The answer is: {a}",
        })
        nf += 1
    if nf < 40:
        raise SystemExit(f"only {nf} factual items")

    # --- shuffled derangement: cyclic shift +101 (gcd(101,200)=1) ---
    n = len(items)
    offset = 101
    for i, it in enumerate(items):
        j = (i + offset) % n
        guard = 0
        while items[j]["answer"].lower() == it["answer"].lower() and guard < n:
            j = (j + 1) % n
            guard += 1
        it["shuffled_from"] = items[j]["item_id"]

    # --- tokenizer accounting / construction constraint ---
    for it in items:
        it["prompt_tokens"] = len(tokenize(server, it["prompt"], True)) if server else 0
        it["answer_tokens"] = len(tokenize(server, " " + it["answer"], False)) if server else 0

    return {
        "seed": seed,
        "n": len(items),
        "k_primary": K_PRIMARY,
        "max_tokens": MAX_TOKENS,
        "n_embd": N_EMBD_8B,
        "families": {f: sum(1 for x in items if x["family"] == f)
                     for f in ("arbitrary", "arith", "factual")},
        "items": items,
    }


def load_items(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def save_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False)
    tmp.replace(path)


# ---------------------------------------------------------------------------
# rig core
# ---------------------------------------------------------------------------

class Rig:
    def __init__(self, server: str, items_doc: dict, verbose: bool = True):
        self.server = server.rstrip("/")
        self.items = items_doc["items"]
        self.by_id = {x["item_id"]: x for x in self.items}
        self.verbose = verbose
        self.n_embd = int(items_doc.get("n_embd", N_EMBD_8B))
        self.max_tokens = int(items_doc.get("max_tokens", MAX_TOKENS))
        nl = tokenize(self.server, "\n", add_special=False)
        if len(nl) != 1:
            raise SystemExit(f"cannot resolve single newline token: {nl}")
        self.newline_id = int(nl[0])
        self._gold_cache: dict[str, list[float]] = {}
        self._text_hidden_cache: dict[str, list[list[float]]] = {}
        self._rand_cache: dict[tuple[str, int], list[list[float]]] = {}

    # -- gold vectors -------------------------------------------------------
    def gold_path(self) -> Path:
        key = hashlib.sha256(
            json.dumps({k: self.by_id[k]["gold_text"] for k in sorted(self.by_id)},
                       sort_keys=True).encode()).hexdigest()[:16]
        return WORK / f"gold_vectors_{key}.json.gz"

    def load_gold_cache(self) -> None:
        p = self.gold_path()
        if p.exists():
            with gzip.open(p, "rt", encoding="utf-8") as fh:
                self._gold_cache = json.load(fh)
            if self.verbose:
                print(f"[gold] loaded {len(self._gold_cache)} vectors from {p}")

    def save_gold_cache(self) -> None:
        p = self.gold_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(p, "wt", encoding="utf-8") as fh:
            json.dump(self._gold_cache, fh)

    def gold_vector(self, item_id: str) -> list[float]:
        if item_id not in self._gold_cache:
            it = self.by_id[item_id]
            hidden = encode(self.server, it["gold_text"], add_special=False)
            vec = hiprec(hidden[-1], self.n_embd)
            self._gold_cache[item_id] = vec
            if self.verbose:
                print(f"[gold] encoded {item_id} ({it['answer']!r}) rows={len(hidden)}")
        return self._gold_cache[item_id]

    def ensure_gold(self, item_ids: list[str]) -> None:
        need = set(item_ids) | {self.by_id[i]["shuffled_from"] for i in item_ids}
        todo = [i for i in sorted(need) if i not in self._gold_cache]
        if not todo:
            return
        t0 = time.time()
        for n, iid in enumerate(todo, 1):
            self.gold_vector(iid)
            if n % 20 == 0 or n == len(todo):
                print(f"[gold] {n}/{len(todo)} encoded ({time.time()-t0:.1f}s)")
        self.save_gold_cache()

    def rows_for(self, item_id: str, arm: str, k: int) -> list[list[float]] | None:
        if arm == "no_units":
            return None
        if arm == "zero":
            return [[0.0] * self.n_embd for _ in range(k)]
        if arm == "random_scaled":
            # EXPLORATORY norm-matched control (pre-registered 2026-11-22):
            # random Gaussian rows with no task content, rescaled to the
            # production rowNormTarget (0.55) instead of the degenerate zero
            # vector (norm 0).  Deterministic per item so resume is exact.
            key = (item_id, k)
            if key not in self._rand_cache:
                rng = random.Random(stable_int(item_id + ":random_scaled", 20261122))
                target = 0.55
                rows = []
                for _ in range(k):
                    v = [rng.gauss(0.0, 1.0) for _ in range(self.n_embd)]
                    n = math.sqrt(sum(x * x for x in v)) or 1.0
                    rows.append([round(x * target / n, 6) for x in v])
                self._rand_cache[key] = rows
            return [r[:] for r in self._rand_cache[key]]
        if arm in ("gold_scaled", "gold_norm25"):
            # EXPLORATORY production-norm controls (pre-registered 2026-11-22):
            # the same gold row rescaled to a chosen L2 norm.  "gold_scaled" =
            # the production rowNormTarget 0.55; "gold_norm25" = 2.5 for the
            # dose-response sweep.  Raw gold (norm ~24) is the existing "gold"
            # arm.  Tests whether content decoding survives the gateway scale.
            target = 0.55 if arm == "gold_scaled" else 2.5
            key = (arm, item_id)
            if key not in self._rand_cache:
                vec = self.gold_vector(item_id)
                n = math.sqrt(sum(x * x for x in vec)) or 1.0
                self._rand_cache[key] = [
                    [round(x * target / n, 6) for x in vec]]
            base = self._rand_cache[key][0]
            return [base[:] for _ in range(k)]
        src = item_id if arm == "gold" else self.by_id[item_id]["shuffled_from"]
        vec = self.gold_vector(src)
        return [vec[:] for _ in range(k)]

    # -- payloads -----------------------------------------------------------
    def common(self) -> dict:
        return {
            "max_tokens": self.max_tokens,
            "temperature": 0.0,
            "seed": 0,
            "decode_text": True,
            "return_hidden": False,
            "stop_token_ids": [self.newline_id],
        }

    def payload_prepend(self, item_id: str, arm: str, k: int) -> dict:
        p = self.common()
        p["content"] = self.by_id[item_id]["prompt"]
        rows = self.rows_for(item_id, arm, k)
        if rows is not None:
            p["context_units"] = [{"modality": f"rig-{arm}", "rows": rows}]
        return p

    def text_hidden(self, item_id: str) -> list[list[float]]:
        if item_id not in self._text_hidden_cache:
            it = self.by_id[item_id]
            self._text_hidden_cache[item_id] = [
                hiprec(r, self.n_embd) for r in encode(self.server, it["prompt"], True)]
        return self._text_hidden_cache[item_id]

    def payload_append(self, item_id: str, arm: str, k: int) -> dict:
        p = self.common()
        text = self.text_hidden(item_id)
        rows = self.rows_for(item_id, arm, k) or []
        # rows AFTER the text, then repeat the text tip as the generation start:
        # sequence = [text..., rows..., text_tip] so rows sit immediately before
        # the tip while the tip is still the text state.
        p["hidden"] = [r[:] for r in text] + [r[:] for r in rows] + [text[-1][:]]
        return p

    def payload_tip(self, item_id: str, arm: str, k: int) -> dict:
        """Native server-side placement (vendor patch PHOENIX_UNIT_POSITION).

        Sends the text as ``content`` plus the rows and ``unit_position="tip"``;
        the server itself builds [text..., rows..., text_tip].  This is the
        production seam - no client-side hidden assembly.
        """
        p = self.common()
        p["content"] = self.by_id[item_id]["prompt"]
        rows = self.rows_for(item_id, arm, k)
        if rows is not None:
            p["context_units"] = [{"modality": f"rig-{arm}", "rows": rows}]
            p["unit_position"] = "tip"
        return p


def hiprec(vec: list[float], n_embd: int) -> list[float]:
    if len(vec) != n_embd:
        raise SystemExit(f"row width {len(vec)} != n_embd {n_embd}")
    return [round(float(x), 6) for x in vec]


def cycle_rows(rows: list[list[float]], k: int) -> list[list[float]]:
    if not rows:
        raise SystemExit("cannot cycle empty rows")
    return [rows[i % len(rows)][:] for i in range(k)]


# ---------------------------------------------------------------------------
# scoring
# ---------------------------------------------------------------------------

NUMBER_RE = re.compile(r"-?\d+")
WORD_RE = re.compile(r"[A-Za-z][A-Za-z'\-]*")


def extract_answer(text: str, answer: str) -> str | None:
    first = (text or "").split("\n", 1)[0].strip()
    if not first:
        return None
    if answer.isdigit():
        m = NUMBER_RE.search(first)
        return m.group(0) if m else None
    m = WORD_RE.search(first)
    return m.group(0) if m else None


def is_correct(text: str, answer: str) -> bool:
    got = extract_answer(text, answer)
    return got is not None and got.lower() == answer.lower()


# ---------------------------------------------------------------------------
# runner
# ---------------------------------------------------------------------------

def result_key(r: dict) -> str:
    return f"{r['item_id']}|{r['arm']}|K{r['k']}|{r['placement']}"


def load_done_keys(path: Path) -> set[str]:
    done = set()
    if not path.exists():
        return done
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                done.add(result_key(json.loads(line)))
            except Exception:
                pass
    return done


def run_mode(server: str, items_doc: dict, *, mode: str, out_jsonl: Path,
             arms: list[str], ks: list[int], placement: str,
             subset_indices: list[int] | None = None,
             limit: int | None = None, resume: bool = True,
             run_seed: int = 424242) -> dict:
    rig = Rig(server, items_doc)
    items = list(rig.items)
    if subset_indices is not None:
        items = [items[i] for i in subset_indices if 0 <= i < len(items)]
    if limit:
        items = items[:limit]
    rng = random.Random(run_seed)
    rng.shuffle(items)

    rig.load_gold_cache()
    rig.ensure_gold([x["item_id"] for x in items])

    done = load_done_keys(out_jsonl) if resume else set()
    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    total = len(items) * len(arms) * len(ks)
    n_done = len([k for k in done])
    written = 0
    t0 = time.time()
    failures = 0
    counters: dict[str, list[int]] = {}

    print(f"[run] mode={mode} placement={placement} arms={arms} ks={ks} "
          f"items={len(items)} total_requests={total} resume_done={n_done}")

    with open(out_jsonl, "a", encoding="utf-8") as fh:
        for idx, it in enumerate(items, 1):
            arm_order = list(arms)
            random.Random(stable_int(it["item_id"], run_seed)).shuffle(arm_order)
            for arm in arm_order:
                for k in ks:
                    rec_stub = {"item_id": it["item_id"], "arm": arm,
                                "k": k, "placement": placement}
                    if result_key(rec_stub) in done:
                        continue
                    try:
                        if placement == "prepend":
                            payload = rig.payload_prepend(it["item_id"], arm, k)
                        elif placement == "append":
                            payload = rig.payload_append(it["item_id"], arm, k)
                        elif placement == "tip":
                            payload = rig.payload_tip(it["item_id"], arm, k)
                        else:
                            raise SystemExit(f"unknown placement {placement}")
                        pay_bytes = len(json.dumps(payload, separators=(",", ":")))
                        sw = time.time()
                        resp = generate(rig.server, payload)
                        elapsed_ms = (time.time() - sw) * 1000.0
                    except Exception as exc:
                        failures += 1
                        print(f"[warn] {it['item_id']} {arm} K{k}: {exc}")
                        continue
                    used = int(resp.get("context_units_used", 0))
                    skipped = int(resp.get("context_units_skipped", 0))
                    if placement == "append":
                        # the hidden path carries rows in "hidden"; context_units_used is 0
                        rows_sent = 0 if arm == "no_units" else k
                        valid = True
                        total_positions = len(payload.get("hidden", []))
                    elif placement == "tip":
                        expect = 0 if arm == "no_units" else k
                        rows_sent = expect
                        tip_rep = int(resp.get("unit_tip_repeated", 0))
                        valid = ((used == expect) and (skipped == 0)
                                 and (resp.get("unit_position") == "tip")
                                 and (tip_rep == (1 if expect else 0)))
                        total_positions = it.get("prompt_tokens", 0) + expect + tip_rep
                    else:
                        expect = 0 if arm == "no_units" else k
                        rows_sent = expect
                        valid = (used == expect) and (skipped == 0)
                        total_positions = it.get("prompt_tokens", 0) + expect
                    rec = {
                        **rec_stub,
                        "family": it["family"],
                        "text": resp.get("text", ""),
                        "correct": is_correct(resp.get("text", ""), it["answer"]),
                        "context_units_used": used,
                        "context_units_skipped": skipped,
                        "unit_position": resp.get("unit_position"),
                        "unit_tip_repeated": int(resp.get("unit_tip_repeated", 0)),
                        "rows_sent": rows_sent,
                        "rows_valid": valid,
                        "n_tokens": resp.get("n_tokens", 0),
                        "elapsed_ms": round(elapsed_ms, 1),
                        "payload_bytes": pay_bytes,
                        "prompt_tokens": it.get("prompt_tokens", 0),
                        "answer_tokens": it.get("answer_tokens", 0),
                        "displaced_prompt_tokens": 0 if arm == "no_units" else k,
                        "total_positions": total_positions,
                        "ts": round(time.time(), 1),
                    }
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    fh.flush()
                    written += 1
                    c = counters.setdefault(arm, [0, 0])
                    c[0] += int(rec["correct"])
                    c[1] += 1
                    if written % 20 == 0 or written == total - n_done:
                        el = time.time() - t0
                        rate = written / el if el > 0 else 0
                        remain = (total - n_done - written) / rate if rate > 0 else 0
                        accs = " ".join(f"{a}={c[0]}/{c[1]}" for a, c in
                                        sorted(counters.items()))
                        print(f"[run] {written}/{total - n_done} new "
                              f"({el:.0f}s, {rate:.2f}/s, eta {remain:.0f}s) {accs}")
    if failures:
        print(f"[run] WARNING failures={failures}")
    return {"written": written, "failures": failures, "out": str(out_jsonl)}


def stable_int(text: str, seed: int) -> int:
    h = hashlib.sha256(f"{seed}:{text}".encode()).hexdigest()
    return int(h[:8], 16)


# ---------------------------------------------------------------------------
# statistics
# ---------------------------------------------------------------------------

Z95 = 1.959963984540054


def wilson(k: int, n: int, z: float = Z95) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = k / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, center - half), min(1.0, center + half)


def newcombe_diff(k1: int, n1: int, k2: int, n2: int) -> tuple[float, float]:
    """Newcombe hybrid score CI (method 10) for p1 - p2 (unpaired)."""
    if n1 == 0 or n2 == 0:
        return 0.0, 0.0
    p1, p2 = k1 / n1, k2 / n2
    l1, u1 = wilson(k1, n1)
    l2, u2 = wilson(k2, n2)
    d = p1 - p2
    lo = d - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2)
    hi = d + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2)
    return lo, hi


def mcnemar_exact(b: int, c: int) -> float:
    n = b + c
    if n == 0:
        return 1.0
    kk = min(b, c)
    tail = sum(math.comb(n, i) for i in range(kk + 1)) / (2 ** n)
    return min(1.0, 2.0 * tail)


def paired_bootstrap(a: list[int], b: list[int], n_boot: int = 10000,
                     seed: int = 12345) -> tuple[float, float]:
    if len(a) != len(b) or not a:
        return 0.0, 0.0
    rng = random.Random(seed)
    n = len(a)
    diffs = []
    for _ in range(n_boot):
        sa = sb = 0
        for _ in range(n):
            i = rng.randrange(n)
            sa += a[i]
            sb += b[i]
        diffs.append((sa - sb) / n)
    diffs.sort()
    lo = diffs[int(0.025 * n_boot)]
    hi = diffs[min(n_boot - 1, int(0.975 * n_boot))]
    return lo, hi


def paired_stats(pairs: list[tuple[int, int]]) -> dict:
    """pairs: list of (correct_arm1, correct_arm2)."""
    n = len(pairs)
    both = sum(1 for a, b in pairs if a and b)
    b01 = sum(1 for a, b in pairs if (not a) and b)   # arm2 right, arm1 wrong
    b10 = sum(1 for a, b in pairs if a and (not b))   # arm1 right, arm2 wrong
    p_bs_lo, p_bs_hi = paired_bootstrap([a for a, _ in pairs],
                                       [b for _, b in pairs])
    return {
        "n": n,
        "mcnemar_exact_p": mcnemar_exact(b10, b01),
        "paired_bootstrap_ci95_pp": [p_bs_lo * 100.0, p_bs_hi * 100.0],
        "discordant_arm1_only": b10,
        "discordant_arm2_only": b01,
        "both_correct": both,
    }


# ---------------------------------------------------------------------------
# analysis
# ---------------------------------------------------------------------------

def read_results(paths: list[Path]) -> list[dict]:
    recs = []
    for p in paths:
        if not p.exists():
            continue
        with open(p, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        recs.append(json.loads(line))
                    except Exception:
                        pass
    return recs


def arm_table(recs: list[dict], *, placement: str, k: int,
              families: set[str] | None = None) -> dict[str, dict]:
    sel = [r for r in recs if r["placement"] == placement and r["k"] == k]
    if families:
        sel = [r for r in sel if r["family"] in families]
    by_item: dict[str, dict[str, bool]] = {}
    for r in sel:
        by_item.setdefault(r["item_id"], {})[r["arm"]] = bool(r["correct"])
    arms = sorted({r["arm"] for r in sel})
    out = {}
    for arm in arms:
        vals = [v[arm] for v in by_item.values() if arm in v]
        out[arm] = {"correct": sum(vals), "n": len(vals),
                    "acc": (sum(vals) / len(vals)) if vals else 0.0}
    return out


def pair_arms(by_item: dict[str, dict[str, bool]], arm1: str, arm2: str):
    pairs = []
    for v in by_item.values():
        if arm1 in v and arm2 in v:
            pairs.append((int(v[arm1]), int(v[arm2])))
    return pairs


def analyze(items_doc: dict, recs: list[dict]) -> dict:
    items = items_doc["items"]
    families = {it["item_id"]: it["family"] for it in items}
    n_embd = int(items_doc.get("n_embd", N_EMBD_8B))

    by_item: dict[str, dict[str, bool]] = {}
    for r in recs:
        if r["placement"] == "prepend" and r["k"] == K_PRIMARY:
            by_item.setdefault(r["item_id"], {})[r["arm"]] = bool(r["correct"])

    def table(pred) -> dict:
        sub = {i: v for i, v in by_item.items() if pred(i)}
        arms = sorted({a for v in sub.values() for a in v})
        res = {}
        for arm in arms:
            vals = [v[arm] for v in sub.values() if arm in v]
            res[arm] = {"correct": sum(vals), "n": len(vals),
                        "acc_pct": round(100.0 * sum(vals) / len(vals), 2)
                        if vals else None}
        return {"n_items": len(sub), "arms": res, "by_item": sub}

    full = table(lambda i: True)
    per_family = {}
    for fam in ("arbitrary", "arith", "factual"):
        per_family[fam] = table(lambda i, f=fam: families.get(i) == f)

    def pair_report(t: dict, a1: str, a2: str) -> dict:
        pairs = []
        for v in t["by_item"].values():
            if a1 in v and a2 in v:
                pairs.append((int(v[a1]), int(v[a2])))
        n = len(pairs)
        k1 = sum(g for g, _ in pairs)
        k2 = sum(s for _, s in pairs)
        diff = (k1 - k2) / n * 100.0 if n else 0.0
        lo, hi = newcombe_diff(k1, n, k2, n)
        out = {
            "n": n, "acc_%s_pct" % a1: round(100.0 * k1 / n, 2) if n else None,
            "acc_%s_pct" % a2: round(100.0 * k2 / n, 2) if n else None,
            "diff_pp": round(diff, 2),
            "newcombe_ci95_pp": [round(lo * 100, 2), round(hi * 100, 2)],
            "ci_lower_gt_zero": bool(lo > 0),
        }
        out.update(paired_stats(pairs))
        return out

    primary = {
        "n_items": full["n_items"],
        "accuracy": {a: v for a, v in full["arms"].items()},
        "gold_minus_shuffled": pair_report(full, "gold", "shuffled"),
        "zero_minus_no_units": pair_report(full, "zero", "no_units"),
        "shuffled_minus_no_units": pair_report(full, "shuffled", "no_units"),
        "gold_minus_no_units": pair_report(full, "gold", "no_units"),
    }

    rows_only = {
        "subset": "arbitrary",
        "n_items": per_family["arbitrary"]["n_items"],
        "accuracy": per_family["arbitrary"]["arms"],
        "gold_minus_shuffled": pair_report(per_family["arbitrary"], "gold", "shuffled"),
        "zero_minus_no_units": pair_report(per_family["arbitrary"], "zero", "no_units"),
    }

    # K sweep / placement use the pre-registered 50-item subset (indices 0,4,...)
    subset_ids = {items[i]["item_id"] for i in range(0, len(items), 4)}

    # Fair K comparison: only items present for *every* K (the K sweep may be
    # partial and K=16 comes from the full core run).
    ks = sorted({r["k"] for r in recs if r["placement"] == "prepend"})
    k_ids = {k: {r["item_id"] for r in recs
                 if r["placement"] == "prepend" and r["k"] == k} for k in ks}
    common_k = set.intersection(*k_ids.values()) if k_ids else set()
    common_k &= subset_ids

    # K sweep (same item set for every K, including K=16)
    k_sweep = {}
    for k in ks:
        sub = {}
        for r in recs:
            if (r["placement"] == "prepend" and r["k"] == k
                    and r["item_id"] in common_k):
                sub.setdefault(r["item_id"], {})[r["arm"]] = bool(r["correct"])
        if sub:
            k_sweep[str(k)] = pair_report({"by_item": sub, "n_items": len(sub)},
                                          "gold", "shuffled")

    # same K sweep restricted to the rows-only family (the informative subset)
    k_sweep_rows_only = {}
    for k in ks:
        sub = {}
        for r in recs:
            if (r["placement"] == "prepend" and r["k"] == k
                    and r["item_id"] in common_k
                    and r["family"] == "arbitrary"):
                sub.setdefault(r["item_id"], {})[r["arm"]] = bool(r["correct"])
        if sub:
            k_sweep_rows_only[str(k)] = pair_report(
                {"by_item": sub, "n_items": len(sub)}, "gold", "shuffled")

    # placement (append vs prepend, K=16, items present in both placements)
    pl_ids = {pl: {r["item_id"] for r in recs
                   if r["placement"] == pl and r["k"] == K_PRIMARY}
              for pl in ("prepend", "append")}
    common_pl = set.intersection(*pl_ids.values()) if all(pl_ids.values()) else set()
    common_pl &= subset_ids
    placement = {}
    for pl in ("prepend", "append"):
        sub = {}
        for r in recs:
            if (r["placement"] == pl and r["k"] == K_PRIMARY
                    and r["item_id"] in common_pl):
                sub.setdefault(r["item_id"], {})[r["arm"]] = bool(r["correct"])
        if sub:
            arms_acc = {}
            for arm in sorted({a for v in sub.values() for a in v}):
                vals = [v[arm] for v in sub.values() if arm in v]
                arms_acc[arm] = {
                    "correct": sum(vals), "n": len(vals),
                    "acc_pct": round(100.0 * sum(vals) / len(vals), 2) if vals else None}
            placement[pl] = {
                "n_items": len(sub),
                "accuracy": arms_acc,
                "gold_minus_shuffled": pair_report(
                    {"by_item": sub, "n_items": len(sub)}, "gold", "shuffled"),
            }
    if "prepend" in placement and "append" in placement:
        prep = {}
        app = {}
        for r in recs:
            if r["k"] != K_PRIMARY or r["item_id"] not in common_pl:
                continue
            if r["placement"] == "prepend" and r["arm"] == "gold":
                prep[r["item_id"]] = bool(r["correct"])
            if r["placement"] == "append" and r["arm"] == "gold":
                app[r["item_id"]] = bool(r["correct"])
        common = sorted(set(prep) & set(app))
        pairs = [(int(prep[i]), int(app[i])) for i in common]
        n = len(pairs)
        if n:
            k1 = sum(a for a, _ in pairs)
            k2 = sum(b for _, b in pairs)
            lo, hi = newcombe_diff(k2, n, k1, n)
            placement["append_minus_prepend_gold"] = {
                "n": n,
                "prepend_gold_acc_pct": round(100.0 * k1 / n, 2),
                "append_gold_acc_pct": round(100.0 * k2 / n, 2),
                "diff_pp": round((k2 - k1) / n * 100.0, 2),
                "newcombe_ci95_pp": [round(lo * 100, 2), round(hi * 100, 2)],
            }

    # placement restricted to the rows-only family
    placement_rows_only = {}
    for pl in ("prepend", "append"):
        sub = {}
        for r in recs:
            if (r["placement"] == pl and r["k"] == K_PRIMARY
                    and r["item_id"] in common_pl
                    and r["family"] == "arbitrary"):
                sub.setdefault(r["item_id"], {})[r["arm"]] = bool(r["correct"])
        if sub:
            placement_rows_only[pl] = pair_report(
                {"by_item": sub, "n_items": len(sub)}, "gold", "shuffled")

    # accounting
    def agg(rs):
        if not rs:
            return {}
        def q(vals, p):
            vals = sorted(vals)
            return vals[min(len(vals) - 1, int(p * len(vals)))]
        return {
            "n_requests": len(rs),
            "context_units_used_mean": round(sum(r["context_units_used"] for r in rs) / len(rs), 2),
            "rows_sent_mean": round(sum(r.get("rows_sent", 0) for r in rs) / len(rs), 2),
            "context_units_skipped_total": sum(r["context_units_skipped"] for r in rs),
            "rows_valid_rate": round(sum(1 for r in rs if r.get("rows_valid")) / len(rs), 4),
            "payload_bytes_mean": int(sum(r["payload_bytes"] for r in rs) / len(rs)),
            "payload_bytes_p95": int(q([r["payload_bytes"] for r in rs], 0.95)),
            "elapsed_ms_mean": round(sum(r["elapsed_ms"] for r in rs) / len(rs), 1),
            "elapsed_ms_p95": int(q([r["elapsed_ms"] for r in rs], 0.95)),
            "prompt_tokens_mean": round(sum(r["prompt_tokens"] for r in rs) / len(rs), 1),
            "total_positions_mean": round(sum(r["total_positions"] for r in rs) / len(rs), 1),
        }

    accounting = {}
    for arm in ("no_units", "gold", "shuffled", "zero"):
        rs = [r for r in recs if r["placement"] == "prepend" and
              r["k"] == K_PRIMARY and r["arm"] == arm]
        if rs:
            accounting[arm] = agg(rs)
    for pl in ("append",):
        rs = [r for r in recs if r["placement"] == pl]
        if rs:
            accounting[pl] = agg(rs)

    # exploratory construction diagnostics (clearly NOT part of the frozen test)
    diag = {}
    diag_ids = {r["item_id"] for r in recs if r["placement"] == "diag"}
    if diag_ids:
        base = {}
        for arm in ("no_units", "gold"):
            base[arm] = {}
            for r in recs:
                if (r["placement"] == "prepend" and r["k"] == K_PRIMARY
                        and r["arm"] == arm and r["item_id"] in diag_ids):
                    base[arm][r["item_id"]] = bool(r["correct"])
        for arm in ("text_answer", "text_entity", "prompt_tip", "sentence_cycle"):
            rs = [r for r in recs if r["placement"] == "diag" and r["arm"] == arm]
            if not rs:
                continue
            ids = [r["item_id"] for r in rs]
            corr = sum(bool(r["correct"]) for r in rs)
            entry = {"n": len(rs), "correct": corr,
                     "acc_pct": round(100.0 * corr / len(rs), 2), "items": ids}
            for b in ("no_units", "gold"):
                if base[b]:
                    common = [i for i in ids if i in base[b]]
                    if common:
                        entry[f"{b}_acc_pct_same_items"] = round(
                            100.0 * sum(int(base[b][i]) for i in common) / len(common), 2)
            diag[arm] = entry

    # verdict (pre-registered rules)
    gs = primary["gold_minus_shuffled"]
    zn = primary["zero_minus_no_units"]
    sn = primary["shuffled_minus_no_units"]
    primary_pass = (gs["diff_pp"] is not None and gs["diff_pp"] >= PRIMARY_GATE_PP
                    and gs["newcombe_ci95_pp"][0] > 0)
    hygiene_pass = (zn["diff_pp"] is not None and
                    -HYGIENE_BAND_PP <= zn["diff_pp"] <= HYGIENE_BAND_PP)
    if not primary_pass:
        decision = "ROWS_CARRY_NO_USABLE_SIGNAL"
        text = ("acc(gold)-acc(shuffled) < +10 pp or Newcombe 95% lower <= 0: rows carry no "
                "usable content signal in this implementation; the 102-min A1 A/B is gated "
                "behind a redesign (A4 projector / trained soft-prefix).")
    elif not hygiene_pass:
        decision = "SIGNAL_BUT_POSITION_CONFOUND"
        text = ("gold beats shuffled but zero-rows differ from no-units by >5 pp: the extra "
                "positions themselves perturb generation, so the gain cannot be attributed to "
                "row content until A3 (placement/shape) is run.")
    else:
        decision = "ROWS_CARRY_USABLE_SIGNAL"
        text = ("gold beats shuffled by >= +10 pp with Newcombe lower > 0 and zero-rows are "
                "within +/-5 pp of no-units: rows can steer content; A1 production A/B is "
                "justified.")

    # exploratory A3 placement finding (does not modify the frozen primary rule)
    placement_finding = {}
    if "append" in placement:
        pl = placement["append"]["gold_minus_shuffled"]
        ro = placement_rows_only.get("append")
        ap = placement.get("append_minus_prepend_gold")
        passed = bool(
            ro and ro["diff_pp"] >= PRIMARY_GATE_PP
            and ro["newcombe_ci95_pp"][0] > 0
            and ap and ap["diff_pp"] >= PRIMARY_GATE_PP
            and ap["newcombe_ci95_pp"][0] > 0)
        placement_finding = {
            "overall_append_gold_minus_shuffled": pl,
            "rows_only_append_gold_minus_shuffled": ro,
            "append_minus_prepend_gold": ap,
            "append_pass": passed,
            "placement_decision": ("APPEND_BEFORE_TIP_RESCUES_SIGNAL" if passed
                                   else "NO_PLACEMENT_RESCUE"),
            "note": ("exploratory A3 arm, simulated via the patched server's hidden input; "
                     "does not change the pre-registered prepend primary verdict"),
        }
    failures = [r for r in recs if not r.get("rows_valid", True) and r["arm"] != "no_units"]
    invalid = {
        "n_bad_unit_rows": len(failures),
        "bad_rate": round(len(failures) / max(1, len(recs)), 4),
        "run_invalid": bool(len(failures) / max(1, len(recs)) > 0.01),
    }

    return {
        "meta": {
            "items_seed": items_doc.get("seed"),
            "n_items": items_doc.get("n"),
            "families": items_doc.get("families"),
            "k_primary": K_PRIMARY,
            "n_embd": n_embd,
            "protocol": "doc/v10.1/unit_row_utility_rig.md (frozen before run)",
        },
        "primary": primary,
        "by_family": {f: {"n_items": t["n_items"], "accuracy": t["arms"],
                          "gold_minus_shuffled": pair_report(t, "gold", "shuffled")}
                      for f, t in per_family.items()},
        "rows_only_subset": rows_only,
        "k_sweep": k_sweep,
        "k_sweep_rows_only": k_sweep_rows_only,
        "placement": placement,
        "placement_rows_only": placement_rows_only,
        "accounting": accounting,
        "diagnostic": diag,
        "invalid": invalid,
        "verdict": {
            "primary_pass": primary_pass,
            "hygiene_pass": hygiene_pass,
            "decision": decision,
            "text": text,
            "gates": {
                "gold_minus_shuffled_pp_ge": PRIMARY_GATE_PP,
                "newcombe_ci_lower_gt_zero": gs["newcombe_ci95_pp"][0] > 0,
                "zero_minus_no_units_within_pp": HYGIENE_BAND_PP,
                "shuffled_minus_no_units_observed_pp": sn["diff_pp"],
            },
            "placement_finding": placement_finding,
        },
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="A2 unit-row utility rig")
    sub = ap.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build-items")
    b.add_argument("--seed", type=int, default=20261121)
    b.add_argument("--server", default=None)
    b.add_argument("--out", default=str(WORK / "items.json"))

    r = sub.add_parser("run")
    r.add_argument("--server", default=DEFAULT_SERVER)
    r.add_argument("--items", default=str(WORK / "items.json"))
    r.add_argument("--mode", choices=["core", "ksweep", "placement"], default="core")
    r.add_argument("--arms", default=None)
    r.add_argument("--ks", default=None)
    r.add_argument("--placement", default="prepend")
    r.add_argument("--subset", default=None,
                   help="explicit item indices, comma separated")
    r.add_argument("--subset-stride", type=int, default=None,
                   help="every Nth item by index (0, N, 2N, ...)")
    r.add_argument("--limit", type=int, default=None)
    r.add_argument("--out-jsonl", default=None)
    r.add_argument("--no-resume", action="store_true")
    r.add_argument("--run-seed", type=int, default=424242)

    d = sub.add_parser("determinism")
    d.add_argument("--server", default=DEFAULT_SERVER)
    d.add_argument("--items", default=str(WORK / "items.json"))
    d.add_argument("--n", type=int, default=5)
    d.add_argument("--out", default=str(WORK / "determinism.json"))

    dg = sub.add_parser("diagnose")
    dg.add_argument("--server", default=DEFAULT_SERVER)
    dg.add_argument("--items", default=str(WORK / "items.json"))
    dg.add_argument("--n", type=int, default=20)
    dg.add_argument("--family", default="arbitrary")
    dg.add_argument("--out-jsonl", default=str(WORK / "results_diag.jsonl"))

    a = sub.add_parser("analyze")
    a.add_argument("--items", default=str(WORK / "items.json"))
    a.add_argument("--results", nargs="+", required=True)
    a.add_argument("--out", default=str(WORK / "summary.json"))

    args = ap.parse_args(argv)
    WORK.mkdir(parents=True, exist_ok=True)

    if args.cmd == "build-items":
        doc = build_items(args.seed, args.server)
        save_json(Path(args.out), doc)
        print(f"[items] wrote {doc['n']} items to {args.out} "
              f"families={doc['families']}")
        for fam in ("arbitrary", "arith", "factual"):
            xs = [x for x in doc["items"] if x["family"] == fam]
            print(f"  {fam}: {len(xs)} (prompt_tokens "
                  f"{min(x['prompt_tokens'] for x in xs)}-{max(x['prompt_tokens'] for x in xs)}, "
                  f"answer_tokens {min(x['answer_tokens'] for x in xs)}-"
                  f"{max(x['answer_tokens'] for x in xs)})")
        return 0

    if args.cmd == "run":
        assert_isolated(args.server)
        doc = load_items(Path(args.items))
        if args.mode == "core":
            arms = ["no_units", "gold", "shuffled", "zero"]
            ks = [K_PRIMARY]
            subset = None
            out = Path(args.out_jsonl or WORK / "results_core.jsonl")
        elif args.mode == "ksweep":
            arms = ["gold", "shuffled"]
            ks = [4, 8, 64]
            subset = list(range(0, 200, 4))
            out = Path(args.out_jsonl or WORK / "results_ksweep.jsonl")
        else:  # placement
            arms = ["gold", "shuffled"]
            ks = [K_PRIMARY]
            subset = list(range(0, 200, 4))
            out = Path(args.out_jsonl or WORK / "results_placement.jsonl")
        if args.arms:
            arms = [x.strip() for x in args.arms.split(",") if x.strip()]
        if args.ks:
            ks = [int(x) for x in args.ks.split(",") if x.strip()]
        if args.subset:
            subset = [int(x) for x in args.subset.split(",") if x.strip()]
        elif args.subset_stride:
            subset = list(range(0, 200, args.subset_stride))
        res = run_mode(args.server, doc, mode=args.mode, out_jsonl=out,
                       arms=arms, ks=ks, placement=args.placement,
                       subset_indices=subset, limit=args.limit,
                       resume=not args.no_resume, run_seed=args.run_seed)
        print(json.dumps(res))
        return 0

    if args.cmd == "diagnose":
        assert_isolated(args.server)
        doc = load_items(Path(args.items))
        rig = Rig(args.server, doc)
        sel = [x for x in doc["items"] if x["family"] == args.family][:args.n]
        if not sel:
            raise SystemExit(f"no items in family {args.family}")
        rig.load_gold_cache()
        rig.ensure_gold([x["item_id"] for x in sel])
        out = Path(args.out_jsonl)
        out.parent.mkdir(parents=True, exist_ok=True)
        done = load_done_keys(out)
        arms = ["text_answer", "text_entity", "prompt_tip", "sentence_cycle"]
        t0 = time.time()
        with open(out, "a", encoding="utf-8") as fh:
            for it in sel:
                for arm in arms:
                    stub = {"item_id": it["item_id"], "arm": arm,
                            "k": K_PRIMARY, "placement": "diag"}
                    if result_key(stub) in done:
                        continue
                    p = rig.common()
                    if arm == "text_answer":
                        p["content"] = ("Context: the answer is "
                                        + it["answer"] + ".\n" + it["prompt"])
                    elif arm == "text_entity":
                        m = re.search(r"What is the (\w+) codeword\?",
                                      it["prompt"])
                        ent = m.group(1) if m else "entity"
                        p["content"] = (f"The {ent} codeword is "
                                        + it["answer"] + ".\n" + it["prompt"])
                    elif arm == "prompt_tip":
                        tip = hiprec(encode(rig.server, it["prompt"], True)[-1],
                                     rig.n_embd)
                        p["content"] = it["prompt"]
                        p["context_units"] = [{
                            "modality": "diag-prompt-tip",
                            "rows": [tip[:] for _ in range(K_PRIMARY)]}]
                    else:  # sentence_cycle
                        seq = [hiprec(r, rig.n_embd) for r in
                               encode(rig.server, it["gold_text"], False)]
                        p["content"] = it["prompt"]
                        p["context_units"] = [{
                            "modality": "diag-sentence-cycle",
                            "rows": cycle_rows(seq, K_PRIMARY)}]
                    pay_bytes = len(json.dumps(p, separators=(",", ":")))
                    sw = time.time()
                    try:
                        resp = generate(rig.server, p)
                    except Exception as exc:
                        print(f"[warn] {it['item_id']} {arm}: {exc}")
                        continue
                    elapsed_ms = (time.time() - sw) * 1000.0
                    used = int(resp.get("context_units_used", 0))
                    rec = {
                        **stub, "family": it["family"],
                        "text": resp.get("text", ""),
                        "correct": is_correct(resp.get("text", ""), it["answer"]),
                        "context_units_used": used,
                        "context_units_skipped": int(resp.get("context_units_skipped", 0)),
                        "rows_valid": (used == 0 if arm in ("text_answer", "text_entity") else used == K_PRIMARY),
                        "n_tokens": resp.get("n_tokens", 0),
                        "elapsed_ms": round(elapsed_ms, 1),
                        "payload_bytes": pay_bytes,
                        "prompt_tokens": it.get("prompt_tokens", 0),
                        "answer_tokens": it.get("answer_tokens", 0),
                        "displaced_prompt_tokens": 0 if arm in ("text_answer", "text_entity") else K_PRIMARY,
                        "total_positions": it.get("prompt_tokens", 0) + (0 if arm in ("text_answer", "text_entity") else K_PRIMARY),
                        "ts": round(time.time(), 1),
                    }
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    fh.flush()
                    print(f"[diag] {it['item_id']} {arm} used={used} "
                          f"text=[{rec['text'].replace(chr(10), ' ')}]")
        print(f"[diag] done in {time.time()-t0:.0f}s -> {out}")
        return 0

    if args.cmd == "determinism":
        assert_isolated(args.server)
        doc = load_items(Path(args.items))
        rig = Rig(args.server, doc)
        out = {"n": args.n, "items": []}
        for it in doc["items"][:args.n]:
            p = rig.payload_prepend(it["item_id"], "no_units", 0)
            r1 = generate(rig.server, p).get("text", "")
            r2 = generate(rig.server, p).get("text", "")
            out["items"].append({"item_id": it["item_id"], "text1": r1,
                                 "text2": r2, "identical": r1 == r2})
        out["all_identical"] = all(x["identical"] for x in out["items"])
        save_json(Path(args.out), out)
        print(json.dumps(out, indent=1, ensure_ascii=False))
        return 0

    if args.cmd == "analyze":
        doc = load_items(Path(args.items))
        recs = read_results([Path(x) for x in args.results])
        summary = analyze(doc, recs)
        summary["results_files"] = [str(x) for x in args.results]
        summary["n_records"] = len(recs)
        save_json(Path(args.out), summary)
        print(json.dumps(summary["verdict"], indent=1, ensure_ascii=False))
        print(f"[analyze] wrote {args.out} ({len(recs)} records)")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
