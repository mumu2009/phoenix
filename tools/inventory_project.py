#!/usr/bin/env python3
"""Walk a directory and emit `relpath|size|md5` lines for each file.

Usage: inventory_project.py <root>

Excludes build artifacts, VCS dirs, runtime caches, large binaries so the
comparison focuses on actual project source/config/docs.
"""
import hashlib
import os
import sys


EXCLUDE_DIRS = {
    ".git", ".svn", ".hg", "node_modules", "__pycache__", ".vscode",
    ".idea", "build", "build_rdk", "build_linux", "build_win", "cmake_build",
    "runtime_store", "logs", "tmp", "temp", ".cache", "dist",
    # Third-party vendored libs - tracked separately, not part of project source
    "outsides", "third_party", "thirdparty", "vendor", "externals",
}

EXCLUDE_EXT = {
    ".o", ".obj", ".a", ".so", ".dll", ".dylib", ".exe", ".pdb",
    ".ilk", ".exp", ".lib", ".bin", ".onnx", ".gguf", ".pt", ".pth",
    ".bin", ".zip", ".tar", ".gz", ".7z", ".rar", ".jpg", ".jpeg",
    ".png", ".gif", ".bmp", ".mp4", ".mp3", ".wav", ".pdf",
    ".class", ".pyc", ".pyo",
}

EXCLUDE_NAMES = {
    "phoenix_main", "phoenix_main.exe", "gtest_runner", "gtest_runner.exe",
    "compile_commands.json", "tags", "TAGS",
}

MAX_SIZE = 64 * 1024 * 1024  # skip files larger than 64MB for md5 speed


def md5_of(path: str) -> str:
    h = hashlib.md5()
    try:
        with open(path, "rb") as f:
            while True:
                chunk = f.read(1 << 20)
                if not chunk:
                    break
                h.update(chunk)
    except OSError:
        return "ERR"
    return h.hexdigest()


def should_skip(name: str, is_dir: bool) -> bool:
    if is_dir:
        return name in EXCLUDE_DIRS
    if name in EXCLUDE_NAMES:
        return True
    _, ext = os.path.splitext(name)
    return ext.lower() in EXCLUDE_EXT


def walk(root: str):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not should_skip(d, True))
        for name in sorted(filenames):
            if should_skip(name, False):
                continue
            full = os.path.join(dirpath, name)
            try:
                size = os.path.getsize(full)
            except OSError:
                continue
            if size > MAX_SIZE:
                continue
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            md5 = md5_of(full)
            print(f"{rel}|{size}|{md5}", flush=True)


def main():
    if len(sys.argv) != 2:
        print("usage: inventory_project.py <root>", file=sys.stderr)
        sys.exit(1)
    walk(sys.argv[1])


if __name__ == "__main__":
    main()
