#!/usr/bin/env python3
"""ShortGoal code bridge: A1.4 free-A harness adapted to a full-copy workspace.

Same five-tool / no-gate / no-budget agent, pointed at ONE full physical Phoenix
copy (the bridge workspace). It never writes to live production, the A1.4
candidate, E:\\phx_cand, or credentials. It talks to the isolated DeepSeek 1214
shim on 127.0.0.1:8097; no 8B and no local llama.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(os.environ.get("BRIDGE_ROOT", str(Path(__file__).resolve().parents[1])))
TREE = Path(os.environ.get("BRIDGE_WORKSPACE", str(ROOT.parents[1])))
DOCS = TREE / "doc"
ARCHIVE = ROOT / "harness" / "a1_archive.jsonl"
BEST_JSON = ROOT / "harness" / "a1_best.json"
LAST8_JSON = ROOT / "harness" / "a1_last8.json"
EXEMPLARS_JSON = ROOT / "harness" / "a1_exemplars.json"
DOCS_INDEX_JSON = ROOT / "harness" / "a1_docs_index.json"
RUN_DIR = Path(os.environ.get("BRIDGE_RUN_DIR", str(ROOT / "runs" / "current")))
DESIGN_BRIEF_PATH = Path(os.environ.get("BRIDGE_BRIEF", str(ROOT / "shortgoal_bridge_brief.md")))
# Retained archive used by history() for compact, verbatim KEEP diff evidence.
_ARCHIVE_ROOT = Path(os.environ.get(
    "BRIDGE_ARCHIVE_ROOT", r"E:\phx_data\research\side1_ab_20261219\archive"))
PATCH_DIR = _ARCHIVE_ROOT / "ALL_CANDIDATES"
KEEP_DIR = _ARCHIVE_ROOT / "BY_OUTCOME" / "KEEP"

CRED = Path(os.environ.get("BRIDGE_CRED_DIR", r"E:\phx_data"))
# Provider URL/token are owned by the isolated DeepSeek 1214 shim.
BASE = os.environ.get("BRIDGE_SHIM_URL", "http://127.0.0.1:8097/v1").rstrip("/")
KEY = os.environ.get("BRIDGE_SHIM_KEY", "local")
MODEL = "deepseek-v4.1-flash-1214"
SHORTGOAL = os.environ.get("BRIDGE_GOAL", "add a guard for n<=0 in plannedEditCount")

PROVIDER_ATTEMPTS = 0

MAX_CALLS = None
MAX_PROMPT_TOKENS = None
TARGET_PROMPT_TOKENS = 32_000
MAX_EDIT_CHARS = 20_000
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_READ_LINES = 100
# Rolling-state ledger: raw tool messages stay limited to last-5, but these compact
# observations/seen-file entries persist beyond that window in the A1 STATE message.
OBS_LEDGER_MAX = 12
SEEN_FILES_MAX = 24
OBS_EXCERPT_CHARS = 220
PATCH_READ_MAX = 4
PATCH_READ_EXCERPT_CHARS = 700
PATCH_CONTENT_CHARS = 10_000
PATCH_FULL_RENDER_MAX = 1

DENY_DIRS = {
    ".git", "test", "tests", "test-tools", "bench", "benchmarks", "hidden",
    "GGUF_models", "outsides", "Python314", "poppler-25.12.0", "build",
    "runtime_store", "node_modules", ".remote_ref", "__pycache__", "dist",
    "target", ".venv", "venv", "robots",
}
BIN_EXT = {
    ".gguf", ".ggml", ".bin", ".exe", ".dll", ".so", ".a", ".lib", ".obj", ".o",
    ".pdb", ".pyc", ".pyd", ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp",
    ".mp4", ".avi", ".mov", ".mkv", ".wav", ".mp3", ".flac", ".ogg", ".npz",
    ".npy", ".pt", ".pth", ".onnx", ".safetensors", ".zip", ".7z", ".tar", ".gz",
    ".bz2", ".xz", ".sqlite", ".db", ".db-wal", ".db-shm", ".pdf", ".docx",
    ".xlsx", ".pptx", ".f32", ".f16", ".model",
}
TEXT_EXT = {".cpp", ".hpp", ".h", ".hh", ".hxx", ".c", ".cc", ".inc", ".inl",
            ".py", ".json", ".md", ".txt", ".yaml", ".yml", ".prompt", ".patch"}

SYSTEM = """You are the Phoenix ShortGoal code bridge, a low-context coding agent.
You edit ONE real full physical copy of Phoenix through the 5 advertised tools:
search, outline, read_slice, edit, history. The file tools are real: search and
read_slice see the copy, and edit writes the copy immediately.

The goal comes from the supervisor's SELF-MOD shortGoal list. Your job is to
make a real, minimal, coherent source edit in this copy that implements it.
A text suggestion, a patch printed in prose, or a description is NOT an edit and
does not count. Use edit(path, old, new) or edit(path, start, end, replacement)
to write the file. Then reply exactly DONE.

Rules:
- Never touch tests, evaluators, benchmarks, hidden data, credentials, .git,
  build/runtime outputs, or anything outside the workspace copy.
- Do not print a FILE/OLD/NEW patch as the final answer. Apply it with edit.
- Read only the slices needed. Make as many read/search/edit calls as the goal
  needs; there are no A-side gates, forced-edit gates, checkpoints, call caps,
  token caps, or budgets.
- You cannot run a benchmark or claim a B result. The supervisor handles the
  build and the adoption check separately.
- If the goal is already satisfied in the source, say what you found and still
  make the smallest justified improvement or comment fix that advances it; do
  not stop with zero edits merely because you believe it is already present.
"""
# The system prompt is intentionally short; do not add the legacy code map.

CHANGE_KEYS = ("MECHANISM", "TARGET", "FILES", "EXPECTED", "STOP")


def _is_reparse(p: Path) -> bool:
    try:
        if p.is_symlink():
            return True
        st = os.stat(p, follow_symlinks=False)
        return bool(getattr(st, "st_file_attributes", 0) & 0x400)
    except OSError:
        return True


def allowed(rel: str) -> bool:
    rel = str(rel).replace("\\", "/")
    if rel.startswith("/") or (len(rel) > 1 and rel[1] == ":"):
        return False
    parts = rel.split("/")
    if ".." in parts:
        return False
    if any(p in DENY_DIRS for p in parts):
        return False
    low = rel.lower()
    name = parts[-1].lower()
    if name.startswith("test_") or "_test" in name:
        return False
    if any(x in name for x in ("bench", "holdout", "cases", "eval")):
        return False
    if name.endswith((".env", ".pem", ".key")) or "credential" in low or "secret" in low:
        return False
    if Path(rel).suffix.lower() in BIN_EXT:
        return False
    if ".deepseek_" in low:
        return False
    return True


def _walk_text(root: Path, *, docs: bool = False):
    for dp, dn, fn in os.walk(root, topdown=True, followlinks=False):
        keep = []
        for d in dn:
            if (not docs and d in DENY_DIRS) or d in {".git", "__pycache__", "node_modules"}:
                continue
            if _is_reparse(Path(dp) / d):
                continue
            keep.append(d)
        dn[:] = keep
        for f in fn:
            p = Path(dp) / f
            if _is_reparse(p):
                continue
            if p.suffix.lower() not in TEXT_EXT:
                continue
            try:
                if p.stat().st_size > MAX_FILE_BYTES:
                    continue
            except OSError:
                continue
            yield p


def _rel(p: Path) -> str:
    try:
        return p.relative_to(TREE).as_posix()
    except ValueError:
        return p.relative_to(DOCS).as_posix()


def _compile(pattern: str):
    raw = str(pattern or "").strip()
    if not raw:
        return re.compile(r"(?!)", re.I)
    if re.search(r"[.*+?()\[\]{}|^$\\]", raw):
        try:
            return re.compile(raw, re.I)
        except re.error:
            return re.compile(re.escape(raw), re.I)
    terms = [re.escape(t) for t in re.split(r"\s+", raw) if t]
    return re.compile("|".join(terms), re.I) if terms else re.compile(re.escape(raw), re.I)


def search(query: str, scope: str = "code", limit: int = 20):
    """Compact natural-language/regex search over docs, plugins, or candidate source."""
    limit = max(1, min(20, int(limit or 20)))
    q = str(query or "").strip()
    natural = bool(q) and not re.search(r"[.*+?()\[\]{}|^$\\]", q)
    terms = [t.lower() for t in re.split(r"\s+", q) if t] if natural else None
    rx = None if natural else _compile(q)
    hits = []

    def add(rel, i, ln):
        if terms is not None:
            low = ln.lower()
            score = sum(1 for t in terms if t in low)
            if not score:
                return
        else:
            if not rx.search(ln):
                return
            score = 0
        hits.append((score, rel, i, ln.strip()[:180]))

    if scope in ("docs", "plugins"):
        roots = [(DOCS, True)]
        # Candidate root READMEs are docs too.
        for name in ("README.md", "README_SOFTWARE.md", "README_RSI_SELFMOD_20261213.md",
                     "ai_readme.md"):
            p = TREE / name
            if p.is_file():
                roots.append((p, False))
        for root, is_dir in roots:
            files = _walk_text(root, docs=is_dir) if is_dir else [root]
            for p in files:
                try:
                    text = p.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                for i, ln in enumerate(text.splitlines(), 1):
                    add(("DOCS/" if is_dir else "") + _rel(p), i, ln)
        hits.sort(key=lambda x: (-x[0], x[1], x[2]))
        return "\n".join(f"{a}:{b}: {c}" for _, a, b, c in hits[:limit]) or "(no matches)"
    # Code or plugins: search candidate source, skipping heavy trees.
    for p in _walk_text(TREE):
        rel = _rel(p)
        if not allowed(rel):
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for i, ln in enumerate(text.splitlines(), 1):
            add(rel, i, ln)
    hits.sort(key=lambda x: (-x[0], x[1], x[2]))
    return "\n".join(f"{a}:{b}: {c}" for _, a, b, c in hits[:limit]) or "(no matches)"


def outline(path: str, limit: int = 80):
    """Return class/function/declaration lines for one allowed file (code or DOCS/)."""
    raw = str(path).replace("\\", "/").strip("/")
    is_doc = raw.lower().startswith(("docs/", "doc/"))
    if is_doc:
        rel = raw.split("/", 1)[1]
        if ".." in rel.split("/"):
            return "denied: path not readable"
        p = DOCS / rel
        if p.suffix.lower() not in (".md", ".txt", ".patch"):
            return "denied: only markdown/text/patch docs are readable"
        label = "DOCS/" + rel
    else:
        rel = raw
        if not allowed(rel):
            return "denied: path not readable"
        p = TREE / rel
        label = rel
    if not p.is_file():
        return f"not a file: {label}"
    try:
        if p.stat().st_size > MAX_FILE_BYTES:
            return "too large"
        text = p.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return f"read error: {exc}"
    decl = re.compile(
        r"^\s*(class|struct|enum|namespace|template|def |static |void |bool |int |long |"
        r"float |double |std::|auto |using |typedef |#define |inline )")
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        if decl.match(line):
            out.append(f"{i}: {line.strip()[:180]}")
            if len(out) >= int(limit or 80):
                out.append(f"... (outline truncated; use read_slice)")
                break
    return ("\n".join(out) or "(no declarations matched)")[:8000]


def read_slice(path: str, start: int = 1, end: int = 0):
    """Read at most 100 lines of one allowed code file or a read-only DOCS/ file."""
    raw = str(path).replace("\\", "/").strip("/")
    is_doc = raw.lower().startswith(("docs/", "doc/"))
    if is_doc:
        rel = raw.split("/", 1)[1]
        if ".." in rel.split("/"):
            return "denied: path not readable"
        p = DOCS / rel
        if p.suffix.lower() not in (".md", ".txt", ".patch"):
            return "denied: only markdown/text/patch docs are readable"
        label = "DOCS/" + rel
    else:
        rel = raw
        if not allowed(rel):
            return "denied: path not readable"
        p = TREE / rel
        label = rel
    if not p.is_file():
        return f"not a file: {label}"
    try:
        if p.stat().st_size > MAX_FILE_BYTES:
            return "file too large for a read slice"
        with p.open("rb") as fh:
            if b"\x00" in fh.read(4096):
                return "binary file refused"
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        return f"read error: {exc}"
    start = max(1, int(start or 1))
    end = int(end or 0)
    if end <= 0:
        end = start + MAX_READ_LINES - 1
    end = min(len(lines), end)
    if end - start + 1 > MAX_READ_LINES:
        end = start + MAX_READ_LINES - 1
    out = "\n".join(f"{i}: {lines[i - 1]}" for i in range(start, min(end, len(lines)) + 1))
    return (out or "(empty)")[:8000]


def edit(path: str, start: int = 1, end: int = 0, replacement: str = "",
         old=None, new=None):
    """Edit one allowed file by line range or by a unique exact-match substring.

    Range form: edit(path, start, end, replacement). Exact-match (apply_edit-style)
    form: edit(path, old, new) replaces one unique occurrence of old with new.
    """
    rel = str(path).replace("\\", "/").strip("/")
    if rel.lower().startswith(("docs/", "doc/")):
        return "denied: the docs corpus is read-only"
    if not allowed(rel):
        return "denied: path not editable"
    p = TREE / rel
    if not p.is_file():
        return f"not a file: {rel}"
    if old is not None or new is not None:
        # Familiar apply_edit(path, old, new) semantics without adding a 6th tool.
        if old is None or new is None:
            return "edit failed: apply_edit form requires both old and new"
        old_s, new_s = str(old), str(new)
        if not old_s:
            return "edit failed: apply_edit old string is empty"
        if old_s == new_s:
            return "edit failed: apply_edit old and new are identical"
        if len(new_s) > MAX_EDIT_CHARS:
            return "edit failed: replacement too large (use a smaller match)"
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            return f"read error: {exc}"
        count = text.count(old_s)
        if count == 0:
            return f"edit failed: apply_edit old string not found in {rel}"
        if count > 1:
            return (f"edit failed: apply_edit old string found {count} times in {rel}; "
                    "include more surrounding context or use edit(start,end)")
        updated_text = text.replace(old_s, new_s, 1)
        try:
            p.write_text(updated_text, encoding="utf-8", newline="\n")
        except OSError as exc:
            return f"edit error: {exc}"
        return (f"edited {rel} (apply_edit exact match; file now "
                f"{len(updated_text.splitlines())} lines)")
    try:
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        return f"read error: {exc}"
    start, end = int(start), int(end)
    if start < 1 or end < start or end > len(lines):
        return f"edit failed: range {start}-{end} outside 1-{len(lines)}"
    if len(replacement) > MAX_EDIT_CHARS:
        return "edit failed: replacement too large (use a smaller range)"
    new_lines = str(replacement).splitlines()
    updated = lines[:start - 1] + new_lines + lines[end:]
    try:
        p.write_text("\n".join(updated) + "\n", encoding="utf-8", newline="\n")
    except OSError as exc:
        return f"edit error: {exc}"
    return f"edited {rel} lines {start}-{end}; file now {len(updated)} lines (+{len(new_lines) - (end - start + 1)})"


def _load_archive():
    rows = []
    if ARCHIVE.exists():
        for line in ARCHIVE.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
    return rows


def _patch_text(row, cache=None):
    """Read one retained patch file (name only, never an arbitrary archive path)."""
    name = Path(str(row.get("patch") or "")).name
    if not name:
        return ""
    if cache is not None and name in cache:
        return cache[name]
    text = ""
    for base in (PATCH_DIR, KEEP_DIR):
        p = base / name
        try:
            if p.is_file():
                text = p.read_text(encoding="utf-8", errors="replace")
                break
        except OSError:
            continue
    if cache is not None:
        cache[name] = text
    return text


def _keep_diff_evidence(row, patch, terms, max_lines: int = 4):
    """Return compact changed-line evidence from a retained KEEP patch.

    Every returned (file, line) contains a literal line prefix copied from the
    patch. Nothing is synthesized from the model or inferred from metadata.
    """
    if not patch:
        return []
    current = ""
    cands = []
    order = 0
    for raw in patch.splitlines():
        m = re.match(r"diff --git a/(.*?) b/", raw)
        if m:
            current = m.group(1)
            continue
        if not current or raw.startswith(("+++", "---", "@@", "index ")):
            continue
        if not raw or raw[0] not in "+-":
            continue
        payload = raw[1:].strip()
        if not payload or payload in ("{", "}", "};", "*/", "/*"):
            continue
        low = raw.lower()
        score = float(sum(1 for t in terms if t and t in low))
        score += 0.25 * sum(1 for t in terms if t and t in current.lower())
        order += 1
        cands.append((score, order, current, raw))
    if not cands:
        return []
    positive = [c for c in cands if c[0] > 0]
    pool = positive if positive else cands
    pool.sort(key=lambda c: (-c[0], c[1]))
    out = []
    per_file = {}
    selected = set()
    # First pass keeps at most two lines per file; a second pass fills the budget
    # when one file is the only relevant source.
    for limit_per_file in (2, max(2, int(max_lines or 4))):
        for score, _, f, raw in pool:
            if len(out) >= int(max_lines or 4):
                break
            if per_file.get(f, 0) >= limit_per_file:
                continue
            core = raw[:180]
            if core not in patch:  # defence against any transformation/invention
                continue
            if (f, core) in selected:
                continue
            selected.add((f, core))
            out.append((f, core))
            per_file[f] = per_file.get(f, 0) + 1
        if len(out) >= int(max_lines or 4):
            break
    return out


def history(query: str, limit: int = 5):
    """Search the compact archive; KEEP matches include verbatim diff evidence."""
    rows = _load_archive()
    terms = [t.lower() for t in re.split(r"\s+", str(query or "").strip()) if t]
    if not terms:
        return "(usage: history query) No archive query."
    cache = {}
    scored = []
    for i, r in enumerate(rows):
        meta = " ".join([
            str(r.get("verdict")), str(r.get("tag")), " ".join(r.get("files") or []),
            " ".join(r.get("categories") or []), str(r.get("agg")),
        ]).lower()
        score = 4 * sum(meta.count(t) for t in terms)
        if r.get("verdict") == "KEEP":
            patch = _patch_text(r, cache)
            if patch:
                low = patch.lower()
                score += sum(min(low.count(t), 50) for t in terms)
        if score:
            scored.append((score, i, r))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    out = []
    for score, i, r in scored[:max(1, min(8, int(limit or 5)))]:
        files = ", ".join((r.get("files") or [])[:5])
        is_keep = r.get("verdict") == "KEEP"
        header = (
            f"[{r.get('ts')}] {r.get('verdict')} agg={r.get('agg')} "
            f"cat={','.join(r.get('categories') or [])} files={r.get('n_files')} lines={r.get('n_lines')}"
        )
        if is_keep:
            header += f" patch={Path(str(r.get('patch') or '')).name}"
            docs_patch = None
            for cand in sorted((DOCS / "patches").glob(f"*_{r.get('tag')}.patch")):
                docs_patch = cand
                break
            if docs_patch is not None:
                header += f" full_patch=DOCS/patches/{docs_patch.name}"
        out.append(header + f" | {files}")
        if is_keep:
            evidence = _keep_diff_evidence(r, _patch_text(r, cache), terms)
            if evidence:
                out.append("  KEEP-diff evidence (verbatim from retained patch; no generated claims):")
                for f, raw in evidence:
                    out.append(f"    {f}: {raw}")
    return ("\n".join(out) or "(no archive matches)")[:9000]


TOOLS = [
    {"type": "function", "function": {
        "name": "search", "description": "Search docs/plugins or code; docs include full KEEP patches, KEEP_MECHANISM_INDEX.md, and exact hunk files under docs/patches/hunks/; natural-language terms are OR-matched; returns <=20 compact path:line hits.",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string"}, "scope": {"type": "string", "enum": ["code", "docs", "plugins"]},
            "limit": {"type": "integer"}}, "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "outline", "description": "List declarations/headings for one file, <=80 lines.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}, "limit": {"type": "integer"}}, "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "read_slice", "description": "Read at most 100 numbered lines from one code file or a read-only DOCS/ file. Use narrow ranges; do not request whole files.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}, "start": {"type": "integer"}, "end": {"type": "integer"}},
            "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "edit", "description": "Modify one allowed file. Range form: edit(path,start,end,replacement) replaces a 1-based inclusive line range. Exact-match form: edit(path,old,new) replaces one unique substring (apply_edit-style, no line numbers). Read the relevant slice first.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}, "start": {"type": "integer"}, "end": {"type": "integer"},
            "replacement": {"type": "string"}, "old": {"type": "string"}, "new": {"type": "string"}},
            "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "history", "description": "Search prior A/B outcomes (all 330 archived candidates). KEEP matches include compact changed-line evidence copied verbatim from the retained KEEP patch; REVERT matches return file lists.",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string"}, "limit": {"type": "integer"}}, "required": ["query"]}}},
]
TOOL_MAP = {"search": search, "outline": outline, "read_slice": read_slice,
            "edit": edit, "history": history}


def dispatch(name: str, args: dict, state: dict):
    args = args or {}
    if name not in TOOL_MAP and name != "apply_edit":
        return f"unknown tool: {name}"
    # No contract/edit-phase gate: edits are allowed at any time.
    try:
        if name == "search":
            return search(args.get("query", ""), args.get("scope", "code"), args.get("limit", 20))
        if name == "outline":
            return outline(args.get("path", ""), args.get("limit", 80))
        if name == "read_slice":
            return read_slice(args.get("path", ""), args.get("start", 1), args.get("end", 0))
        if name == "edit":
            if args.get("old") is not None or args.get("new") is not None:
                return edit(args.get("path", ""), old=args.get("old"), new=args.get("new"))
            return edit(args.get("path", ""), args.get("start", 1), args.get("end", 0),
                        args.get("replacement", ""))
        # Familiar apply_edit(path, old, new) alias; not advertised as a 6th tool.
        if name == "apply_edit":
            return edit(args.get("path", ""), old=args.get("old"), new=args.get("new"))
        if name == "history":
            return history(args.get("query", ""), args.get("limit", 5))
    except Exception as exc:  # noqa: BLE001
        return f"TOOL ERROR {type(exc).__name__}: {exc}"
    return "tool error"


def parse_contract(text: str):
    if not text:
        return None
    upper = text.upper()
    if "CHANGE CONTRACT" not in upper and "MECHANISM:" not in upper:
        return None
    out = {}
    for key in CHANGE_KEYS:
        m = re.search(rf"{key}\s*:\s*(.+)", text, re.I)
        if m:
            out[key] = m.group(1).strip()[:500]
    # A MECHANISM-only placeholder is not a usable change contract.
    if all(k in out for k in ("MECHANISM", "TARGET", "FILES", "EXPECTED")):
        return out
    return None


def _usage_tokens(u: dict):
    u = u or {}
    cached = ((u.get("prompt_tokens_details") or {}).get("cached_tokens") or
              u.get("prompt_cache_hit_tokens") or 0)
    return {
        "prompt_tokens": int(u.get("prompt_tokens") or 0),
        "completion_tokens": int(u.get("completion_tokens") or 0),
        "total_tokens": int(u.get("total_tokens") or 0),
        "cached_tokens": int(cached or 0),
        "reasoning_tokens": int((u.get("completion_tokens_details") or {}).get("reasoning_tokens") or
                                u.get("reasoning_tokens") or 0),
    }


def _request_chat(messages, calls_used: int):
    body = {"model": MODEL, "messages": messages, "tools": TOOLS,
            "temperature": 0.2, "reasoning_effort": "medium"}
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    last = None
    global PROVIDER_ATTEMPTS
    for attempt in range(2):
        req = urllib.request.Request(
            BASE + "/chat/completions", data=data,
            headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json"},
            method="POST")
        PROVIDER_ATTEMPTS += 1
        try:
            with urllib.request.urlopen(req, timeout=900) as r:
                return json.loads(r.read().decode("utf-8", "replace")), attempt
        except urllib.error.HTTPError as exc:
            try:
                detail = exc.read().decode("utf-8", "replace")[:600]
            except Exception:
                detail = ""
            last = f"HTTP {exc.code}: {detail}"
            print(f"chat error {last}", flush=True)
            if exc.code == 403:
                raise RuntimeError("PROVIDER_QUOTA_403 " + last)
            if exc.code not in (429, 500, 502, 503, 504) or attempt == 1:
                raise RuntimeError("PROVIDER_HTTP " + last)
        except Exception as exc:  # noqa: BLE001
            last = f"{type(exc).__name__}: {exc}"
            print(f"chat error {last}", flush=True)
            if attempt == 1:
                raise RuntimeError("PROVIDER_ERROR " + last)
        time.sleep(3)
    raise RuntimeError("PROVIDER_ERROR " + str(last))


def _estimate_tokens(messages):
    # Conservative for a mixed English/code chat; the actual usage is authoritative.
    chars = len(json.dumps(messages, ensure_ascii=False))
    tool_chars = len(json.dumps(TOOLS, ensure_ascii=False))
    return int((chars + tool_chars) / 3.5)


def _compact(text, limit: int = OBS_EXCERPT_CHARS):
    s = " ".join(str(text or "").split())
    if len(s) > limit:
        s = s[:limit] + "..."
    return s


def _search_hits(result):
    hits = []
    for line in str(result or "").splitlines():
        m = re.match(r"^(.+?):(\d+): (.*)$", line)
        if m:
            hits.append((m.group(1), m.group(2), m.group(3)))
    return hits


def _note_seen_file(state, path, tool, start=None, end=None):
    key = str(path or "").replace("\\", "/").strip("/")
    if not key:
        return
    seen = state.setdefault("seen_files", {})
    ent = seen.get(key)
    if ent is None:
        ent = {"tools": [], "count": 0, "ranges": []}
        seen[key] = ent
    if tool not in ent["tools"]:
        ent["tools"].append(tool)
    ent["count"] = int(ent.get("count", 0)) + 1
    if tool == "read_slice":
        try:
            lo = int(start or 1)
            hi = int(end or 0) or (lo + MAX_READ_LINES - 1)
        except (TypeError, ValueError):
            lo, hi = 1, MAX_READ_LINES
        rng = f"{lo}-{hi}"
        ranges = ent.setdefault("ranges", [])
        if rng not in ranges:
            ranges.append(rng)
            del ranges[:-4]
    while len(seen) > SEEN_FILES_MAX:
        seen.pop(next(iter(seen)))


def _record_observation(state, name, args, result):
    """Keep a compact rolling ledger that survives raw-window trimming."""
    args = args or {}
    result = str(result or "")
    if name == "search":
        query = _compact(args.get("query", ""), 80)
        arg_label = f"q={query!r} scope={args.get('scope', 'code')}"
        hits = _search_hits(result)
        for rel, _ln, _txt in hits[:6]:
            _note_seen_file(state, rel, "search")
        if hits:
            excerpt = " | ".join(f"{rel}:{ln} {txt[:70]}" for rel, ln, txt in hits[:2])
        else:
            excerpt = _compact(result, OBS_EXCERPT_CHARS)
    elif name == "outline":
        path = str(args.get("path", ""))
        _note_seen_file(state, path, "outline")
        arg_label = f"path={path}"
        excerpt = _compact(result, 180)
    elif name == "read_slice":
        path = str(args.get("path", ""))
        start, end = args.get("start", 1), args.get("end", 0)
        _note_seen_file(state, path, "read_slice", start, end)
        arg_label = f"path={path} start={start} end={end}"
        excerpt = _compact(result, 180)
        if path.replace("\\", "/").lower().startswith("docs/patches/"):
            key = path.replace("\\", "/")
            pr = state.setdefault("patch_reads", {})
            ent = pr.setdefault(key, {"ranges": [], "count": 0, "last_excerpt": ""})
            try:
                lo = int(start or 1)
                hi = int(end or 0) or (lo + MAX_READ_LINES - 1)
            except (TypeError, ValueError):
                lo, hi = 1, MAX_READ_LINES
            rng = f"{lo}-{hi}"
            if rng not in ent["ranges"]:
                ent["ranges"].append(rng)
                del ent["ranges"][:-8]
            ent["count"] = int(ent.get("count", 0)) + 1
            ent["last_excerpt"] = _compact(result, PATCH_READ_EXCERPT_CHARS)
            exact = str(result or "")
            if len(exact) > PATCH_CONTENT_CHARS:
                exact = exact[:PATCH_CONTENT_CHARS] + "\n...[truncated]"
            ent["last_range"] = rng
            ent["last_content"] = exact
            # Keep the most recently read patch at the end for the persisted block.
            pr.pop(key, None)
            pr[key] = ent
            while len(pr) > PATCH_READ_MAX:
                pr.pop(next(iter(pr)))
    elif name == "history":
        query = _compact(args.get("query", ""), 80)
        arg_label = f"q={query!r}"
        excerpt = _compact(result, OBS_EXCERPT_CHARS)
    elif name in ("edit", "apply_edit"):
        path = str(args.get("path", ""))
        arg_label = f"path={path} " + ("apply_edit" if name == "apply_edit" or args.get("old") is not None else "range")
        excerpt = _compact(result, 160)
    else:
        arg_label = ""
        excerpt = _compact(result, 160)
    entry = {
        "tool": name,
        "args": arg_label[:160],
        "excerpt": excerpt[:OBS_EXCERPT_CHARS],
        "ok": not result.startswith(("DENIED", "denied", "edit failed", "edit error",
                                     "TOOL ERROR", "unknown tool", "not a file",
                                     "read error", "binary file", "too large",
                                     "file too large")),
    }
    obs = state.setdefault("observations", [])
    obs.append(entry)
    del obs[:-OBS_LEDGER_MAX]


def _design_brief():
    try:
        return DESIGN_BRIEF_PATH.read_text(encoding="utf-8")
    except Exception:
        return "(A1.4 design brief missing)"


def _new_state():
    return {
        "contract": None, "files_read": [], "edits": [], "counts": {},
        "last_error": "", "calls": 0, "prompt_tokens": 0,
        "observations": [], "seen_files": {}, "patch_reads": {},
        "design_brief": _design_brief(),
    }


def _state_message(state):
    contract = state.get("contract") or {}
    files = state.get("files_read") or []
    edits = state.get("edits") or []
    seen = state.get("seen_files") or {}
    obs = state.get("observations") or []
    patch_reads = state.get("patch_reads") or {}
    seen_parts = []
    for p, e in seen.items():
        tools = "/".join(e.get("tools") or [])
        ranges = e.get("ranges") or []
        desc = f"{p} [{tools}"
        if ranges:
            desc += "; read " + ",".join(ranges[-3:])
        desc += "]"
        seen_parts.append(desc)
    lines = [
        "A1 STATE (persistent working memory; not a new user request).",
        "NEXT ACTION: make a real source edit in this full-copy workspace with edit(), then reply DONE. Text-only suggestions do not count.",
        "SHORTGOAL:" + SHORTGOAL,
        "TASK BRIEF (not a gate):",
        (state.get("design_brief") or "(none)"),
        "",
        "Contract: " + (" | ".join(f"{k}={contract.get(k, '?')}" for k in CHANGE_KEYS) if contract else "(not stated yet)"),
        "Files edited: " + ("; ".join(
            (f"{e.get('path')} (apply_edit exact match)" if e.get("mode") == "apply_edit"
             else f"{e.get('path')}:{e.get('start', '?')}-{e.get('end', '?')}")
            for e in edits[-12:]) if edits else "(none)"),
        "Files inspected (read_slice): " + (", ".join(files[-12:]) if files else "(none)"),
        "Seen files (search/outline/read; persisted): " + (f"{len(seen)}: " + "; ".join(seen_parts) if seen else "(none)"),
    ]
    if patch_reads:
        lines.append("Patch read state (persisted; complete hunk files are under docs/patches/hunks/):")
        for pth, ent in patch_reads.items():
            ranges = ",".join(ent.get("ranges") or [])
            lines.append(
                f"- {pth} count={ent.get('count', 0)} ranges={ranges or '(none)'} "
                f"last_range={ent.get('last_range') or '(none)'}"
            )
        lines.append("Patch content (exact full text of the most recent read range; use this text directly for the edit; do not re-read it):")
        for pth, ent in list(patch_reads.items())[-PATCH_FULL_RENDER_MAX:]:
            lines.append(f"### {pth} range={ent.get('last_range')} count={ent.get('count', 0)}")
            content = ent.get("last_content") or ent.get("last_excerpt") or ""
            lines.append(content)
    lines.append(f"Observations ledger (persisted beyond recent-5; {len(obs)} total; newest last):")
    if obs:
        lines.extend(f"- {o.get('tool')} {o.get('args')}: {o.get('excerpt')}" for o in obs[-OBS_LEDGER_MAX:])
    else:
        lines.append("- (none)")
    lines += [
        "Action counts: " + json.dumps(state.get("counts", {}), sort_keys=True),
        f"Budget: none (no A call/token cap; calls so far: {state.get('calls', 0)}, prompt tokens so far: {state.get('prompt_tokens', 0)}).",
        "Last failed tool result: " + (state.get("last_error") or "(none)"),
    ]
    if state.get("followup"):
        lines.append("Coordinator note: " + state["followup"])
    return "\n".join(lines)[:20000]


def _initial_user_message():
    lines = [
        "SHORTGOAL TASK (from the supervisor's SELF-MOD shortGoal list):",
        SHORTGOAL,
        "",
        "WORKSPACE: " + str(TREE),
        "This is a real, full physical copy of Phoenix. It is NOT production and NOT the",
        "mission_workspace text directory. You have these five real tools: search, outline,",
        "read_slice, edit, history. edit() writes the file in this copy immediately.",
        "",
        "Make a real code edit that implements the goal. A FILE/OLD/NEW or <bash> suggestion",
        "written only as prose is not an edit and will not be counted. Search/read enough to",
        "locate the real implementation, apply the change with edit(), then reply DONE.",
        "There are no A-side gates, forced-edit gates, checkpoints, or budgets.",
        "Do not claim a B/benchmark result; the supervisor runs build and adoption separately.",
        "",
        "Optional change contract (never gates tools): MECHANISM/TARGET/FILES/EXPECTED/STOP.",
    ]
    return "\n".join(lines)


def _fit_messages(system, user, state, recent_steps):
    msgs = [{"role": "system", "content": system},
            {"role": "user", "content": user},
            {"role": "user", "content": _state_message(state)}]
    for step in recent_steps:
        msgs.append(step["assistant"])
        msgs.extend(step["tools"])
    # Drop oldest complete exchanges until under the target. Keep at least one.
    while len(recent_steps) > 1 and _estimate_tokens(msgs) > TARGET_PROMPT_TOKENS:
        recent_steps.pop(0)
        msgs = [{"role": "system", "content": system},
                {"role": "user", "content": user},
                {"role": "user", "content": _state_message(state)}]
        for step in recent_steps:
            msgs.append(step["assistant"])
            msgs.extend(step["tools"])
    return msgs


def run():
    global PROVIDER_ATTEMPTS
    PROVIDER_ATTEMPTS = 0
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    (RUN_DIR / "a1_usage.jsonl").write_text("", encoding="utf-8")
    (RUN_DIR / "a1_steps.jsonl").write_text("", encoding="utf-8")
    run_id = "shortgoal_" + time.strftime("%Y%m%d_%H%M%S")
    start = time.time()
    state = _new_state()
    user = _initial_user_message()
    recent = []
    contract_text = ""
    stop_reason = "unknown"
    provider_attempts = 0
    try:
        step = -1
        while True:
            step += 1
            messages = _fit_messages(SYSTEM, user, state, recent)
            est = _estimate_tokens(messages)
            try:
                resp, attempt = _request_chat(messages, state["calls"])
                provider_attempts += 1 + attempt
            except RuntimeError as exc:
                stop_reason = "provider_error"
                state["last_error"] = str(exc)[:500]
                with (RUN_DIR / "a1_http_errors.log").open("a", encoding="utf-8") as fh:
                    fh.write(f"{time.time()} {state['last_error']}\n")
                break
            u = _usage_tokens(resp.get("usage") or {})
            state["calls"] += 1
            state["prompt_tokens"] += u["prompt_tokens"]
            ch = (resp.get("choices") or [{}])[0]
            msg = ch.get("message") or {}
            content = msg.get("content") or ""
            rc = msg.get("reasoning_content") or msg.get("reasoning") or ""
            if content:
                state["counts"]["assistant_text"] = state["counts"].get("assistant_text", 0) + 1
            if not state.get("contract"):
                contract_text = (contract_text + "\n" + content).strip()
                state["contract"] = parse_contract(contract_text)
                if state["contract"]:
                    state["counts"]["contract"] = 1
            tool_calls = msg.get("tool_calls") or []
            step_rec = {
                "ts": time.time(), "run_id": run_id, "step": step, "usage": u,
                "estimated_prompt_tokens": est, "content": content[:2000],
                "reasoning": str(rc)[:4000],
                "tool_calls": [tc.get("function", {}).get("name") for tc in tool_calls],
                "tool_args": [{"name": tc.get("function", {}).get("name"),
                               "args": (tc.get("function", {}).get("arguments") or "")[:600]}
                              for tc in tool_calls],
            }
            with (RUN_DIR / "a1_steps.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(step_rec, ensure_ascii=False) + "\n")
            with (RUN_DIR / "a1_usage.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"ts": time.time(), "usage": u, "usage_raw": resp.get("usage") or {}}, ensure_ascii=False) + "\n")
            print(f"[A1 step {step}] calls={state['calls']} prompt={u['prompt_tokens']} cache={u['cached_tokens']} tools={[t.get('function',{}).get('name') for t in tool_calls]}", flush=True)
            if not tool_calls:
                if ("DONE" in content.upper() or state.get("edits") or
                        state.get("no_tool_retries", 0) >= 2):
                    stop_reason = "done" if "DONE" in content.upper() else (
                        "edits_without_done" if state.get("edits") else "no_tool_call")
                    break
                # A contract-only or plan-only message is not a terminal response; ask
                # once for the first tool call while keeping the contracted state.
                state["no_tool_retries"] = state.get("no_tool_retries", 0) + 1
                state["followup"] = ("Your last message had no tool call. Now execute the "
                                     "contract using search/read_slice/edit; do not restate the task.")
                continue
            # Execute all requested tools; record a complete recent exchange.
            assistant = {"role": "assistant", "content": content or "", "tool_calls": tool_calls}
            tool_msgs = []
            for tc in tool_calls:
                fn = tc.get("function", {})
                name = fn.get("name", "")
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except Exception:
                    args = {}
                result = dispatch(name, args, state)
                if name in ("edit", "apply_edit") and str(result).startswith("edited"):
                    if name == "apply_edit" or args.get("old") is not None:
                        state["edits"].append({"path": args.get("path"), "mode": "apply_edit"})
                    else:
                        state["edits"].append({"path": args.get("path"), "start": args.get("start"),
                                               "end": args.get("end"), "mode": "range"})
                elif name == "read_slice":
                    if args.get("path"):
                        state["files_read"].append(str(args["path"]))
                elif name in ("search", "outline", "history"):
                    state["counts"][name] = state["counts"].get(name, 0) + 1
                _record_observation(state, name, args, result)
                if str(result).startswith(("DENIED", "denied", "edit failed", "edit error",
                                           "TOOL ERROR", "unknown tool", "not a file",
                                           "read error", "binary file", "too large",
                                           "file too large")):
                    state["last_error"] = str(result)[:300]
                else:
                    state["last_error"] = ""
                print(f"[A1 step {step}] {name} -> {str(result)[:160]}", flush=True)
                tool_msgs.append({"role": "tool", "tool_call_id": tc.get("id", ""),
                                  "name": name, "content": str(result)[:12000]})
            recent.append({"assistant": assistant, "tools": tool_msgs})
            state["followup"] = ""
            # Keep last five tool observations; if one exchange contains more than five,
            # keep that complete exchange because the tool-call protocol requires it.
            while sum(len(s["tools"]) for s in recent) > 5 and len(recent) > 1:
                recent.pop(0)
            # Keep the state bounded too.
            state["files_read"] = state["files_read"][-40:]
            state["edits"] = state["edits"][-80:]
            state["counts"] = {k: v for k, v in state["counts"].items()}
    except Exception as exc:  # noqa: BLE001
        stop_reason = "exception"
        state["last_error"] = f"{type(exc).__name__}: {exc}"[:500]
        print("A1 exception: " + state["last_error"], flush=True)

    wall = time.time() - start
    final = {
        "run_id": run_id, "start_ts": start, "end_ts": time.time(), "wall_s": round(wall, 2),
        "stop_reason": stop_reason, "calls": state["calls"], "provider_attempts": provider_attempts,
        "provider_request_attempts": PROVIDER_ATTEMPTS,
        "prompt_tokens": state["prompt_tokens"],
        "usage": _sum_usage(RUN_DIR / "a1_usage.jsonl"),
        "contract": state.get("contract"), "edits": state.get("edits"),
        "files_read": state.get("files_read"), "counts": state.get("counts"),
        "observations": state.get("observations"), "seen_files": state.get("seen_files"),
        "patch_reads": state.get("patch_reads"),
        "last_error": state.get("last_error"), "model": MODEL, "reasoning_effort": "medium",
        "max_calls": MAX_CALLS, "max_prompt_tokens": MAX_PROMPT_TOKENS,
        "target_prompt_tokens": TARGET_PROMPT_TOKENS,
    }
    (RUN_DIR / "a1_final.json").write_text(json.dumps(final, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("A1_FINAL " + json.dumps(final, ensure_ascii=False), flush=True)
    return final


def _sum_usage(path: Path):
    agg = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
           "cached_tokens": 0, "reasoning_tokens": 0, "calls": 0}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        u = json.loads(line).get("usage") or {}
        agg["calls"] += 1
        for k in ("prompt_tokens", "completion_tokens", "total_tokens", "cached_tokens", "reasoning_tokens"):
            agg[k] += int(u.get(k) or 0)
    agg["cache_ratio"] = round(agg["cached_tokens"] / agg["prompt_tokens"], 4) if agg["prompt_tokens"] else None
    return agg


if __name__ == "__main__":
    final = run()
    print(json.dumps({"run_id": final["run_id"], "calls": final["calls"],
                      "prompt_tokens": final["prompt_tokens"],
                      "cache": final["usage"].get("cache_ratio"),
                      "stop_reason": final["stop_reason"]}, indent=2))
