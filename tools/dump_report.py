"""dump_report.py - turn a WER minidump into a human-readable markdown report.

Wraps tools/dump_stack_resolve.py (re-uses its .map parser/resolver) and fixes
the three things that made the first-generation tool hard to use:

  1. Reads the FAULTING THREAD from the MINIDUMP_EXCEPTION_STREAM, prints its
     register context (RIP/RSP/RBP) and the module+offset of the exception
     address (e.g. "ntdll.dll+0xff489") instead of "exception code=?".
  2. Resolves frames against the executable's OWN COFF symbol table
     (`nm -C -n`, cached under build/tmp/dumps/).  `phoenix_main.map` is NOT a
     stable artifact: it was a std::__debug-ABI map after the failed
     _GLIBCXX_DEBUG link, and it is rewritten by every sidecar build that passes
     `-Wl,-Map=phoenix_main.map`.  So by default the map is not trusted; it is
     only used with --symbols map, where a mainCRTStartup/main probe and a
     std::__debug-ABI count are reported.
  3. Validates every stack return-address candidate against the PE64 unwind
     table (.pdata / RUNTIME_FUNCTION).  A real return address lies inside a
     function range, so this removes pointer-shaped garbage that "nearest
     symbol below" would otherwise mis-label.  For every validated frame the
     report also prints the nearest N code symbols below it (default 3).

Usage (normally driven by tools/dump_report.ps1):

  python tools/dump_report.py build/tmp/dumps/phoenix_main.exe.30368.dmp \
      --exe phoenix_main.exe --below 3 --max-frames 40
"""
from __future__ import annotations

import argparse
import bisect
import datetime
import os
import struct
import subprocess
import sys

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

try:
    from minidump.minidumpfile import MinidumpFile
except Exception as exc:  # pragma: no cover - dependency error path
    sys.exit("minidump python package missing (pip install minidump): %s" % exc)

try:  # re-use the first-generation map parser/resolver
    from dump_stack_resolve import load_map, resolve  # type: ignore
except Exception:  # pragma: no cover
    load_map = None
    resolve = None

PREFERRED_BASE = 0x140000000  # MinGW x64 default image base
CODE_TYPES = set("TtWwVv")
STATUS_NAMES = {
    0xC0000374: "STATUS_HEAP_CORRUPTION",
    0xC0000005: "STATUS_ACCESS_VIOLATION",
    0xC00000FD: "STATUS_STACK_OVERFLOW",
    0xC0000409: "STATUS_STACK_BUFFER_OVERRUN",
    0xC000001D: "STATUS_ILLEGAL_INSTRUCTION",
    0xC0000094: "STATUS_INT_DIVIDE_BY_ZERO",
    0xC0000096: "STATUS_PRIVILEGED_INSTRUCTION",
    0xC0000025: "STATUS_NONCONTINUABLE_EXCEPTION",
    0xC0000135: "STATUS_DLL_NOT_FOUND",
    0xC0000139: "STATUS_ENTRYPOINT_NOT_FOUND",
    0xC0000142: "STATUS_DLL_INIT_FAILED",
    0x80000003: "STATUS_BREAKPOINT",
    0x80000004: "STATUS_SINGLE_STEP",
}
ACCESS_KINDS = {0: "read", 1: "write", 8: "execute"}


def human_size(n: float) -> str:
    for unit in ("B", "KiB", "MiB", "GiB"):
        if n < 1024 or unit == "GiB":
            return ("%d B" % n) if unit == "B" else ("%.1f %s" % (n, unit))
        n /= 1024.0
    return "%.1f GiB" % n


def code_name(code: int) -> str:
    return STATUS_NAMES.get(code, "unknown exception")


def short(name: str, limit: int = 160) -> str:
    """Clamp monster template names so the markdown stays readable."""
    if len(name) <= limit:
        return name
    return name[: limit - 3] + "..."


def which(name: str):
    for p in os.environ.get("PATH", "").split(os.pathsep):
        for cand in (os.path.join(p, name), os.path.join(p, name + ".exe")):
            if os.path.isfile(cand):
                return cand
    return None


def find_nm(explicit):
    if explicit:
        return explicit
    for cand in (which("nm"), r"C:\msys64\mingw64\bin\nm.exe", r"C:\msys64\usr\bin\nm.exe"):
        if cand and os.path.isfile(cand):
            return cand
    return None


# ---------------------------------------------------------------- PE helpers

def load_pe(exe: str):
    """Read PE headers and section table.  Returns dict or None."""
    try:
        with open(exe, "rb") as fh:
            dos = fh.read(0x40)
            if dos[:2] != b"MZ":
                return None
            e_lfanew = struct.unpack_from("<I", dos, 0x3C)[0]
            fh.seek(e_lfanew)
            pe = fh.read(0x60)
            if pe[:4] != b"PE\0\0":
                return None
            coff = pe[4:]
            nsec = struct.unpack_from("<H", coff, 2)[0]
            opt_size = struct.unpack_from("<H", coff, 16)[0]
            ts = struct.unpack_from("<I", coff, 4)[0]
            opt = coff[20:20 + opt_size]
            size_of_image = struct.unpack_from("<I", opt, 56)[0]
            sec_base = e_lfanew + 24 + opt_size
            fh.seek(sec_base)
            raw = fh.read(40 * nsec)
            sections = []
            for i in range(nsec):
                ent = raw[i * 40:(i + 1) * 40]
                if len(ent) < 40:
                    break
                name = ent[:8].rstrip(b"\0").decode("ascii", "replace")
                vsize, va, rawsize, rawptr = struct.unpack_from("<IIII", ent, 8)
                sections.append({"name": name, "vsize": vsize, "va": va,
                                 "rawsize": rawsize, "rawptr": rawptr})
            return {"timestamp": ts, "size_of_image": size_of_image,
                    "sections": sections, "path": exe}
    except Exception:
        return None


def load_pdata(exe: str):
    """Parse the PE64 .pdata unwind table into sorted (begin_rva, end_rva) pairs."""
    pe = load_pe(exe)
    if not pe:
        return []
    sec = next((s for s in pe["sections"] if s["name"] == ".pdata"), None)
    if not sec:
        return []
    entries = []
    try:
        with open(exe, "rb") as fh:
            fh.seek(sec["rawptr"])
            raw = fh.read(min(sec["rawsize"], sec["vsize"]))
        for off in range(0, len(raw) - 12 + 1, 12):
            begin, end, _unwind = struct.unpack_from("<III", raw, off)
            if begin == 0 and end == 0:
                continue
            entries.append((begin, end))
    except Exception:
        return []
    entries.sort()
    return entries


def pdata_lookup(pdata, rva: int):
    """Return (begin_rva, end_rva) of the function containing rva, else None."""
    if not pdata:
        return None
    i = bisect.bisect_right(pdata, (rva, 0xFFFFFFFF)) - 1
    while i >= 0:
        begin, end = pdata[i]
        if begin <= rva < end:
            return begin, end
        if begin <= rva and end <= rva:
            return None
        i -= 1
    return None


# ---------------------------------------------------------------- symbols

def generate_symbol_file(exe: str, nm_exe: str, cache_path: str) -> None:
    cmd = [nm_exe, "-C", "-n", "--defined-only", exe]
    tmp = cache_path + ".tmp"
    with open(tmp, "w", encoding="utf-8", errors="replace") as fh:
        proc = subprocess.run(cmd, stdout=fh, stderr=subprocess.PIPE, text=True)
    if proc.returncode != 0:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise RuntimeError("nm failed (%d): %s" % (proc.returncode, proc.stderr.strip()[:300]))
    os.replace(tmp, cache_path)


def load_code_symbols(path: str):
    """Parse `nm -C -n` output -> (sorted addrs, names, code line count)."""
    addrs, names, seen, lines = [], [], set(), 0
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.rstrip("\r\n")
            if not line or line[0] not in "0123456789abcdefABCDEF":
                continue
            parts = line.split(None, 2)
            if len(parts) < 3:
                continue
            try:
                addr = int(parts[0], 16)
            except ValueError:
                continue
            typ, name = parts[1], parts[2].strip()
            if typ not in CODE_TYPES or not name:
                continue
            if name.startswith(".") or ".pdata$" in name or ".xdata$" in name:
                continue
            lines += 1
            if addr in seen:
                continue
            seen.add(addr)
            addrs.append(addr)
            names.append(name)
    order = sorted(range(len(addrs)), key=lambda i: addrs[i])
    return [addrs[i] for i in order], [names[i] for i in order], lines


def nearest_below(addrs, names, addr: int, n: int):
    if not addrs:
        return []
    i = bisect.bisect_right(addrs, addr) - 1
    out = []
    while i >= 0 and len(out) < n:
        out.append((names[i], addrs[i], addr - addrs[i]))
        i -= 1
    return out


def next_above(addrs, names, addr: int):
    i = bisect.bisect_right(addrs, addr)
    if i < len(addrs):
        return names[i], addrs[i], addrs[i] - addr
    return None


# ---------------------------------------------------------------- dump helpers

def find_module(dump, want_name: str):
    want = os.path.basename(want_name).lower()
    for mod in dump.modules.modules:
        if os.path.basename((mod.name or "")).lower() == want:
            return mod
    for mod in dump.modules.modules:
        if want in (mod.name or "").lower():
            return mod
    return None


def module_of_addr(dump, addr: int):
    for mod in dump.modules.modules:
        if mod.baseaddress <= addr < mod.baseaddress + mod.size:
            return mod
    return None


def read_stack(dump, start_va: int, max_bytes: int) -> bytes:
    segs = []
    if getattr(dump, "memory_segments_64", None) is not None:
        segs = dump.memory_segments_64.memory_segments
    elif getattr(dump, "memory_segments", None) is not None:
        segs = dump.memory_segments.memory_segments
    filename = getattr(dump, "filename", None)
    for s in segs:
        a, n = int(s.start_virtual_address), int(s.size)
        if a <= start_va < a + n:
            off = start_va - a
            with open(filename, "rb") as fh:
                fh.seek(int(s.start_file_address) + off)
                return fh.read(min(n - off, max_bytes))
    return b""


def faulting_thread(dump):
    exc = dump.exception
    rec = exc.exception_records[0] if exc is not None and getattr(exc, "exception_records", None) else None
    tid = rec.ThreadId if rec is not None else None
    threads = dump.threads.threads if dump.threads else []
    chosen = next((t for t in threads if tid is not None and t.ThreadId == tid), None)
    if chosen is None and threads:
        chosen = threads[0]
    return rec, tid, chosen, len(threads)


def stack_candidates(data: bytes, start_va: int, base: int, end: int,
                     pdata, addrs, names):
    """Return (validated, unvalidated) lists of stack words pointing into the module.

    validated   : word lies inside a .pdata function range (real return address shape)
    unvalidated : word points into the image but not any unwind range (pointer/garbage)
    """
    validated, unvalidated = [], []
    seen_vals = set()
    for off in range(0, max(0, len(data) - 7), 8):
        (val,) = struct.unpack_from("<Q", data, off)
        if not (base <= val < end) or val in seen_vals:
            continue
        seen_vals.add(val)
        rva = val - base
        pref = PREFERRED_BASE + rva
        hit = pdata_lookup(pdata, rva)
        if hit is None:
            unvalidated.append({"stack_off": off, "va": val, "rva": rva})
            continue
        begin, _fn_end = hit
        syms = nearest_below(addrs, names, PREFERRED_BASE + begin, 1)
        sym = syms[0][0] if syms else "<no symbol>"
        validated.append({"stack_off": off, "va": val, "rva": rva,
                          "fn_begin": begin, "fn_end": _fn_end,
                          "sym": sym, "delta": rva - begin,
                          "pref": pref})
    return validated, unvalidated


def parse_args(argv):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dump", help="path to a .dmp minidump")
    ap.add_argument("--exe", default=None, help="module executable (default: <project>/phoenix_main.exe)")
    ap.add_argument("--symbols", choices=("auto", "exe", "map"), default="auto",
                    help="symbol source: exe COFF via nm (default), linker .map, or auto")
    ap.add_argument("--map", default=None, help="linker .map for --symbols map/auto")
    ap.add_argument("--nm", default=None, help="path to nm.exe")
    ap.add_argument("--syms-cache", default=None, help="cached nm output path")
    ap.add_argument("--max-frames", type=int, default=40, help="max validated frames (default 40)")
    ap.add_argument("--below", type=int, default=3, help="nearest N symbols below each frame (default 3)")
    ap.add_argument("--max-stack-bytes", type=int, default=262144, help="stack scan cap (default 256 KiB)")
    ap.add_argument("--out", default=None, help="write markdown here instead of stdout")
    ap.add_argument("--quiet", action="store_true", help="print one summary line, no markdown")
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv if argv is not None else sys.argv[1:])
    dump_path = os.path.abspath(args.dump)
    if not os.path.isfile(dump_path):
        sys.exit("dump not found: %s" % dump_path)

    project_root = os.path.dirname(_THIS_DIR)
    exe_path = os.path.abspath(args.exe or os.path.join(project_root, "phoenix_main.exe"))
    exe_name = os.path.basename(exe_path)
    if not os.path.isfile(exe_path):
        sys.exit("exe not found: %s (pass --exe)" % exe_path)

    cache_dir = os.path.join(project_root, "build", "tmp", "dumps")
    os.makedirs(cache_dir, exist_ok=True)
    dump_stem = os.path.basename(dump_path)

    dump = MinidumpFile.parse(dump_path)
    module = find_module(dump, exe_name)
    if module is None:
        sys.exit("module %s not present in dump" % exe_name)
    base, end = module.baseaddress, module.baseaddress + module.size
    pdata = load_pdata(exe_path)
    pe = load_pe(exe_path)

    # ---- symbol source ----------------------------------------------------
    sym_meta = {"source": "none", "path": None, "count": 0, "note": ""}
    map_note = ""
    addrs, names = [], []
    cache = os.path.abspath(args.syms_cache or os.path.join(cache_dir, exe_name + ".nm.txt"))
    if args.symbols in ("auto", "exe"):
        nm_exe = find_nm(args.nm)
        try:
            if not os.path.isfile(cache) or os.path.getmtime(cache) < os.path.getmtime(exe_path):
                if not nm_exe:
                    raise RuntimeError("nm.exe not found (pass --nm)")
                generate_symbol_file(exe_path, nm_exe, cache)
            addrs, names, code_lines = load_code_symbols(cache)
            sym_meta = {"source": "exe COFF (nm -C -n)", "path": cache,
                        "count": len(addrs), "note": "%d code lines" % code_lines}
        except Exception as exc:
            if args.symbols == "exe":
                raise
            map_note += "exe symbols unavailable (%s); " % exc

    if args.symbols == "map" or (args.symbols == "auto" and not addrs):
        map_path = os.path.abspath(args.map or os.path.join(project_root, "phoenix_main.map"))
        if load_map is None:
            sys.exit("dump_stack_resolve.py not importable; cannot parse .map")
        try:
            addrs, names = load_map(map_path)
        except FileNotFoundError:
            sys.exit("map file not found: %s" % map_path)
        sym_meta = {"source": "linker .map (may be stale!)", "path": map_path,
                    "count": len(addrs), "note": ""}
        # staleness probe 1: a debug-ABI map carries std::__debug symbols that
        # the shipped normal-ABI binary cannot contain.
        ndebug = sum(1 for nmv in names if "std::__debug" in nmv)
        probes = {nmv: addrs[i] for i, nmv in enumerate(names) if nmv in ("mainCRTStartup", "main")}
        if probes:
            map_note += "map probe " + ", ".join("%s=0x%x" % (k, v) for k, v in probes.items())
        if ndebug:
            map_note += (" ; STALE MAP: %d symbols use the std::__debug ABI (failed "
                         "_GLIBCXX_DEBUG link) - resolutions below are NOT valid for the "
                         "shipped binary; use --symbols exe" % ndebug)
        # staleness probe 2: compare the map's `main` with the exe's own `main`
        if os.path.isfile(cache):
            try:
                e_addrs, e_names, _ = load_code_symbols(cache)
                exe_main = next((a for n, a in zip(e_names, e_addrs) if n == "main"), None)
                if exe_main is not None and "main" in probes:
                    same = exe_main == probes["main"]
                    map_note += " ; map main=0x%x vs exe main=0x%x -> %s" % (
                        probes["main"], exe_main, "MATCH" if same else "MISMATCH")
            except Exception:
                pass


    # ---- faulting thread --------------------------------------------------
    rec, tid, thread, nthreads = faulting_thread(dump)
    exc = rec.ExceptionRecord if rec is not None else None
    ctx = getattr(thread, "ContextObject", None) if thread is not None else None
    stack_start = int(thread.Stack.StartOfMemoryRange) if thread is not None else 0
    stack_size = int(getattr(thread.Stack, "DataSize", 0)) if thread is not None else 0
    scan_start = int(getattr(ctx, "Rsp", 0)) if ctx is not None else 0
    if not scan_start:
        scan_start = stack_start
    data = read_stack(dump, scan_start, args.max_stack_bytes)

    validated, unvalidated = stack_candidates(data, scan_start, base, end, pdata, addrs, names)

    dump_ts = getattr(module, "timestamp", None)
    ident_ok = None
    if dump_ts is not None and pe is not None:
        ident_ok = int(dump_ts) == int(pe["timestamp"])

    exc_loc = "n/a"
    exc_rva = None
    if exc is not None:
        m = module_of_addr(dump, exc.ExceptionAddress)
        if m is not None:
            exc_loc = "%s+0x%x" % (os.path.basename(m.name or "?"), exc.ExceptionAddress - m.baseaddress)
            if m is module or os.path.basename(m.name or "").lower() == exe_name.lower():
                exc_rva = exc.ExceptionAddress - base
        else:
            exc_loc = "0x%x" % exc.ExceptionAddress

    lines = []
    def w(s=""):
        lines.append(s)

    w("# Minidump report - %s" % dump_stem)
    w()
    w("- Generated: %s" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    w("- Dump: `%s` (%s, mtime %s)"
      % (dump_path, human_size(os.path.getsize(dump_path)),
         datetime.datetime.fromtimestamp(os.path.getmtime(dump_path)).strftime("%Y-%m-%d %H:%M:%S")))
    w("- Module: `%s` base=0x%x size=0x%x (preferred rva base 0x%x)"
      % (exe_name, base, module.size, PREFERRED_BASE))
    if dump_ts is not None:
        w("- Module timestamp in dump: 0x%08x" % int(dump_ts))
    if pe is not None:
        w("- On-disk exe timestamp: 0x%08x, SizeOfImage=0x%x -> binary identity %s"
          % (pe["timestamp"], pe["size_of_image"],
             "MATCH" if ident_ok else ("MISMATCH - frame symbols may be wrong!" if ident_ok is not None else "unchecked")))
    w("- Threads in dump: %d" % nthreads)
    w()
    w("## Exception")
    w()
    if exc is not None:
        w("- Code: **0x%08X %s** (flags=0x%x)" % (exc.ExceptionCode_raw,
                                                  code_name(exc.ExceptionCode_raw), exc.ExceptionFlags))
        w("- Address: 0x%x (%s)" % (exc.ExceptionAddress, exc_loc))
        if exc.NumberParameters:
            info = [int(x) for x in exc.ExceptionInformation]
            w("- Parameters: %s" % ", ".join("0x%x" % x for x in info))
            if exc.ExceptionCode_raw == 0xC0000005 and len(info) >= 2:
                w("  - access violation: %s at 0x%x" % (ACCESS_KINDS.get(info[0], str(info[0])), info[1]))
            elif exc.ExceptionCode_raw == 0xC0000374 and info:
                w("  - ntdll heap checker tripped; 0x%x is the heap handle" % info[0])
    else:
        w("- No exception stream in this dump.")
    w()
    w("## Faulting thread")
    w()
    if thread is not None:
        w("- TID: %s" % thread.ThreadId)
        w("- Stack: 0x%x .. 0x%x (captured %s)"
          % (stack_start, stack_start + stack_size, human_size(stack_size)))
        if ctx is not None:
            for reg in ("Rip", "Rsp", "Rbp"):
                if hasattr(ctx, reg):
                    w("- %s = 0x%x" % (reg.lower(), getattr(ctx, reg)))
            if getattr(ctx, "Rip", 0):
                m = module_of_addr(dump, ctx.Rip)
                if m is not None:
                    w("- RIP location: %s+0x%x"
                      % (os.path.basename(m.name or "?"), ctx.Rip - m.baseaddress))
    w()
    w("## Symbols")
    w()
    w("- Source: **%s**" % sym_meta["source"])
    if sym_meta["path"]:
        w("- File/cache: `%s`" % sym_meta["path"])
    w("- Symbols loaded: %d%s" % (sym_meta["count"],
                                  (" (%s)" % sym_meta["note"]) if sym_meta["note"] else ""))
    if pdata:
        w("- PE64 unwind table: %d RUNTIME_FUNCTION ranges loaded (exact frame containment test)"
          % len(pdata))
    else:
        w("- PE64 unwind table: NOT FOUND - frames fall back to nearest-symbol-only resolution")
    if map_note:
        w("- Note: %s" % map_note)
    w()
    w("## Frames (validated against .pdata, top of stack first)")
    w()
    w("Scanned %s starting at RSP=0x%x.  %d stack words point into the module; "
      "%d lie inside a real function range (validated), %d are image pointers outside any "
      "unwind range (rejected as frames)."
      % (human_size(len(data)), scan_start, len(validated) + len(unvalidated),
         len(validated), len(unvalidated)))
    w()
    if not validated:
        w("_No validated frames.  Either the stack was not captured, the dump belongs to a "
          "different build than --exe, or the faulting thread is not the crashing one._")
    else:
        w("| # | stack+ | address | rva | function (.pdata range) | +delta |")
        w("|---|--------|---------|-----|-------------------------|--------|")
        for i, c in enumerate(validated[: args.max_frames]):
            w("| %d | 0x%04x | 0x%x | 0x%x | `%s` | +0x%x |"
              % (i, c["stack_off"], c["va"], c["rva"], short(c["sym"]), c["delta"]))
        w()
        w("### Nearest %d symbols below each frame" % args.below)
        w()
        for i, c in enumerate(validated[: args.max_frames]):
            # symbol tables use the PE preferred base, frames are ASLR-relocated
            near = nearest_below(addrs, names, PREFERRED_BASE + c["rva"], args.below)
            nxt = next_above(addrs, names, PREFERRED_BASE + c["rva"])
            w("**Frame %d** - stack+0x%04x, 0x%x (rva 0x%x, function start rva 0x%x)"
              % (i, c["stack_off"], c["va"], c["rva"], c["fn_begin"]))
            for j, (nmv, sym_va, delta) in enumerate(near):
                w("  %d. `%s` +0x%x (sym 0x%x)" % (j, short(nmv), delta, sym_va))
            if nxt:
                w("  next above: `%s` at 0x%x (+0x%x)" % (short(nxt[0]), nxt[1], nxt[2]))
            w()
    if unvalidated:
        w("### Rejected candidates (image pointer, not inside any .pdata range)")
        w()
        for c in unvalidated[: min(10, len(unvalidated))]:
            near = nearest_below(addrs, names, PREFERRED_BASE + c["rva"], 1)
            label = ("nearest code below: `%s` +0x%x" % (short(near[0][0]), near[0][2])) if near else "no symbol"
            w("- stack+0x%04x 0x%x (rva 0x%x) - %s" % (c["stack_off"], c["va"], c["rva"], label))
        if len(unvalidated) > 10:
            w("- ... %d more" % (len(unvalidated) - 10))
        w()

    text = "\n".join(lines) + "\n"
    if args.out:
        with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        print("wrote %s (%d bytes)" % (args.out, len(text.encode("utf-8"))))
    elif args.quiet:
        exc_txt = ("0x%08X %s" % (exc.ExceptionCode_raw, code_name(exc.ExceptionCode_raw))) if exc else "none"
        print("dump=%s threads=%d exc=%s tid=%s frames=%d(sym=%d) symbols=%s"
              % (dump_stem, nthreads, exc_txt, tid, len(validated), sym_meta["count"],
                 sym_meta["source"]))
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
