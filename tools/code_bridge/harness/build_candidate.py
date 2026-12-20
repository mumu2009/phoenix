#!/usr/bin/env python3
"""Build a candidate phoenix tree (parallel object compile + link).

Usage: python build_candidate.py --tree E:\\phx_cand\\base [--jobs 8]
Requires the tree to have build/compile_sources.txt, build/conan_cflags_59186096.txt,
build/conan_libs_258679682.txt (conan paths rewritten to this machine) and
junctions for outsides/, GGUF_models/, poppler-25.12.0/, Python314/.
"""
import argparse
import concurrent.futures
import os
import re
import subprocess
import sys
import time
from pathlib import Path

GPP = r"C:\msys64\mingw64\bin\g++.exe"
# Process isolation: candidate builds ALWAYS run below normal priority so an
# isolated A5/A1.4 benchmark's normal-priority processes win CPU contention.
# Set BRIDGE_BUILD_NORMAL_PRIORITY=1 only for an explicit benchmark rebuild.
BELOW_NORMAL = 0 if os.environ.get("BRIDGE_BUILD_NORMAL_PRIORITY") == "1" else 0x4000
BASE_FLAGS = [
    "-std=c++20", "-Wa,-mbig-obj", "-DAI_EXTERNAL_BACKEND_COMPAT=1",
    "-DAI_EXTERNAL_LEARNER_BRIDGE=1", "-DHAVE_SQLITE", "-DPHOENIX_EDGE_IMAGE_ENABLED=1",
    "-DPHOENIX_EDGE_SPEECH_ENABLED=1", '-DAI_OUTSIDES_LINK_MODE="headers-only"',
    '-Ipoppler-25.12.0\\Library\\include', '-IPython314\\include',
    '-Ioutsides\\llamacpp\\include', '-Ioutsides\\llamacpp\\ggml\\include',
    '-Ioutsides\\llamacpp\\ggml\\src', '-Ioutsides\\BitNet\\include',
    '-Ioutsides\\BitNet\\src', '-Ioutsides\\bullet3\\src',
    "-DAI_HAVE_BULLET3_NATIVE=1", "-I.",
]


def split_flags(text: str):
    return [f.strip('"') for f in re.findall(r'"[^"]*"|\S+', text)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tree", default=r"E:\phx_a1_bretest_20261219\candidate")
    # Process isolation: default to 4 compile jobs (below-normal priority) so
    # isolated A5/A1.4 perf lines are not starved by a bridge build.
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--opt", default="-O3")
    ap.add_argument("--skip-compile", action="store_true")
    ap.add_argument("--full", action="store_true", help="recompile every TU")
    a = ap.parse_args()
    # Cooperative B perf window: defer before touching the compiler.  Never
    # stop/suspend the other line.
    if os.environ.get("BRIDGE_IGNORE_PERF_WINDOW") != "1":
        try:
            from perf_window_lock import status as perf_status, defer_message
            if perf_status().get("active"):
                print(defer_message(), flush=True)
                return 75
        except Exception as exc:  # lock helper missing: stay fail-safe on A5 side
            print(f"perf-window check unavailable: {exc}", flush=True)
    tree = Path(a.tree)
    build = tree / "build"
    cflags = (build / "conan_cflags_59186096.txt").read_text(encoding="utf-8", errors="replace")
    libs = (build / "conan_libs_258679682.txt").read_text(encoding="utf-8", errors="replace")
    sources = [ln.strip() for ln in (build / "compile_sources.txt").read_text(
        encoding="utf-8", errors="replace").splitlines() if ln.strip()]
    flags = BASE_FLAGS + split_flags(cflags)
    objdir = build / "obj_cand"
    objdir.mkdir(parents=True, exist_ok=True)
    jobs = [("main.cpp", main_obj := objdir / "main.o")] + [
        (s, objdir / (s.replace("/", "_").replace("\\", "_") + ".o")) for s in sources]
    all_jobs = list(jobs)

    def compile_one(item):
        src, obj = item
        cmd = [GPP, "-c", *flags, a.opt, src, "-o", str(obj)]
        t0 = time.time()
        p = subprocess.run(cmd, cwd=str(tree), capture_output=True, text=True,
                           encoding="utf-8", errors="replace",
                           creationflags=BELOW_NORMAL)
        return src, p.returncode, time.time() - t0, (p.stderr or p.stdout)[-2000:]

    t_all = time.time()
    fails = []
    if a.skip_compile:
        missing = [str(o) for _, o in jobs if not o.exists()]
        if missing:
            print("missing objects: " + str(missing[:5]), flush=True)
            return 1
        jobs = []
    else:
        # incremental: recompile a TU when its .cpp or any header is newer than its .o
        newest_h = 0.0
        if not a.full:
            for dp, dn, fn in os.walk(tree):
                dn[:] = [d for d in dn if d not in (
                    "build", ".git", "outsides", "GGUF_models", "poppler-25.12.0",
                    "Python314", "runtime_store", "tmp", "__pycache__", "node_modules")]
                for f in fn:
                    if f.lower().endswith((".h", ".hpp", ".hh", ".hxx", ".inc", ".inl")):
                        try:
                            newest_h = max(newest_h, os.path.getmtime(os.path.join(dp, f)))
                        except OSError:
                            pass
        keep = []
        if not a.full:
            for src, obj in jobs:
                try:
                    om = obj.stat().st_mtime
                    sm = (tree / src).stat().st_mtime
                except OSError:
                    om, sm = 0.0, 1.0
                if om > 0 and sm <= om and newest_h <= om:
                    keep.append((src, obj))
            jobs = [j for j in jobs if j not in keep]
            print(f"incremental: recompile {len(jobs)} skip {len(keep)} (newest_h={newest_h:.0f})",
                  flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=a.jobs) as ex:
        for src, rc, dt, err in ex.map(compile_one, jobs):
            if rc != 0:
                fails.append((src, err))
                print(f"FAIL {src} ({dt:.1f}s)\n{err}", flush=True)
            else:
                print(f"ok   {src} ({dt:.1f}s)", flush=True)
    if fails:
        print(f"BUILD FAILED: {len(fails)} files", flush=True)
        return 1
    objs = [str(o) for _, o in all_jobs]
    link = [GPP, "-o", "phoenix_main.exe", *objs, "-Wl,--start-group", *split_flags(libs),
            "-Wl,--end-group", r"poppler-25.12.0\Library\lib\poppler-cpp.lib",
            r"poppler-25.12.0\Library\lib\poppler.lib", "-LPython314\\libs", "-lpython314",
            "-lws2_32", "-Wl,--wrap,__emutls_get_address", a.opt]
    p = subprocess.run(link, cwd=str(tree), capture_output=True, text=True,
                       encoding="utf-8", errors="replace",
                       creationflags=BELOW_NORMAL)
    if p.returncode != 0:
        print("LINK FAILED\n" + (p.stderr or p.stdout)[-4000:], flush=True)
        return 1
    exe = tree / "phoenix_main.exe"
    print(f"BUILD OK {exe} {exe.stat().st_size} bytes in {time.time()-t_all:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
