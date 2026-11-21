#!/usr/bin/env python3
"""Generate the RDK X5 netboot manifest: relpath|size|md5 for exactly the
files the on-device build + run needs.  Streams md5 in 1 MiB chunks; skips
files > 256 MiB.  Models, Python314, build/, runtime_store and tests are NOT
included - in (cpu,cpu,cpu) mode the heavy models live on the host and only
the gateway runs on the RDK.

Usage:  python tools/rdk_netboot_manifest.py [root] > build/rdk_netboot_manifest.txt
"""
import hashlib
import os
import sys

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else ".")

# dirs whose EVERY file is included (build inputs only)
INCLUDE_ALL_DIRS = {
    "main_hub_parts", "addons", "module_overrides", "config",
}
# path prefixes whose every file is included (multi-component dirs)
INCLUDE_ALL_PREFIXES = (
    "outsides/bullet3/",
    # Prebuilt aarch64 binaries (host cross-compile) + React UI
    "build/rdk-aarch64/",
    "079project_frontend/build/",
)
# root-level extensions included
INCLUDE_EXT = {".cpp", ".hpp", ".h", ".inc", ".bat"}
# tools/: only the build scripts + compat header
TOOLS_INCLUDE = {
    "build_rdk_x5_compat.sh", "build_rdk_x5_env.sh", "build_rdk_x5.sh",
    "build_rdk_x5_cross.sh", "build_rdk_x5_cross.bat", "rdk_sysroot_fetch.sh",
    "rdk_x5_win_compat.h", "rdk_netboot_fetch.py", "rdk_netboot_v8.sh",
    "rdk_netboot_build_and_run.sh", "rdk_llama_setup.sh", "rdk_fetch_models.sh",
    "rdk_mission_smoke.sh",
    "rdk_cpu_cpu_cpu.sh", "rdk_cpu_cpu_cpu_v2.sh",
}
EXCLUDE_ANYWHERE = {
    ".git", "__pycache__", "node_modules",
}
MAX_SIZE = 256 * 1024 * 1024


def md5_of(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def relp(root, path):
    return os.path.relpath(path, root).replace(os.sep, "/")


def main():
    out = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDE_ANYWHERE]
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            rel = relp(ROOT, full)
            parts = rel.split("/")
            first = parts[0]
            if rel.startswith(INCLUDE_ALL_PREFIXES):
                pass
            elif first in INCLUDE_ALL_DIRS:
                pass
            elif first == "tools":
                if name not in TOOLS_INCLUDE:
                    continue
            elif len(parts) == 1:
                ext = os.path.splitext(name)[1].lower()
                if ext not in INCLUDE_EXT:
                    continue
            else:
                continue
            try:
                size = os.path.getsize(full)
            except OSError:
                continue
            if size > MAX_SIZE:
                continue
            try:
                digest = md5_of(full)
            except OSError:
                continue
            out.append(f"{rel}|{size}|{digest}")
    for line in out:
        print(line, flush=True)


if __name__ == "__main__":
    main()
