#!/usr/bin/env python3
"""Fetch aarch64 sysroot from RDK X5 for host cross-compilation."""
from __future__ import annotations

import argparse
import subprocess
import sys
import tarfile
from io import BytesIO
from pathlib import Path

try:
    import paramiko
except ImportError:
    print("ERROR: pip install paramiko", file=sys.stderr)
    raise SystemExit(1)

REMOTE_TAR_CMD = (
    "cd / && tar czf - "
    "lib/aarch64-linux-gnu "
    "usr/include usr/lib/aarch64-linux-gnu "
    "usr/local/include usr/local/lib "
    "usr/include/eigen3 "
    "usr/include/dnn usr/lib/libdnn.so usr/lib/libhbrt_bayes_aarch64.so "
    "2>/dev/null"
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("target", nargs="?", default="192.168.0.107")
    parser.add_argument("out", nargs="?", default="build/rdk-sysroot")
    parser.add_argument("--user", default="sunrise")
    parser.add_argument("--password", default="sunrise")
    parser.add_argument("--port", type=int, default=22)
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[1]
    out = Path(args.out)
    if not out.is_absolute():
        out = root / out
    out.mkdir(parents=True, exist_ok=True)

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    print(f"[sysroot] connecting {args.user}@{args.target} -> {out}")
    client.connect(
        args.target,
        port=args.port,
        username=args.user,
        password=args.password,
        timeout=30,
        allow_agent=False,
        look_for_keys=False,
    )
    try:
        _, stdout, stderr = client.exec_command(REMOTE_TAR_CMD, timeout=600)
        data = stdout.read()
        err = stderr.read().decode("utf-8", "replace").strip()
        code = stdout.channel.recv_exit_status()
        if code != 0:
            print(f"[sysroot] remote tar exit {code}: {err}", file=sys.stderr)
            return 1
        if len(data) < 1_000_000:
            print(f"[sysroot] archive too small ({len(data)} bytes)", file=sys.stderr)
            return 1
        with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as tf:
            for member in tf.getmembers():
                if member.issym() or member.islnk():
                    continue
                tf.extract(member, out, filter="data")

        # Recreate essential dynamic linker symlinks skipped above.
        lib_dir = out / "lib"
        gnu_dir = lib_dir / "aarch64-linux-gnu"
        ld_target = gnu_dir / "ld-linux-aarch64.so.1"
        if ld_target.is_file():
            link = lib_dir / "ld-linux-aarch64.so.1"
            if not link.exists():
                try:
                    link.symlink_to("aarch64-linux-gnu/ld-linux-aarch64.so.1")
                except OSError:
                    pass
    finally:
        client.close()

    marker = out / "usr/include/dnn/hb_dnn.h"
    if not marker.is_file():
        print(f"[sysroot] missing {marker}", file=sys.stderr)
        return 1

    size_mb = sum(f.stat().st_size for f in out.rglob("*") if f.is_file()) / (1024 * 1024)
    print(f"[sysroot] OK: {out} ({size_mb:.1f} MiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
