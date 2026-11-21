#!/usr/bin/env python3
"""Pack outsides/llamacpp source (no build dirs, no .git) for the RDK build.

Usage:  python tools/pack_llamacpp_src.py > build/llamacpp_src.tar.gz
"""
import os
import sys
import tarfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC = os.path.join(ROOT, "outsides", "llamacpp")

EXCLUDE_DIRS = {".git", "build", "build-gcc", "build-rdk", "__pycache__", "vendor"}

def main():
    out = sys.stdout.buffer
    with tarfile.open(fileobj=out, mode="w:gz") as tf:
        for dirpath, dirnames, filenames in os.walk(SRC):
            dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
            for name in sorted(filenames):
                full = os.path.join(dirpath, name)
                rel = os.path.relpath(full, SRC).replace(os.sep, "/")
                tf.add(full, arcname=rel)
    return 0

if __name__ == "__main__":
    sys.exit(main())
