#!/usr/bin/env python3
"""Fail-closed experiment invariant checker for Phoenix (v10.1, I1 + I10 + I7/I8).

Reads the artifacts an experiment already writes (logs, summary/result JSON,
tick tables, provenance records) and decides whether the result is readable at
all.  It never runs an experiment, never touches :5096/llama-servers, never
builds, and never writes outside the directory named by --json.

Design rules (from doc/v10.1/metric_integrity_ideas.md):
  P1  assert the causal chain at its last link (far-side counters);
  P2  our own "delivered" line is a claim, not a measurement;
  P5  every gate has a known-bad fixture (tools/incident_replay.py);
  P6  missing / unparseable / ambiguous => invalid, not OK;
  P8  the checker is versioned and its own fixtures are replayed.

Verdicts:
  valid    - no fail
  warning  - only warning-severity failures (read, but explain)
  invalid  - at least one invalid-severity failure (do not quote the result)

Exit codes: 0 valid, 1 warning, 2 invalid, 3 usage/internal error.

The three hard gates (used when the calibration suite cannot reach its target)
are available with --ruleset hard:
  delivery.far_side_zero        rows attempted but the far-side counter is 0
  build.stale_binary            source newer than the binary that produced data
  provenance.image_mismatch     recorded binary sha != actual process image sha
  selfmod.noop_scored           a zero-effect node scored above zero
"""

from __future__ import annotations

import argparse
import csv
import datetime as _dt
import hashlib
import json
import math
import os
import re
import subprocess
import sys
from collections import OrderedDict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from statistics import NormalDist
from typing import Any, Iterable, Iterator, Optional, Sequence

SCHEMA = "phoenix.experiment_invariants/1"
CHECKER_VERSION = "1.0.0"
REPO_ROOT = Path(__file__).resolve().parent.parent
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
HARD_RULES = {
    "delivery.far_side_zero",
    "build.stale_binary",
    "provenance.image_mismatch",
    "provenance.binary_file_mismatch",
    "selfmod.noop_scored",
}
CLASS_ALIASES = {
    "rows": "delivery",
    "delivery": "delivery",
    "quality": "quality_ab",
    "ab": "quality_ab",
    "quality_ab": "quality_ab",
    "build": "build",
    "test": "test",
    "tests": "test",
    "representation": "representation",
    "rig": "representation",
    "config": "config",
    "reliability": "reliability",
    "soak": "reliability",
    "selfmod": "selfmod",
}
TEXT_EXTS = {
    ".log", ".txt", ".json", ".jsonl", ".csv", ".md", ".out", ".err",
    ".yaml", ".yml", ".ini", ".cfg", ".tsv", ".jsonc",
}
SKIP_EXTS = {
    ".exe", ".dll", ".pdb", ".map", ".npz", ".npy", ".gz", ".zip", ".7z",
    ".sqlite", ".sqlite-wal", ".sqlite-shm", ".db", ".bin", ".onnx", ".gguf",
    ".f32", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".wav", ".mp4", ".avi",
    ".mov", ".pyc", ".obj", ".o", ".lib", ".exp", ".ilk", ".rsp", ".tar",
    ".whl", ".so", ".dylib", ".nupkg",
}
MAX_TEXT_FILE = 16 * 1024 * 1024
MAX_TOTAL_TEXT = 64 * 1024 * 1024
DEFAULT_PROMPT_CAP = 64 * 1024
DEFAULT_UNIT_CAP = 1024 * 1024
DEFAULT_STATUS_CAP = 256 * 1024


# ---------------------------------------------------------------------------
# Small utilities
# ---------------------------------------------------------------------------

_FILE_HASH_CACHE: dict[str, str] = {}


def sha256_file(path: Path) -> str:
    key = str(path.resolve())
    if key in _FILE_HASH_CACHE:
        return _FILE_HASH_CACHE[key]
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    digest = h.hexdigest()
    _FILE_HASH_CACHE[key] = digest
    return digest


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def norm_sha(value: Any) -> Optional[str]:
    if value is None:
        return None
    s = str(value).strip().lower()
    if not s:
        return None
    return s


def safe_int(value: Any) -> Optional[int]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    try:
        return int(float(str(value).strip()))
    except Exception:
        return None


def safe_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(str(value).strip())
    except Exception:
        return None


def first_int(obj: dict, keys: Sequence[str]) -> Optional[int]:
    for key in keys:
        if key in obj:
            value = safe_int(obj.get(key))
            if value is not None:
                return value
    return None


def first_float(obj: dict, keys: Sequence[str]) -> Optional[float]:
    for key in keys:
        if key in obj:
            value = safe_float(obj.get(key))
            if value is not None:
                return value
    return None


def parse_ts(value: Any) -> Optional[_dt.datetime]:
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    # compact 20261121T184000+0800 / 20261121T184000Z
    for fmt in (
        "%Y%m%dT%H%M%S%z", "%Y%m%dT%H%M%S", "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d",
    ):
        try:
            return _dt.datetime.strptime(s, fmt)
        except Exception:
            pass
    try:
        return _dt.datetime.fromisoformat(s)
    except Exception:
        return None


def ts_compare(a: Optional[_dt.datetime], b: Optional[_dt.datetime]) -> Optional[int]:
    """Return -1/0/1 for a<b/a==b/a>b, tolerating naive vs aware."""
    if a is None or b is None:
        return None
    if (a.tzinfo is None) != (b.tzinfo is None):
        if a.tzinfo is None:
            b = b.replace(tzinfo=None)
        else:
            a = a.replace(tzinfo=None)
    if a < b:
        return -1
    if a > b:
        return 1
    return 0


def resolve_path(value: Any, base: Optional[Path] = None) -> Optional[Path]:
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    p = Path(s)
    if p.is_absolute():
        return p
    if base is not None:
        candidate = (base / p)
        if candidate.exists():
            return candidate.resolve()
    return (REPO_ROOT / p).resolve()


def relpath(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(REPO_ROOT))
    except Exception:
        return str(path)


def now_iso() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def power_required_n(sd: float, mde: float, alpha: float = 0.05, power: float = 0.80) -> Optional[int]:
    if sd is None or mde is None or sd <= 0 or mde <= 0:
        return None
    if not (0 < alpha < 1) or not (0 < power < 1):
        return None
    z_alpha = NormalDist().inv_cdf(1.0 - alpha / 2.0)
    z_beta = NormalDist().inv_cdf(power)
    return int(math.ceil(((z_alpha + z_beta) * sd / mde) ** 2))


# ---------------------------------------------------------------------------
# Artifact loading
# ---------------------------------------------------------------------------

@dataclass
class Check:
    id: str
    severity: str = "invalid"   # invalid | warning
    status: str = "pass"        # pass | fail | skip
    detail: str = ""
    evidence: list[str] = field(default_factory=list)

    @property
    def failed(self) -> bool:
        return self.status == "fail"


@dataclass
class Report:
    schema: str
    checker_version: str
    invariants: str
    dir: str
    verdict: str
    first_violation: Optional[str]
    checks: list[Check]
    facts: dict
    provenance: dict
    prereg: dict
    decision: dict
    ruleset: str
    generated_at: str


class Artifacts:
    """All readable evidence under one experiment directory.

    File names are deliberately not trusted: JSON documents are classified by
    their keys and logs by their content, so the calibration suite can rename
    every file and the checker still classifies the artifact.
    """

    def __init__(self, root: Path):
        self.root = Path(root)
        self.files: list[Path] = []
        self.texts: list[tuple[str, str]] = []
        self.docs: list[tuple[str, Any]] = []
        self.csvs: list[tuple[str, list[str], list[dict]]] = []
        self.total_text = 0
        self._load()

    def _load(self) -> None:
        if not self.root.exists():
            return
        for path in sorted(self.root.rglob("*")):
            if not path.is_file():
                continue
            self.files.append(path)
            rel = relpath(path) if path.is_relative_to(REPO_ROOT) else path.name
            ext = path.suffix.lower()
            if ext in SKIP_EXTS:
                continue
            try:
                size = path.stat().st_size
            except OSError:
                continue
            if size > MAX_TEXT_FILE:
                continue
            if self.total_text + size > MAX_TOTAL_TEXT:
                continue
            try:
                raw = path.read_bytes()
            except OSError:
                continue
            if b"\x00" in raw[:4096]:
                continue
            try:
                text = raw.decode("utf-8", "replace")
            except Exception:
                continue
            self.texts.append((rel, text))
            self.total_text += size

            parsed = False
            stripped = text.lstrip()
            if ext == ".json" or (stripped[:1] in "[{" and ext not in {".jsonl"}):
                try:
                    obj = json.loads(text)
                    self.docs.append((rel, obj))
                    parsed = True
                except Exception:
                    pass
            if not parsed:
                lines = [ln for ln in text.splitlines() if ln.strip()]
                if len(lines) >= 2 and all(ln.lstrip()[:1] in "[{" for ln in lines[:50]):
                    objs: list[Any] = []
                    for line in lines[:20000]:
                        try:
                            objs.append(json.loads(line))
                        except Exception:
                            pass
                    if objs:
                        for obj in objs:
                            self.docs.append((rel, obj))

            if ext == ".csv" or ("," in text.splitlines()[0] if text.splitlines() else False):
                try:
                    reader = csv.DictReader(text.splitlines())
                    rows = list(reader)
                    if rows and reader.fieldnames:
                        self.csvs.append((rel, list(reader.fieldnames), rows))
                except Exception:
                    pass

    @property
    def text(self) -> str:
        return "\n".join(t for _, t in self.texts)

    def dict_docs(self) -> Iterator[tuple[str, dict]]:
        for rel, obj in self.docs:
            if isinstance(obj, dict):
                yield rel, obj

    def find(self, predicate) -> list[tuple[str, dict]]:
        out = []
        for rel, obj in self.dict_docs():
            try:
                if predicate(obj):
                    out.append((rel, obj))
            except Exception:
                continue
        return out


# ---------------------------------------------------------------------------
# Role predicates
# ---------------------------------------------------------------------------

def _has_any(obj: dict, keys: Iterable[str]) -> bool:
    return any(k in obj for k in keys)


def is_provenance(obj: dict) -> bool:
    if not isinstance(obj, dict):
        return False
    if str(obj.get("schema", "")).startswith("phoenix.provenance"):
        return True
    if _has_any(obj, ("binary_sha256", "patch_sha256", "config_sha256", "item_set_sha256")):
        return True
    if isinstance(obj.get("binary"), (dict, str)) and isinstance(obj.get("patch"), (dict, str)):
        return "config" in obj or "item_set" in obj or "sources" in obj
    return False


def is_memetic_summary(obj: dict) -> bool:
    return isinstance(obj, dict) and "coverage_evidence" in obj and "arms" in obj


def is_selfmod_tree(obj: dict) -> bool:
    return isinstance(obj, dict) and "nodes" in obj and "policy" in obj


def is_shard_proof(obj: dict) -> bool:
    return isinstance(obj, dict) and "equivalent" in obj and "serial" in obj and "parallel" in obj


def _nested_has(obj: Any, key: str) -> bool:
    if isinstance(obj, dict):
        if key in obj:
            return True
        return any(_nested_has(v, key) for v in obj.values())
    if isinstance(obj, list):
        return any(_nested_has(v, key) for v in obj)
    return False


def is_duplicate_audit(obj: dict) -> bool:
    return isinstance(obj, dict) and _nested_has(obj, "duplicate_frame_fraction")


def is_sweep(obj: dict) -> bool:
    return isinstance(obj, dict) and "arm_results" in obj and isinstance(obj["arm_results"], dict)


def is_arm_verify(obj: dict) -> bool:
    return isinstance(obj, dict) and "arm" in obj and _has_any(obj, ("producer_lines", "rows_lines", "decomp_lines_total"))


def is_rig_summary(obj: dict) -> bool:
    return isinstance(obj, dict) and "accounting" in obj and "primary" in obj and "meta" in obj


def is_determinism(obj: dict) -> bool:
    return isinstance(obj, dict) and "all_identical" in obj and "items" in obj


def is_build_summary(obj: dict) -> bool:
    return isinstance(obj, dict) and "exit" in obj and "out_size" in obj and _has_any(obj, ("out_sha256", "out_exe", "sources"))


def is_a1_delivery(obj: dict) -> bool:
    return isinstance(obj, dict) and _has_any(obj, ("ticks_sent_gt0", "ticks_used_ge8", "slotCtxTokens"))


def is_delivery_record(obj: dict) -> bool:
    return isinstance(obj, dict) and _has_any(obj, ("rows_attempted", "rows_lines", "producer_lines")) and _has_any(obj, ("used", "context_units_used", "rows_lines", "producer_lines"))


def is_prompt_stats(obj: dict) -> bool:
    return isinstance(obj, dict) and _has_any(obj, ("max_prompt_chars", "prompt_chars_max", "prompt_max", "prompt_bytes_max"))


def is_prereg(obj: dict) -> bool:
    if not isinstance(obj, dict):
        return False
    return _has_any(obj, ("n_planned", "n_required", "assumed_sd", "mde", "prereg_ts", "preregistration")) and _has_any(obj, ("n_planned", "n_required", "assumed_sd", "mde", "arms", "hypothesis"))


def is_result(obj: dict) -> bool:
    if not isinstance(obj, dict):
        return False
    return _has_any(obj, ("decision", "ci95", "ci_low", "delta", "mean_diff", "adopted"))


def is_soak(obj: dict) -> bool:
    return isinstance(obj, dict) and _has_any(obj, ("uptimeHours", "soakSampleCount", "lambda95PerHour"))


# ---------------------------------------------------------------------------
# Provenance normalization
# ---------------------------------------------------------------------------

def _entry(value: Any) -> dict:
    if isinstance(value, dict):
        return dict(value)
    if isinstance(value, str):
        return {"sha256": value}
    return {}


def normalize_provenance(obj: dict) -> dict:
    rec: dict[str, Any] = {
        "raw": obj,
        "binary": {},
        "patch": {},
        "config": {},
        "item_set": {},
        "sources": [],
        "process_image": {},
    }
    if _has_any(obj, ("binary_sha256", "binary_path")):
        rec["binary"] = {"sha256": obj.get("binary_sha256"), "path": obj.get("binary_path")}
    elif "binary" in obj:
        rec["binary"] = _entry(obj.get("binary"))
    if _has_any(obj, ("patch_sha256", "patch_path")):
        rec["patch"] = {"sha256": obj.get("patch_sha256"), "path": obj.get("patch_path")}
    elif "patch" in obj:
        rec["patch"] = _entry(obj.get("patch"))
    if _has_any(obj, ("config_sha256", "config_path")):
        rec["config"] = {"sha256": obj.get("config_sha256"), "path": obj.get("config_path")}
    elif "config" in obj:
        rec["config"] = _entry(obj.get("config"))
    if _has_any(obj, ("item_set_sha256", "item_set_path")):
        rec["item_set"] = {"sha256": obj.get("item_set_sha256"), "path": obj.get("item_set_path")}
    elif "item_set" in obj:
        rec["item_set"] = _entry(obj.get("item_set"))
    sources = obj.get("sources")
    if isinstance(sources, list):
        rec["sources"] = [s if isinstance(s, dict) else {"path": s} for s in sources]
    if _has_any(obj, ("process_image_sha256", "process_image_path")):
        rec["process_image"] = {"sha256": obj.get("process_image_sha256"), "path": obj.get("process_image_path")}
    elif "process_image" in obj:
        rec["process_image"] = _entry(obj.get("process_image"))
    if "pid" in obj and not rec["process_image"].get("pid"):
        rec["process_image"]["pid"] = obj.get("pid")
    return rec


def live_process_image(pid: int) -> Optional[Path]:
    """Best-effort live process image path; never raises."""
    try:
        import psutil  # type: ignore

        return Path(psutil.Process(pid).exe())
    except Exception:
        pass
    if os.name == "nt":
        try:
            out = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command",
                 f"(Get-Process -Id {int(pid)} -ErrorAction Stop).Path"],
                stderr=subprocess.DEVNULL, timeout=10,
            )
            return Path(out.decode("utf-8", "replace").strip())
        except Exception:
            pass
    else:
        try:
            return Path(os.readlink(f"/proc/{int(pid)}/exe"))
        except Exception:
            pass
    return None


def iter_leaf_dicts(obj: Any, prefix: str = "") -> Iterator[tuple[str, dict]]:
    if isinstance(obj, dict):
        yield prefix, obj
        for k, v in obj.items():
            yield from iter_leaf_dicts(v, f"{prefix}.{k}" if prefix else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from iter_leaf_dicts(v, f"{prefix}[{i}]")


# ---------------------------------------------------------------------------
# Fact collection
# ---------------------------------------------------------------------------

def text_counts(text: str, patterns: Sequence[str]) -> list[int]:
    return [len(re.findall(p, text)) for p in patterns]


def collect_delivery(art: Artifacts, klass: str) -> dict:
    facts: dict[str, Any] = {
        "rows_attempted": None,
        "context_units_used": None,
        "used_counter_present": False,
        "skipped": None,
        "ticks": None,
        "unit_ticks": None,
        "text_path_calls": 0,
        "producer_lines": 0,
        "decomp_lines": 0,
        "fit_errors": 0,
        "width_filter_documented": False,
        "source": [],
    }
    width_text = art.text.lower()
    facts["width_filter_documented"] = any(
        s in width_text
        for s in ("send128=false", "send128 = false", "width policy", "width-dropped",
                  "width_dropped", "action=drop", "width filter", "width_filter")
    )

    # 1. Tick table (sent/used/skipped columns) is the strongest evidence.
    tick_tables: list[dict] = []
    for rel, fields, rows in art.csvs:
        low = {str(x).strip().lower(): x for x in fields}
        if "used" not in low or "sent" not in low:
            continue
        try:
            sent = sum(int(float(r[low["sent"]])) for r in rows if r.get(low["sent"]) not in ("", None))
            used = sum(int(float(r[low["used"]])) for r in rows if r.get(low["used"]) not in ("", None))
            skipped = 0
            if "skipped" in low:
                skipped = sum(int(float(r[low["skipped"]])) for r in rows if r.get(low["skipped"]) not in ("", None))
            used_ticks = sum(1 for r in rows if safe_int(r.get(low["used"])) not in (None, 0))
            tick_tables.append({
                "rows": sent, "used": used, "skipped": skipped,
                "ticks": len(rows), "unit_ticks": used_ticks, "rel": rel,
            })
        except Exception:
            continue
    if tick_tables:
        table = max(tick_tables, key=lambda t: t["ticks"])
        facts.update({
            "rows_attempted": table["rows"],
            "context_units_used": table["used"],
            "used_counter_present": True,
            "skipped": table["skipped"],
            "ticks": table["ticks"],
            "unit_ticks": table["unit_ticks"],
        })
        facts["source"].append(f"tick-table:{table['rel']}")

    # 2. A1-style delivery evidence (ticks * fixed K).
    if facts["rows_attempted"] is None:
        for rel, obj in art.find(is_a1_delivery):
            ticks = safe_int(obj.get("ticks")) or 0
            used_min = safe_int(obj.get("used_min"))
            used_max = safe_int(obj.get("used_max"))
            used_p50 = safe_int(obj.get("used_p50"))
            if ticks > 0 and used_min is not None and used_max is not None and used_min == used_max:
                used = ticks * used_min
                facts.update({
                    "rows_attempted": used,
                    "context_units_used": used,
                    "used_counter_present": True,
                    "ticks": ticks,
                    "unit_ticks": safe_int(obj.get("ticks_used_ge8")) or ticks,
                })
            elif ticks > 0 and used_p50 is not None:
                used = ticks * used_p50
                facts.update({
                    "rows_attempted": used,
                    "context_units_used": used,
                    "used_counter_present": True,
                    "ticks": ticks,
                    "unit_ticks": safe_int(obj.get("ticks_used_ge8")) or ticks,
                })
            facts["skipped"] = safe_int(obj.get("ticks_with_skipped_gt0"))
            facts["source"].append(f"a1-evidence:{rel}")
            break

    # 3. Generic delivery records / arm verify.
    if facts["rows_attempted"] is None:
        candidates = []
        for rel, obj in art.find(is_delivery_record):
            rows = first_int(obj, ("rows_attempted", "sent", "rows_sent", "unit_soft_positions", "rows_lines"))
            used = first_int(obj, ("context_units_used", "used", "used_total"))
            skipped = first_int(obj, ("skipped", "context_units_skipped", "skipped_total"))
            producer = first_int(obj, ("producer_lines",))
            if rows is not None or producer is not None:
                candidates.append((rel, rows, used, skipped, producer))
        if candidates:
            rel, rows, used, skipped, producer = max(candidates, key=lambda c: (c[1] or 0) + (c[4] or 0))
            facts.update({
                "rows_attempted": rows if rows is not None else producer,
                "context_units_used": used,
                "used_counter_present": used is not None,
                "skipped": skipped,
            })
            if producer is not None:
                facts["producer_lines"] = producer
            facts["source"].append(f"record:{rel}")

    # 4. Raw log lines.
    text = art.text
    used_values = [int(m.group(1)) for m in re.finditer(r"context_units_used[ \t]*[=:][ \t]*(-?\d+)", text)]
    skipped_values = [int(m.group(1)) for m in re.finditer(r"(?:context_units_skipped|skipped)[ \t]*[=:][ \t]*(-?\d+)", text)]
    unit_soft_sent = [int(m.group(1)) for m in re.finditer(r"unit[-_]soft[ \t]+(?:sent|positions)[ \t]*[=:][ \t]*(\d+)", text, re.I)]
    delivery_sent = [int(m.group(1)) for m in re.finditer(r"delivery[ \t]+sent[ \t]*[=:][ \t]*(\d+)", text, re.I)]
    generic_sent = [int(m.group(1)) for m in re.finditer(r"(?:rows_attempted|rows_sent|sent)[ \t]*[=:][ \t]*(\d+)", text, re.I)]
    producer_count = len(re.findall(r"unit-rows from memeSet", text, re.I))
    decomp_count = len(re.findall(r"\[io-decomp\]", text, re.I))
    # Only a log CALL counts; `text_path=completion=0` / `"text_path=completion": 0`
    # are summary counters, not calls (a1 delivery evidence writes exactly those).
    completion_count = len(re.findall(r"text_path=completion(?=\s|$)", text, re.I))
    fit_errors = 0
    for m in re.finditer(r"(?:fit_error|fit-error|budget-error)[ \t]*(?:lines|count)?[ \t]*[=:][ \t]*(\d+)", text, re.I):
        fit_errors += int(m.group(1))

    if facts["rows_attempted"] is None:
        log_rows = max(
            sum(unit_soft_sent) if unit_soft_sent else 0,
            sum(delivery_sent) if delivery_sent else 0,
            max(generic_sent) if generic_sent else 0,
            producer_count,
        )
        if log_rows:
            facts["rows_attempted"] = log_rows
            facts["source"].append("log:row-counters")
    if facts["context_units_used"] is None and used_values:
        facts["context_units_used"] = sum(used_values)
        facts["used_counter_present"] = True
        facts["unit_ticks"] = sum(1 for v in used_values if v > 0)
        facts["source"].append("log:context_units_used")
    if facts["skipped"] is None and skipped_values:
        facts["skipped"] = sum(skipped_values)
    if facts["producer_lines"] in (None, 0):
        facts["producer_lines"] = producer_count
    facts["decomp_lines"] = max(facts.get("decomp_lines") or 0, decomp_count)
    facts["text_path_calls"] = completion_count
    facts["fit_errors"] = fit_errors

    # Fail-closed inference: rows were attempted but no far-side counter exists.
    if (facts["rows_attempted"] or 0) > 0 and facts["context_units_used"] is None:
        facts["context_units_used"] = 0
        facts["used_counter_present"] = False
    if facts["skipped"] is None:
        facts["skipped"] = 0
    if facts["ticks"] is None:
        facts["ticks"] = facts["unit_ticks"] if facts["unit_ticks"] else (1 if (facts["rows_attempted"] or 0) > 0 else 0)
    if facts["unit_ticks"] is None:
        facts["unit_ticks"] = 1 if (facts["context_units_used"] or 0) > 0 else 0

    calls = facts["text_path_calls"] or 0
    unit_ticks = facts["unit_ticks"] or 0
    facts["text_path_share"] = (calls / (calls + unit_ticks)) if (calls + unit_ticks) else 0.0
    facts["rows_expected"] = (
        klass in {"delivery", "representation"}
        or (facts["rows_attempted"] or 0) > 0
        or (facts["producer_lines"] or 0) > 0
    )
    # An OFF arm is a valid control, not an empty treatment arm: the feature is
    # explicitly disabled, so zero rows is the expected state (the card's OFF
    # rule is feature_lines == 0).  Do not read this as D3's empty directory.
    text_l = art.text.lower()
    decomp0 = re.search(r"ai_io_decomp_enabled\s*=\s*0", text_l) is not None
    decomp1 = re.search(r"ai_io_decomp_enabled\s*=\s*1", text_l) is not None
    prod0 = re.search(r"ai_io_meme_producer_enabled\s*=\s*0", text_l) is not None
    prod1 = re.search(r"ai_io_meme_producer_enabled\s*=\s*1", text_l) is not None
    facts["feature_disabled"] = (
        (decomp0 and not decomp1)
        or (prod0 and not prod1)
        or any(obj.get("producer_active") is False for _, obj in art.dict_docs())
    )
    return facts


def collect_prompt_stats(art: Artifacts) -> dict:
    """Prompt-size guard reads an explicit stats artifact only.

    Raw stderr lines in this codebase are written by several threads without a
    lock, so a line such as `prompt_chars=228[llama] ... prompt_chars=228256226`
    is an interleaving artifact, not a 228 MB prompt.  Guessing from those
    lines would manufacture the very outlier the guard is meant to catch.  The
    harness must write prompt_stats.json (see doc/v10.1/experiment_invariants.md).
    """
    stats: dict[str, Any] = {"max": None, "p50": None, "p95": None, "slot": None, "source": []}
    for rel, obj in art.find(is_prompt_stats):
        stats["max"] = first_int(obj, ("max_prompt_chars", "prompt_chars_max", "prompt_max", "max"))
        stats["p50"] = first_int(obj, ("p50_prompt_chars", "prompt_chars_p50", "prompt_p50", "p50"))
        stats["p95"] = first_int(obj, ("p95_prompt_chars", "prompt_chars_p95", "prompt_p95", "p95"))
        stats["slot"] = first_int(obj, ("slot_tokens", "slotCtxTokens", "slot", "context_slot"))
        stats["source"].append(rel)
        break
    for rel, obj in art.find(is_a1_delivery):
        if stats["slot"] is None and safe_int(obj.get("slotCtxTokens")):
            stats["slot"] = safe_int(obj.get("slotCtxTokens"))
            break
    return stats


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------

def add(checks: list[Check], cid: str, severity: str, status: str, detail: str, evidence: Optional[Sequence[str]] = None) -> None:
    checks.append(Check(cid, severity, status, detail, list(evidence or [])))


def check_delivery(checks: list[Check], art: Artifacts, facts: dict, klass: str) -> None:
    rows = facts.get("rows_attempted") or 0
    used = facts.get("context_units_used")
    skipped = facts.get("skipped") or 0
    if not facts.get("rows_expected"):
        add(checks, "delivery.not_a_row_arm", "invalid", "skip",
            "no row/producer counter in this artifact set; delivery card not applicable")
        return
    if rows <= 0:
        if facts.get("feature_disabled"):
            add(checks, "delivery.off_arm", "invalid", "pass",
                "feature explicitly disabled (OFF arm); zero rows is the expected state")
            return
        add(checks, "delivery.no_rows", "invalid", "fail",
            "rows are expected for this class but rows_attempted=0", ["rows_attempted=0"])
        return
    if used is None:
        add(checks, "delivery.far_side_missing", "invalid", "fail",
            f"rows_attempted={rows} but no far-side context_units_used counter exists",
            ["missing context_units_used"])
        return
    if used <= 0:
        add(checks, "delivery.far_side_zero", "invalid", "fail",
            f"rows_attempted={rows} but the far-side counter context_units_used={used}"
            + (" (counter absent, not zero: fail closed)" if not facts.get("used_counter_present") else ""),
            [f"rows_attempted={rows}", f"context_units_used={used}",
             f"text_path_calls={facts.get('text_path_calls')}"])
    else:
        add(checks, "delivery.far_side_zero", "invalid", "pass",
            f"rows_attempted={rows} -> context_units_used={used}")

    if used is not None and used != rows:
        add(checks, "delivery.used_ne_sent", "invalid", "fail",
            f"used ({used}) != sent ({rows}); K is fixed, so delivery dropped rows",
            [f"sent={rows}", f"used={used}", f"skipped={skipped}"])
    else:
        add(checks, "delivery.used_ne_sent", "invalid", "pass",
            f"used == sent == {rows}")

    if skipped > 0 and not facts.get("width_filter_documented"):
        add(checks, "delivery.skipped", "invalid", "fail",
            f"skipped={skipped} with no documented width filter",
            [f"skipped={skipped}"])
    else:
        add(checks, "delivery.skipped", "invalid", "pass",
            f"skipped={skipped}" + (" (width filter documented)" if facts.get("width_filter_documented") else ""))

    if facts.get("rows_expected"):
        share = facts.get("text_path_share") or 0.0
        if share >= 0.10:
            add(checks, "delivery.text_path_share", "invalid", "fail",
                f"text_path=completion share is {share:.1%} (>=10%) while rows are expected",
                [f"completion_calls={facts.get('text_path_calls')}", f"unit_ticks={facts.get('unit_ticks')}"])
        else:
            add(checks, "delivery.text_path_share", "invalid", "pass",
                f"text_path=completion share is {share:.1%} (<10%)")

    ticks = facts.get("ticks") or 0
    fit_errors = facts.get("fit_errors") or 0
    if ticks > 0:
        ratio = fit_errors / ticks
        if ratio > 0.01:
            add(checks, "delivery.fit_errors", "invalid", "fail",
                f"fit/budget errors {fit_errors}/{ticks} = {ratio:.2%} (>1%)")
        else:
            add(checks, "delivery.fit_errors", "invalid", "pass",
                f"fit/budget errors {fit_errors}/{ticks} = {ratio:.2%} (<=1%)")
    else:
        add(checks, "delivery.fit_errors", "invalid", "skip", "no tick denominator")


def check_quality_ab(checks: list[Check], art: Artifacts, facts: dict, klass: str) -> None:
    summaries = art.find(is_memetic_summary)
    if not summaries:
        add(checks, "quality_ab.no_ab_summary", "invalid", "skip",
            "no memetic A/B summary found; arm-level checks not applicable")
        return
    for rel, obj in summaries:
        coverage = obj.get("coverage_evidence") or {}
        arms = obj.get("arms") or {}
        verify = obj.get("verify") or {}
        complete = obj.get("complete_arms") or {}
        producer_cov = safe_float(coverage.get("producer_coverage"))
        missions_with_rows = safe_int(coverage.get("missions_with_rows"))
        missions_with_producer = safe_int(coverage.get("missions_with_producer"))
        producer_lines = safe_int(coverage.get("producer_lines_total")) or 0

        if not complete or not all(bool(v) for v in complete.values()):
            add(checks, "quality_ab.complete_arms", "invalid", "fail",
                f"not all planned arms completed: {complete}", [rel])
        else:
            add(checks, "quality_ab.complete_arms", "invalid", "pass",
                f"arms complete: {sorted(complete)}")

        empty_reasons: list[str] = []
        for arm_name, arm in arms.items():
            v = verify.get(arm_name) or {}
            if v.get("derived"):
                empty_reasons.append(f"{arm_name}: verify is derived/imputed, not measured")
                continue
            # OFF is a by-design non-producer arm: rows_gt0_rate.n=0 there is
            # expected and is not an empty treatment arm.  Only the producer
            # arm can be empty.
            active = bool(arm.get("producer_active")) or str(arm_name).upper().startswith("ON")
            rows_n = ((arm.get("rows_gt0_rate") or {}).get("n"))
            if active and rows_n is not None and safe_int(rows_n) == 0:
                empty_reasons.append(f"{arm_name}: rows_gt0_rate.n=0")
        if producer_cov is not None and producer_cov < 1.0:
            empty_reasons.append(f"producer_coverage={producer_cov:.3f} < 1.0")
        if (missions_with_rows is not None and missions_with_producer is not None
                and missions_with_rows < missions_with_producer):
            empty_reasons.append(f"missions_with_rows={missions_with_rows} < missions_with_producer={missions_with_producer}")
        if not producer_lines:
            empty_reasons.append("producer_lines_total=0")
        if empty_reasons:
            add(checks, "quality_ab.empty_arm", "invalid", "fail",
                "an arm is empty or imputed: " + "; ".join(empty_reasons), [rel])
        else:
            add(checks, "quality_ab.empty_arm", "invalid", "pass",
                f"coverage={producer_cov}, rows/producer missions={missions_with_rows}/{missions_with_producer}, producer_lines={producer_lines}")

        unique_shas = {norm_sha(v.get("binary_sha256")) for v in verify.values() if norm_sha(v.get("binary_sha256"))}
        if len(unique_shas) > 1:
            add(checks, "quality_ab.binary_drift", "invalid", "fail",
                f"arms ran different binaries: {sorted(unique_shas)}", [rel])
        else:
            add(checks, "quality_ab.binary_drift", "invalid", "pass",
                f"arms share binary sha {sorted(unique_shas)[0] if unique_shas else 'n/a'}")

        # Mechanism gate before quality (I1 / prereg): ON arm must have rows.
        on = verify.get("ON") or {}
        off = verify.get("OFF") or {}
        if on:
            if (safe_int(on.get("rows_lines")) or 0) <= 0:
                add(checks, "quality_ab.mechanism_off", "invalid", "fail",
                    "ON arm rows_lines=0: mechanism absent before any quality read", [rel])
            elif (safe_int(on.get("producer_lines")) or 0) <= 0:
                add(checks, "quality_ab.mechanism_off", "invalid", "fail",
                    "ON arm producer_lines=0: mechanism absent before any quality read", [rel])
            else:
                add(checks, "quality_ab.mechanism_off", "invalid", "pass",
                    f"ON rows_lines={on.get('rows_lines')} producer_lines={on.get('producer_lines')}")
        if off and (safe_int(off.get("decomp_lines_total")) or 0) != 0:
            add(checks, "quality_ab.off_contaminated", "invalid", "fail",
                f"OFF arm decomp_lines_total={off.get('decomp_lines_total')} (must be 0)", [rel])
        break


def check_selfmod(checks: list[Check], art: Artifacts, facts: dict, klass: str) -> None:
    trees = art.find(is_selfmod_tree)
    if not trees:
        add(checks, "selfmod.no_tree", "invalid", "fail", "no selfmod tree artifact found; identity/score cannot be checked")
        return
    noops: list[str] = []
    missing_target: list[str] = []
    arithmetic: list[str] = []
    for rel, tree in trees:
        min_score = safe_float((tree.get("policy") or {}).get("minScore"))
        for node in tree.get("nodes") or []:
            if not isinstance(node, dict):
                continue
            score = node.get("score") or {}
            if not isinstance(score, dict):
                continue
            total = safe_float(score.get("total"))
            target = safe_float(score.get("targetDelta"))
            diff = node.get("diff") or {}
            product_diff = bool(diff.get("productDiff"))
            diff_total = safe_int(diff.get("total"))
            zero_effect = (target is None or abs(target) < 1e-12) and (not product_diff or diff_total == 0)
            if zero_effect and total is not None and total > 0:
                noops.append(f"{node.get('id')}: total={total} targetDelta={target} productDiff={product_diff} diff.total={diff_total}")
            if total is not None and total > 0 and target is None:
                missing_target.append(f"{node.get('id')}: targetDelta missing")
            if total is not None:
                p = safe_float(score.get("pass")) or 0.0
                s = safe_float(score.get("soak")) or 0.0
                t = max(0.0, min(1.0, target or 0.0))
                expected = 0.5 * p + 0.3 * s + 0.2 * t
                if abs(expected - total) > 1e-6:
                    arithmetic.append(f"{node.get('id')}: total={total} != 0.5*{p}+0.3*{s}+0.2*{t}={expected:.6f}")
    if noops:
        add(checks, "selfmod.noop_scored", "invalid", "fail",
            "zero-effect node scored > 0: " + "; ".join(noops), noops)
    else:
        add(checks, "selfmod.noop_scored", "invalid", "pass", "no zero-effect node scored > 0")
    if missing_target:
        add(checks, "selfmod.target_metric_missing", "invalid", "fail",
            "; ".join(missing_target))
    else:
        add(checks, "selfmod.target_metric_missing", "invalid", "pass", "target metric present")
    if arithmetic:
        add(checks, "selfmod.score_arithmetic", "invalid", "fail",
            "score arithmetic inconsistent: " + "; ".join(arithmetic))
    else:
        add(checks, "selfmod.score_arithmetic", "invalid", "pass", "score arithmetic consistent")


def check_build(checks: list[Check], art: Artifacts, facts: dict, klass: str) -> None:
    summaries = art.find(is_build_summary)
    if not summaries:
        add(checks, "build.summary_missing", "invalid", "skip",
            "no build summary (exit/out_size/out_sha256) found")
        return
    for rel, obj in summaries:
        exit_code = safe_int(obj.get("exit"))
        out_size = safe_int(obj.get("out_size"))
        out_exe = resolve_path(obj.get("out_exe") or obj.get("output"), base=art.root)
        out_sha = norm_sha(obj.get("out_sha256") or obj.get("sha256"))
        if exit_code != 0:
            add(checks, "build.exit", "invalid", "fail", f"build exit={exit_code}", [rel])
        else:
            add(checks, "build.exit", "invalid", "pass", "build exit=0")
        if not out_size or out_size <= 0:
            add(checks, "build.out_size", "invalid", "fail",
                f"build claims success but out_size={out_size}", [rel])
        else:
            add(checks, "build.out_size", "invalid", "pass", f"out_size={out_size}")
        if out_exe and out_exe.exists():
            actual_size = out_exe.stat().st_size
            if out_size is not None and actual_size != out_size:
                add(checks, "build.out_size", "invalid", "fail",
                    f"recorded out_size={out_size} != actual {actual_size}", [relpath(out_exe)])
            if out_sha:
                actual_sha = sha256_file(out_exe)
                if actual_sha != out_sha:
                    add(checks, "build.out_sha", "invalid", "fail",
                        f"recorded out_sha256={out_sha} != actual {actual_sha}", [relpath(out_exe)])
                else:
                    add(checks, "build.out_sha", "invalid", "pass",
                        f"out_sha256 matches {relpath(out_exe)}")
        elif out_exe:
            add(checks, "build.out_sha", "invalid", "fail",
                f"recorded output does not exist: {out_exe}", [rel])
        counts = {
            "sources": safe_int(obj.get("sources")),
            "objects": safe_int(obj.get("objects")),
            "link_inputs": safe_int(obj.get("link_inputs")),
        }
        present = {k: v for k, v in counts.items() if v is not None}
        if len(present) >= 2 and len(set(present.values())) > 1:
            add(checks, "build.object_set", "invalid", "fail",
                f"source/object/link_input counts disagree: {counts}")
        elif present:
            add(checks, "build.object_set", "invalid", "pass", f"counts agree: {counts}")
        cold = norm_sha(obj.get("normalized_sha256_cold") or obj.get("normalized_hash_cold"))
        warm = norm_sha(obj.get("normalized_sha256_warm") or obj.get("normalized_hash_warm"))
        if cold and warm and cold != warm:
            add(checks, "build.reproducibility", "invalid", "fail",
                f"normalized cold {cold} != warm {warm}")
        elif cold and warm:
            add(checks, "build.reproducibility", "invalid", "pass",
                "normalized cold == warm")
        else:
            add(checks, "build.reproducibility", "invalid", "skip",
                "no cold/warm normalized hashes recorded")
        break


def check_test(checks: list[Check], art: Artifacts, facts: dict, klass: str) -> None:
    proofs = art.find(is_shard_proof)
    if not proofs:
        add(checks, "test.no_shard_proof", "invalid", "fail",
            "test class requires shard_proof.json with serial/parallel equivalence")
        return
    for rel, obj in proofs:
        serial = obj.get("serial") or {}
        parallel = obj.get("parallel") or {}
        problems: list[str] = []
        if obj.get("equivalent") is not True:
            problems.append("equivalent != true")
        if obj.get("identical_test_set") is not True:
            problems.append("identical_test_set != true")
        if obj.get("identical_statuses") is not True:
            problems.append("identical_statuses != true")
        for key in ("duplicates", "missing_in_parallel", "extra_in_parallel", "status_mismatches"):
            if obj.get(key):
                problems.append(f"{key}={obj.get(key)}")
        if safe_int(serial.get("tests")) != safe_int(parallel.get("tests")):
            problems.append(f"serial tests {serial.get('tests')} != parallel {parallel.get('tests')}")
        if safe_int(serial.get("exit")) not in (0, None) or safe_int(parallel.get("exit")) not in (0, None):
            problems.append(f"exit codes serial={serial.get('exit')} parallel={parallel.get('exit')}")
        if problems:
            add(checks, "test.shard_not_equivalent", "invalid", "fail",
                "; ".join(problems), [rel])
        else:
            add(checks, "test.shard_not_equivalent", "invalid", "pass",
                f"shards equivalent: {parallel.get('tests')} tests, speedup={obj.get('speedup')}", [rel])
        break


def check_representation(checks: list[Check], art: Artifacts, facts: dict, klass: str) -> None:
    bad_frames: list[str] = []
    duplicates = art.find(is_duplicate_audit)
    for rel, obj in duplicates:
        for path, leaf in iter_leaf_dicts(obj):
            frac = safe_float(leaf.get("duplicate_frame_fraction"))
            gate = safe_float(leaf.get("gate_max_duplicate_fraction"))
            gate_ok = leaf.get("gate_ok")
            if frac is not None and gate is not None and frac > gate:
                bad_frames.append(f"{leaf.get('_label') or path}: duplicate fraction {frac:.3%} > gate {gate:.3%}")
            elif gate_ok is False:
                bad_frames.append(f"{path}: gate_ok=false")
    if duplicates:
        if bad_frames:
            add(checks, "representation.duplicate_frames", "invalid", "fail",
                "duplicate-frame audit failed: " + "; ".join(bad_frames[:6]), bad_frames[:6])
        else:
            add(checks, "representation.duplicate_frames", "invalid", "pass",
                "duplicate-frame audit within gate")

    rigs = art.find(is_rig_summary)
    if not duplicates and not rigs:
        add(checks, "representation.no_evidence", "invalid", "fail",
            "no duplicate-frame audit and no rig summary found; a representation run needs one of them")
    if rigs:
        for rel, obj in rigs:
            invalid = obj.get("invalid") or {}
            if invalid.get("run_invalid"):
                add(checks, "representation.invalid_run", "invalid", "fail",
                    f"rig marked run_invalid: {invalid}", [rel])
            else:
                add(checks, "representation.invalid_run", "invalid", "pass",
                    f"rig run_invalid=false, n_bad_unit_rows={invalid.get('n_bad_unit_rows')}")
            accounting = obj.get("accounting") or {}
            # The four frozen control arms are the primary measurement.  The
            # `append` arm is an explicitly labelled exploratory hidden-input
            # arm whose server does not report a far-side counter; it is not
            # used for the primary accounting claim, so it is reported and
            # skipped here rather than silently treated as delivery.
            primary_arms = {"no_units", "gold", "shuffled", "zero"}
            bad_arms = []
            skipped_arms = []
            for arm_name, arm in accounting.items():
                if not isinstance(arm, dict):
                    continue
                if arm_name not in primary_arms:
                    skipped_arms.append(arm_name)
                    continue
                sent = safe_float(arm.get("rows_sent_mean"))
                used = safe_float(arm.get("context_units_used_mean"))
                skipped = safe_int(arm.get("context_units_skipped_total")) or 0
                if arm_name == "no_units":
                    continue
                if sent and sent > 0:
                    if used is None or abs(used - sent) > 1e-9:
                        bad_arms.append(f"{arm_name}: used={used} != sent={sent}")
                    if skipped > 0 and not facts.get("width_filter_documented"):
                        bad_arms.append(f"{arm_name}: skipped={skipped}")
            if bad_arms:
                add(checks, "representation.used_ne_K", "invalid", "fail",
                    "rig arm accounting: " + "; ".join(bad_arms), [rel])
            else:
                add(checks, "representation.used_ne_K", "invalid", "pass",
                    "primary rig arms used == sent and skipped == 0"
                    + (f" (skipped supplementary arms: {sorted(skipped_arms)})" if skipped_arms else ""))
            have_controls = {"no_units", "gold", "shuffled", "zero"} <= set(accounting)
            if not have_controls:
                add(checks, "representation.controls_missing", "invalid", "fail",
                    f"controls missing; accounting arms={sorted(accounting)}", [rel])
            else:
                add(checks, "representation.controls_missing", "invalid", "pass",
                    "gold/shuffled/zero/no_units controls present")
            break

    det = art.find(is_determinism)
    if det:
        for rel, obj in det:
            if obj.get("all_identical") is True and (safe_int(obj.get("n")) or 0) >= 5:
                add(checks, "representation.determinism", "invalid", "pass",
                    f"determinism {obj.get('n')}/{obj.get('n')} byte-identical", [rel])
            else:
                add(checks, "representation.determinism", "invalid", "fail",
                    f"determinism failed: all_identical={obj.get('all_identical')} n={obj.get('n')}", [rel])
            break
    elif duplicates or rigs:
        add(checks, "representation.determinism", "warning", "fail",
            "no 5/5 determinism artifact in a representation run")


def check_config(checks: list[Check], art: Artifacts, facts: dict, klass: str) -> None:
    text = art.text
    api_chat = [int(m.group(1)) for m in re.finditer(r"POST\s+/api/chat\s+\S+\s+(\d{3})", text)]
    if api_chat:
        n404 = sum(1 for c in api_chat if c == 404)
        n200 = sum(1 for c in api_chat if c == 200)
        if n404 > 0 and n200 == 0:
            add(checks, "config.summary_endpoint_404", "invalid", "fail",
                f"{n404}/{len(api_chat)} POST /api/chat requests returned 404 and none returned 200; "
                "the summary path fell back instead of measuring the model",
                [f"api_chat_404={n404}", f"api_chat_200={n200}"])
        else:
            add(checks, "config.summary_endpoint_404", "invalid", "pass",
                f"summary endpoint statuses: 200={n200}, 404={n404}")

    sweeps = art.find(is_sweep)
    for rel, sweep in sweeps:
        arms = sweep.get("arm_results") or {}
        token_noise = re.compile(r"^(tok\d+\s*)+$")
        stub_arms: list[tuple[str, dict]] = []
        for name, arm in arms.items():
            if not isinstance(arm, dict):
                continue
            sample = str(arm.get("sample_summary") or "").strip()
            if sample and token_noise.match(sample):
                stub_arms.append((name, arm))
        if len(stub_arms) >= 2:
            distinct = {safe_int(a.get("distinct_summary_per_arm")) for _, a in stub_arms}
            qualities = {safe_float(a.get("quality_mean")) for _, a in stub_arms}
            stoch = {bool(a.get("stochastic")) for _, a in stub_arms}
            if distinct <= {0, 1} and len(qualities) == 1 and stoch <= {False}:
                add(checks, "config.fixed_seed_stub", "invalid", "fail",
                    "config sweep arms emit the same token-noise string: "
                    + ", ".join(name for name, _ in stub_arms[:6]),
                    [rel, f"distinct_summary_per_arm={sorted(distinct)}", f"quality_mean={sorted(qualities)}"])
                break
    else:
        add(checks, "config.fixed_seed_stub", "invalid", "pass",
            "no fixed-seed token-noise config stub detected")

    # A knob that is classified inert is not evidence, positive or negative.
    for rel, sweep in sweeps:
        arms = sweep.get("arm_results") or {}
        samples = {str(a.get("sample_summary") or "") for a in arms.values() if isinstance(a, dict) and a.get("sample_summary")}
        if len(arms) >= 3 and len(samples) == 1 and not any(a.get("stochastic") for a in arms.values() if isinstance(a, dict)):
            add(checks, "config.inert_knobs", "invalid", "fail",
                f"{len(arms)} config arms produced one identical sample: no live knob was measured", [rel])
            break
    else:
        add(checks, "config.inert_knobs", "invalid", "pass", "config sweep shows live variation")


def check_reliability(checks: list[Check], art: Artifacts, facts: dict, klass: str) -> None:
    soaks = art.find(is_soak)
    if not soaks:
        add(checks, "reliability.no_soak_evidence", "invalid", "fail",
            "no soak/stability evidence found; exposure and λ cannot be checked")
        return
    for rel, obj in soaks:
        exposure = safe_float(obj.get("uptimeHours"))
        if exposure is None and safe_float(obj.get("elapsedSec")) is not None:
            exposure = safe_float(obj.get("elapsedSec")) / 3600.0
        if exposure is None or exposure <= 0:
            add(checks, "reliability.exposure", "invalid", "fail",
                f"stability claim without a positive exposure denominator: {exposure}", [rel])
        else:
            add(checks, "reliability.exposure", "invalid", "pass",
                f"exposure={exposure:.2f} h")
        lam = safe_float(obj.get("lambda95PerHour"))
        denominator = obj.get("ruleOfThree") or obj.get("lambda_denominator") or ""
        if lam is None or not str(denominator).strip():
            add(checks, "reliability.lambda_denominator", "invalid", "fail",
                "lambda upper bound missing or without its denominator", [rel])
        else:
            add(checks, "reliability.lambda_denominator", "invalid", "pass",
                f"lambda95={lam}/h with denominator {denominator!r}")
        break


# ---------------------------------------------------------------------------
# Provenance, prereg, decision, distribution
# ---------------------------------------------------------------------------

def collect_result_shas(art: Artifacts) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for rel, obj in art.dict_docs():
        for key in ("binary_sha256", "gatewayExeSha256", "gateway_exe_sha256"):
            v = norm_sha(obj.get(key))
            if v:
                out.append((f"{rel}:{key}", v))
        verify = obj.get("verify")
        if isinstance(verify, dict):
            for arm, entry in verify.items():
                if isinstance(entry, dict):
                    v = norm_sha(entry.get("binary_sha256"))
                    if v:
                        out.append((f"{rel}:verify.{arm}.binary_sha256", v))
    # Textual run_meta lines (e.g. `... binary_sha256=5ACD...`).
    for m in re.finditer(r"binary_sha256[ \t]*[=:][ \t]*([0-9a-fA-F]{64})", art.text):
        out.append(("text:binary_sha256", m.group(1).lower()))
    # de-duplicate identical sha values, keep first label
    seen: set[tuple[str, str]] = set()
    uniq: list[tuple[str, str]] = []
    for label, sha in out:
        if (label, sha) in seen:
            continue
        seen.add((label, sha))
        uniq.append((label, sha))
    return uniq


def check_provenance(checks: list[Check], art: Artifacts, klass: str, strict: bool,
                     binary_override: Optional[Path], sources_override: Sequence[Path],
                     pid: Optional[int]) -> dict:
    identity_required = strict or klass in {"build", "selfmod"}
    prov_docs = art.find(is_provenance)
    rec: dict[str, Any] = {}
    if prov_docs:
        # Merge the richest record.
        prov_docs.sort(key=lambda item: sum(1 for k in ("binary", "patch", "config", "item_set") if k in item[1]), reverse=True)
        rel, obj = prov_docs[0]
        rec = normalize_provenance(obj)
        rec["_source"] = rel
    if binary_override:
        rec.setdefault("binary", {})
        rec["binary"]["path"] = str(binary_override)
        rec["binary"]["sha256"] = sha256_file(binary_override)
    if sources_override:
        rec["sources"] = [{"path": str(p)} for p in sources_override]

    if not rec:
        if identity_required:
            add(checks, "provenance.missing", "invalid", "fail",
                "no provenance record and no --binary/--source override; identity cannot be checked")
        else:
            add(checks, "provenance.missing", "invalid", "skip",
                "no provenance record (identity not required for this class)")
        return {"identity_required": identity_required, "present": False}

    missing: list[str] = []
    mismatches: list[str] = []
    verified: list[str] = []
    for field_name in ("binary", "patch", "config", "item_set"):
        entry = rec.get(field_name) or {}
        sha = norm_sha(entry.get("sha256"))
        path = resolve_path(entry.get("path"), base=art.root)
        descriptor = entry.get("descriptor")
        if not entry or (not sha and not path and not descriptor):
            missing.append(field_name)
            continue
        if path and path.exists():
            actual = sha256_file(path)
            if sha and actual != sha:
                mismatches.append(f"{field_name}: recorded {sha[:12]} != actual {actual[:12]} ({relpath(path)})")
            else:
                verified.append(f"{field_name}={sha[:12] if sha else actual[:12]} @ {relpath(path)}")
        elif field_name == "patch" and (sha == EMPTY_SHA256 or entry.get("note") == "no patch"):
            verified.append("patch=empty")
        elif descriptor and sha:
            verified.append(f"{field_name}=descriptor:{sha[:12]}")
        elif field_name == "binary" and not path:
            missing.append("binary")
        else:
            mismatches.append(f"{field_name}: path not found and no verifiable descriptor ({entry.get('path')!r})")

    if missing:
        if identity_required:
            add(checks, "provenance.completeness", "invalid", "fail",
                "provenance record is incomplete: missing " + ", ".join(missing))
        else:
            add(checks, "provenance.completeness", "invalid", "skip",
                "provenance partial: missing " + ", ".join(missing))
    if mismatches:
        add(checks, "provenance.file_mismatch", "invalid", "fail",
            "; ".join(mismatches), mismatches)
    elif verified:
        add(checks, "provenance.file_mismatch", "invalid", "pass",
            "sha-pinned artifacts verified: " + "; ".join(verified))

    # Binary (process image) vs recorded result sha.
    binary_entry = rec.get("binary") or {}
    binary_path = resolve_path(binary_entry.get("path"), base=art.root)
    binary_sha = norm_sha(binary_entry.get("sha256"))
    if binary_path and binary_path.exists() and not binary_sha:
        binary_sha = sha256_file(binary_path)

    image_entry = rec.get("process_image") or {}
    image_path = resolve_path(image_entry.get("path"), base=art.root)
    if not image_path and image_entry.get("pid"):
        image_path = live_process_image(int(image_entry["pid"]))
    if not image_path and pid:
        image_path = live_process_image(int(pid))
    if image_path and image_path.exists() and binary_sha:
        image_sha = sha256_file(image_path)
        if image_sha != binary_sha:
            add(checks, "provenance.image_mismatch", "invalid", "fail",
                f"process image {relpath(image_path)} sha {image_sha} != recorded binary sha {binary_sha}",
                [f"image_sha={image_sha}", f"recorded_binary_sha={binary_sha}"])
        else:
            add(checks, "provenance.image_mismatch", "invalid", "pass",
                f"process image sha == recorded binary sha ({binary_sha[:12]})")

    result_shas = collect_result_shas(art)
    if result_shas and binary_sha:
        for label, value in result_shas:
            if value != binary_sha:
                add(checks, "provenance.image_mismatch", "invalid", "fail",
                    f"result {label} records binary sha {value}, but the actual image is {binary_sha}",
                    [f"{label}={value}", f"image_sha={binary_sha}"])
                break
        else:
            add(checks, "provenance.recorded_binary_sha", "invalid", "pass",
                f"result-recorded binary sha matches actual image ({binary_sha[:12]})")
    elif result_shas:
        add(checks, "provenance.recorded_binary_sha", "invalid", "skip",
            "result records a binary sha but no actual binary path was available")
    elif binary_sha:
        add(checks, "provenance.recorded_binary_sha", "invalid", "skip",
            "no result-recorded binary sha to compare")
    else:
        add(checks, "provenance.recorded_binary_sha", "invalid", "skip",
            "no binary sha in provenance or result")

    # Staleness: newest claimed source must not be newer than the binary.
    if binary_path and binary_path.exists():
        binary_mtime = binary_path.stat().st_mtime
        newer: list[str] = []
        for src in rec.get("sources") or []:
            src_path = resolve_path(src.get("path") if isinstance(src, dict) else src, base=art.root)
            if src_path and src_path.exists() and src_path.stat().st_mtime > binary_mtime + 0.5:
                newer.append(f"{relpath(src_path)} ({_dt.datetime.fromtimestamp(src_path.stat().st_mtime).isoformat(timespec='seconds')})")
        if newer:
            add(checks, "build.stale_binary", "invalid", "fail",
                f"binary {relpath(binary_path)} predates claimed source(s): " + "; ".join(newer),
                newer)
        else:
            add(checks, "build.stale_binary", "invalid", "pass",
                f"binary is newer than all {len(rec.get('sources') or [])} claimed source(s)")
    else:
        add(checks, "build.stale_binary", "invalid", "skip",
            "no binary path available for the staleness check")
    if klass == "build" and not (rec.get("sources") or []):
        add(checks, "build.stale_unverifiable", "invalid", "fail",
            "build card requires at least one claimed source path; a binary with no sources cannot be proven fresh")

    rec["identity_required"] = identity_required
    rec["present"] = True
    return rec


def load_prereg(art: Artifacts, prereg_path: Optional[Path]) -> tuple[dict, Optional[Path]]:
    if prereg_path is None:
        docs = art.find(is_prereg)
        if docs:
            return dict(docs[0][1]), None
        return {}, None
    path = Path(prereg_path)
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    if not path.exists():
        return {"_error": f"prereg file not found: {path}"}, path
    raw = path.read_text(encoding="utf-8", errors="replace")
    obj: dict[str, Any] = {"_file": str(path), "_sha256": sha256_file(path), "_raw": raw}
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            obj.update(parsed)
            obj["_parsed"] = "json"
    except Exception:
        obj["_parsed"] = "text"
        m = (re.search(r"(\d+)\s*paired\s+(?:differences|missions|pairs|observations)", raw, re.I)
             or re.search(r"=\s*(\d+)\s*paired", raw, re.I))
        if m:
            obj.setdefault("n_planned", int(m.group(1)))
        m = re.search(r"\bn\s*=\s*(\d+)", raw)
        if m and "n_planned" not in obj:
            obj["n_planned"] = int(m.group(1))
        if "n_planned" not in obj:
            m = re.search(r"(\d+)\s*(?:paired|pairs|missions|reps)", raw, re.I)
            if m:
                obj["n_planned"] = int(m.group(1))
        m = re.search(r"\bsd\s*[=:]\s*([0-9.]+)", raw, re.I)
        if m:
            obj.setdefault("assumed_sd", float(m.group(1)))
        m = re.search(r"\bMDE\b\s*[=:]\s*([0-9.]+)", raw)
        if m:
            obj.setdefault("mde", float(m.group(1)))
        m = re.search(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?)", raw)
        if m:
            obj.setdefault("prereg_ts", m.group(1))
    return obj, path


def check_prereg(checks: list[Check], art: Artifacts, prereg: dict, prereg_path: Optional[Path],
                 klass: str) -> dict:
    if prereg.get("_error"):
        add(checks, "prereg.unreadable", "invalid", "fail", prereg["_error"])
        return prereg
    if not prereg:
        add(checks, "prereg.missing", "invalid", "skip", "no prereg supplied or found")
        return prereg

    n_planned = safe_int(prereg.get("n_planned") or prereg.get("n") or prereg.get("n_plan"))
    assumed_sd = safe_float(prereg.get("assumed_sd") or prereg.get("sd"))
    mde = safe_float(prereg.get("mde") or prereg.get("mde_at_n") or prereg.get("target_effect"))
    alpha = safe_float(prereg.get("alpha")) or 0.05
    power = safe_float(prereg.get("power")) or 0.80
    n_required_given = safe_int(prereg.get("n_required"))
    n_required = n_required_given or power_required_n(assumed_sd, mde, alpha, power)
    prereg_ts = parse_ts(prereg.get("prereg_ts") or prereg.get("created") or prereg.get("minted_at"))

    result_ts = None
    for rel, obj in art.dict_docs():
        if is_result(obj):
            result_ts = parse_ts(obj.get("run_ts") or obj.get("finished_at") or obj.get("completed_at"))
            if result_ts:
                break
    if result_ts is None:
        for path in art.files:
            if prereg_path and path.resolve() == prereg_path.resolve():
                continue
            if path.suffix.lower() in {".json", ".log", ".txt", ".csv", ".jsonl"}:
                try:
                    result_ts = _dt.datetime.fromtimestamp(path.stat().st_mtime)
                except OSError:
                    continue
    if prereg_ts and result_ts:
        cmp = ts_compare(prereg_ts, result_ts)
        if cmp is not None and cmp > 0:
            add(checks, "prereg.after_data", "invalid", "fail",
                f"prereg timestamp {prereg_ts.isoformat()} is after the data timestamp {result_ts.isoformat()}",
                [f"prereg_ts={prereg_ts.isoformat()}", f"data_ts={result_ts.isoformat()}"])
        else:
            add(checks, "prereg.after_data", "invalid", "pass",
                f"prereg minted at {prereg_ts.isoformat()} <= data at {result_ts.isoformat()}")
    elif prereg_path and prereg_path.exists():
        data_mtime = None
        for path in art.files:
            if path.resolve() == prereg_path.resolve():
                continue
            try:
                mt = path.stat().st_mtime
            except OSError:
                continue
            data_mtime = mt if data_mtime is None else max(data_mtime, mt)
        if data_mtime is not None and prereg_path.stat().st_mtime > data_mtime + 2.0:
            add(checks, "prereg.after_data", "invalid", "fail",
                "prereg file mtime is after the newest data artifact mtime")
        elif data_mtime is not None:
            add(checks, "prereg.after_data", "invalid", "pass",
                "prereg file mtime <= newest data artifact mtime")
    else:
        add(checks, "prereg.after_data", "invalid", "skip",
            "no timestamps available to order prereg vs data")

    observed_n = None
    for rel, obj in art.dict_docs():
        if is_memetic_summary(obj):
            pooled = (obj.get("paired_ON_vs_OFF") or {}).get("score") or {}
            observed_n = safe_int(pooled.get("n")) or observed_n
        if is_result(obj):
            observed_n = first_int(obj, ("n", "paired_n", "n_pairs", "n_observed")) or observed_n
    if observed_n is None:
        observed_n = n_planned

    prereg["n_planned"] = n_planned
    prereg["assumed_sd"] = assumed_sd
    prereg["mde"] = mde
    prereg["alpha"] = alpha
    prereg["power"] = power
    prereg["n_required"] = n_required
    prereg["observed_n"] = observed_n

    if n_required is not None:
        if n_planned is not None and n_planned < n_required:
            add(checks, "prereg.planned_underpowered", "invalid", "fail",
                f"planned n={n_planned} < n_required={n_required} "
                f"(sd={assumed_sd}, mde={mde}, alpha={alpha}, power={power})",
                [f"n_planned={n_planned}", f"n_required={n_required}"])
        else:
            add(checks, "prereg.planned_underpowered", "invalid", "pass",
                f"planned n={n_planned}, n_required={n_required}")
        if observed_n is not None and observed_n < n_required:
            add(checks, "prereg.underpowered", "invalid", "fail",
                f"observed n={observed_n} < n_required={n_required}; no negative claim is licensed",
                [f"observed_n={observed_n}", f"n_required={n_required}"])
        else:
            add(checks, "prereg.underpowered", "invalid", "pass",
                f"observed n={observed_n} >= n_required={n_required}")
    else:
        add(checks, "prereg.underpowered", "invalid", "skip",
            "n_required not stated and cannot be computed (need assumed_sd and mde)")

    # prereg hash vs result-recorded hash
    rec_sha = None
    for rel, obj in art.dict_docs():
        rec_sha = norm_sha(obj.get("prereg_sha256") or obj.get("prereg_sha"))
        if rec_sha:
            break
    if rec_sha and prereg_path and prereg_path.exists():
        actual = sha256_file(prereg_path)
        if rec_sha != actual:
            add(checks, "prereg.sha_mismatch", "invalid", "fail",
                f"result records prereg_sha256={rec_sha}, file is {actual}")
        else:
            add(checks, "prereg.sha_mismatch", "invalid", "pass",
                "result-recorded prereg sha matches the file")
    return prereg


def _decision_like(value: Any) -> Optional[str]:
    if value is None:
        return "UNMEASURED"
    if isinstance(value, bool):
        return "KEEP" if value else "REVERT"
    s = str(value).strip()
    if not s:
        return "UNMEASURED"
    up = s.upper()
    if up in {"KEEP", "REVERT", "UNMEASURED", "NULL", "NONE"}:
        return "UNMEASURED" if up in {"NULL", "NONE"} else up
    low = s.lower()
    if any(word in low for word in ("no benefit", "no measurable", "no effect", "not distinguishable", "not measurable")):
        return "NO_BENEFIT_TEXT"
    if "keep" in low and "revert" not in low:
        return "KEEP"
    if "revert" in low:
        return "REVERT"
    return None


def collect_decisions(art: Artifacts) -> list[tuple[str, str, dict]]:
    out: list[tuple[str, str, dict]] = []
    for rel, obj in art.dict_docs():
        # Never read a previous checker/calibration report's own fields as the
        # experiment's decision (a report contains a `decision` sub-object and a
        # `verdict` string).
        if str(obj.get("schema", "")).startswith(("phoenix.experiment_invariants", "phoenix.incident_replay")):
            continue
        if "decision" in obj:
            kind = _decision_like(obj.get("decision"))
            if kind:
                out.append((rel, kind, obj))
        if isinstance(obj.get("adopted"), bool):
            out.append((rel, "KEEP" if obj["adopted"] else "REVERT", obj))
        verdict = obj.get("verdict")
        if isinstance(verdict, str):
            kind = _decision_like(verdict)
            if kind:
                out.append((rel, kind, obj))
        elif isinstance(verdict, dict) and "decision" in verdict:
            kind = _decision_like(verdict.get("decision"))
            if kind in {"KEEP", "REVERT", "UNMEASURED", "NO_BENEFIT_TEXT"}:
                out.append((rel, kind, obj))
    # de-duplicate (rel, kind)
    seen = set()
    uniq = []
    for item in out:
        key = (item[0], item[1])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(item)
    return uniq


def _extract_ci_gate_delta(obj: dict) -> tuple[Optional[float], Optional[float], Optional[float]]:
    ci_low = first_float(obj, ("ci_low", "ci95_low", "lower", "ci_lower", "ci95_pp_low"))
    ci_high = first_float(obj, ("ci_high", "ci95_high", "upper", "ci_upper", "ci95_pp_high"))
    ci = obj.get("ci95") or obj.get("ci") or obj.get("confidence_interval") or obj.get("ci95_pct") or obj.get("ci_pct") or obj.get("ci95_pp")
    if isinstance(ci, (list, tuple)) and len(ci) >= 2:
        ci_low = safe_float(ci[0]) if ci_low is None else ci_low
        ci_high = safe_float(ci[1]) if ci_high is None else ci_high
    elif isinstance(ci, str):
        nums = re.findall(r"-?\d+(?:\.\d+)?", ci)
        if len(nums) >= 2:
            ci_low = safe_float(nums[0]) if ci_low is None else ci_low
            ci_high = safe_float(nums[1]) if ci_high is None else ci_high
    gate = first_float(obj, ("gate", "gate_pct", "mde", "mde_pp", "threshold", "decision_gate", "gate_pct_points"))
    delta = first_float(obj, ("delta", "mean_diff", "effect", "delta_pct", "diff_pp", "effect_size"))
    return ci_low, gate, delta


def check_decisions(checks: list[Check], art: Artifacts, prereg: dict, klass: str) -> dict:
    decisions = collect_decisions(art)
    if not decisions:
        add(checks, "decision.vocabulary", "invalid", "skip", "no decision field found")
        return {"present": False}
    n_required = safe_int(prereg.get("n_required"))
    observed_n = safe_int(prereg.get("observed_n"))
    n = observed_n or safe_int(prereg.get("n_planned"))
    out: dict[str, Any] = {"present": True, "values": []}
    for rel, kind, obj in decisions:
        out["values"].append({"source": rel, "decision": kind})
        if kind not in {"KEEP", "REVERT", "UNMEASURED"}:
            add(checks, "decision.vocabulary", "invalid", "fail",
                f"{rel}: decision={obj.get('decision')!r} is not one of KEEP/REVERT/UNMEASURED(decision=null)",
                [rel])
            if kind == "NO_BENEFIT_TEXT" and n is not None and n_required is not None and n < n_required:
                add(checks, "decision.unlicensed_null", "invalid", "fail",
                    f"{rel}: a 'no benefit' claim at n={n} < n_required={n_required}; "
                    "the only licensed verdict is UNMEASURED (decision=null)", [rel])
        else:
            add(checks, "decision.vocabulary", "invalid", "pass",
                f"{rel}: decision={kind}")

        ci_low, gate, delta = _extract_ci_gate_delta(obj)
        out["ci_low"] = ci_low
        out["gate"] = gate
        out["delta"] = delta
        if kind == "KEEP":
            if ci_low is not None and ci_low <= 0:
                add(checks, "decision.ci_excludes_zero", "invalid", "fail",
                    f"{rel}: KEEP at ci_low={ci_low} <= 0", [rel])
            if ci_low is not None and gate is not None:
                if ci_low < gate:
                    add(checks, "quality_ab.point_estimate_promotion", "invalid", "fail",
                        f"{rel}: KEEP on a point estimate; ci_low={ci_low} < gate={gate}", [rel])
                else:
                    add(checks, "quality_ab.point_estimate_promotion", "invalid", "pass",
                        f"{rel}: ci_low={ci_low} >= gate={gate}")
            elif delta is not None and gate is not None and delta < gate:
                add(checks, "quality_ab.point_estimate_promotion", "invalid", "fail",
                    f"{rel}: KEEP at delta={delta} < gate={gate} with no CI", [rel])
        if kind == "UNMEASURED":
            add(checks, "decision.unmeasured_ok", "invalid", "pass",
                f"{rel}: UNMEASURED (decision=null) is always a legal vocabulary value")
    return out


def check_distribution(checks: list[Check], art: Artifacts, facts: dict) -> None:
    stats = collect_prompt_stats(art)
    facts["prompt_stats"] = stats
    max_prompt = stats.get("max")
    p50 = stats.get("p50")
    slot = stats.get("slot")
    if max_prompt is None:
        add(checks, "distribution.prompt_bomb", "warning", "skip", "no prompt-size evidence")
        return
    bomb = False
    reasons = []
    if p50 and max_prompt > 100 * p50:
        bomb = True
        reasons.append(f"max {max_prompt} > 100*p50 ({100 * p50})")
    if max_prompt > DEFAULT_PROMPT_CAP:
        bomb = True
        reasons.append(f"max {max_prompt} > cap {DEFAULT_PROMPT_CAP}")
    if bomb:
        add(checks, "distribution.prompt_bomb", "warning", "fail",
            "prompt-size outlier: " + "; ".join(reasons),
            [f"max_prompt_chars={max_prompt}", f"p50={p50}", f"p95={stats.get('p95')}"])
    else:
        add(checks, "distribution.prompt_bomb", "warning", "pass",
            f"max prompt {max_prompt} chars within guard")
    if slot and max_prompt > slot * 1.2:
        add(checks, "distribution.prompt_over_slot", "warning", "fail",
            f"max prompt {max_prompt} chars > 1.2*slot ({int(slot * 1.2)})")
    elif slot:
        add(checks, "distribution.prompt_over_slot", "warning", "pass",
            f"max prompt {max_prompt} <= 1.2*slot {slot}")


# ---------------------------------------------------------------------------
# Report assembly
# ---------------------------------------------------------------------------

def build_report(klass: str, root: Path, prereg_path: Optional[Path], strict: bool,
                 ruleset: str, binary: Optional[Path], sources: Sequence[Path],
                 pid: Optional[int]) -> Report:
    art = Artifacts(root)
    checks: list[Check] = []

    if not art.files or (not art.texts and not art.docs and not art.csvs):
        add(checks, "artifacts.none", "invalid", "fail",
            "no readable artifacts in the experiment directory; empty data is 'unknown', not 'feature off' (D3)",
            [str(root)])

    facts: dict[str, Any] = {}
    if klass == "delivery":
        facts = collect_delivery(art, klass)
        check_delivery(checks, art, facts, klass)
    elif klass == "quality_ab":
        facts = collect_delivery(art, klass)
        check_quality_ab(checks, art, facts, klass)
        # The quality card's mechanism gate must be asserted at the far side
        # too: producer rows without a consumed-units counter is exactly D2.
        if facts.get("rows_expected"):
            check_delivery(checks, art, facts, klass)
    elif klass == "build":
        check_build(checks, art, facts, klass)
    elif klass == "test":
        check_test(checks, art, facts, klass)
    elif klass == "representation":
        facts = collect_delivery(art, klass)
        check_representation(checks, art, facts, klass)
        if (facts.get("rows_attempted") or 0) > 0:
            check_delivery(checks, art, facts, klass)
    elif klass == "config":
        check_config(checks, art, facts, klass)
    elif klass == "reliability":
        check_reliability(checks, art, facts, klass)
    elif klass == "selfmod":
        check_selfmod(checks, art, facts, klass)
    else:
        raise ValueError(f"unsupported class: {klass}")

    prov = check_provenance(checks, art, klass, strict, binary, sources, pid)
    prereg, found_prereg_path = load_prereg(art, prereg_path)
    prereg = check_prereg(checks, art, prereg, found_prereg_path, klass)
    decision = check_decisions(checks, art, prereg, klass)
    check_distribution(checks, art, facts)

    if ruleset == "hard":
        # Keep only the three hard gates.  Do not add a synthetic failure here:
        # the demotion is reported in Report.ruleset, not in the verdict.
        checks = [c for c in checks if c.id in HARD_RULES]

    invalid_fails = [c for c in checks if c.failed and c.severity == "invalid"]
    warning_fails = [c for c in checks if c.failed and c.severity == "warning"]
    if invalid_fails:
        verdict = "invalid"
    elif warning_fails:
        verdict = "warning"
    else:
        verdict = "valid"
    first = (invalid_fails or warning_fails or [None])[0]
    return Report(
        schema=SCHEMA,
        checker_version=CHECKER_VERSION,
        invariants=klass,
        dir=str(root),
        verdict=verdict,
        first_violation=first.id if first else None,
        checks=checks,
        facts=facts,
        provenance=prov,
        prereg=prereg,
        decision=decision,
        ruleset=ruleset,
        generated_at=now_iso(),
    )


def report_to_json(report: Report) -> dict:
    data = asdict(report)
    data["check_count"] = len(report.checks)
    data["failed"] = [c.id for c in report.checks if c.failed]
    return data


def print_report(report: Report) -> None:
    print(f"INVARIANTS {report.invariants}  dir={report.dir}")
    print(f"verdict={report.verdict.upper()}  first_violation={report.first_violation or '-'}")
    for c in report.checks:
        if c.status == "skip":
            continue
        marker = "FAIL" if c.failed else "PASS"
        print(f"  {marker:4s} {c.severity:7s} {c.id}: {c.detail}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fail-closed Phoenix experiment invariant checker (v10.1).",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--dir", required=True, help="experiment artifact directory")
    parser.add_argument("--invariants", required=True, dest="klass",
                        help="class: delivery|quality_ab|build|test|representation|config|reliability|selfmod")
    parser.add_argument("--prereg", help="pre-registration JSON (or markdown) file")
    parser.add_argument("--json", dest="json_out", help="write the full integrity report here")
    parser.add_argument("--binary", help="actual process image / output binary to hash")
    parser.add_argument("--source", action="append", default=[], help="claimed source file (repeatable)")
    parser.add_argument("--pid", type=int, help="live PID whose image must match the recorded binary sha")
    parser.add_argument("--strict-provenance", action="store_true",
                        help="missing provenance fields are invalid for every class")
    parser.add_argument("--ruleset", choices=["full", "hard"], default="full",
                        help="full card, or only the three hard gates")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    klass = CLASS_ALIASES.get(str(args.klass).strip().lower())
    if not klass:
        print(f"error: unknown --invariants class {args.klass!r}; choose one of {sorted(set(CLASS_ALIASES.values()))}",
              file=sys.stderr)
        return 3
    root = Path(args.dir)
    if not root.is_absolute():
        root = (Path.cwd() / root).resolve()
    if not root.exists():
        print(f"error: --dir does not exist: {root}", file=sys.stderr)
        return 3
    source_paths = []
    for s in args.source:
        p = Path(s)
        source_paths.append(p if p.is_absolute() else (REPO_ROOT / p))
    try:
        report = build_report(
            klass=klass,
            root=root,
            prereg_path=Path(args.prereg) if args.prereg else None,
            strict=args.strict_provenance,
            ruleset=args.ruleset,
            binary=Path(args.binary) if args.binary else None,
            sources=source_paths,
            pid=args.pid,
        )
    except Exception as exc:  # fail closed, never print a traceback as a pass
        print(f"error: checker failed: {exc}", file=sys.stderr)
        return 3

    if args.json_out:
        out = Path(args.json_out)
        if not out.is_absolute():
            out = (Path.cwd() / out).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report_to_json(report), indent=2, ensure_ascii=False), encoding="utf-8")
    if not args.quiet:
        print_report(report)
    if report.verdict == "invalid":
        return 2
    if report.verdict == "warning":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

