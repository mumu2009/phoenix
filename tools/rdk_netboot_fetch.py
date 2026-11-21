#!/usr/bin/env python3
"""RDK X5 netboot fetch: sync only the files the on-device build needs.

Streams each file to disk (never holds big files in RAM), creates parent
directories on demand, and verifies by size+md5 before deciding a download is
needed.  exFAT-friendly: one file at a time, plain names, no symlinks.

Usage:  python3 tools/rdk_netboot_fetch.py <manifest_url> <local_root> [base_url]
"""
import hashlib
import os
import sys
import urllib.request


def fetch_bytes(url, timeout=30):
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return resp.read()


def md5_of(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def main():
    if len(sys.argv) < 3:
        print("usage: rdk_netboot_fetch.py <manifest_url> <local_root> [base_url]", file=sys.stderr)
        return 2
    manifest_url, local_root = sys.argv[1], sys.argv[2]
    base = sys.argv[3] if len(sys.argv) > 3 else manifest_url.rsplit("/", 1)[0]
    os.makedirs(local_root, exist_ok=True)

    print(f"[fetch] manifest: {manifest_url}")
    text = fetch_bytes(manifest_url, timeout=60).decode("utf-8", "replace")
    entries = []
    for line in text.splitlines():
        line = line.strip()
        if not line or "|" not in line:
            continue
        rel, size, digest = line.split("|")
        entries.append((rel, int(size), digest))
    print(f"[fetch] manifest entries: {len(entries)}")

    need = 0
    for rel, size, digest in entries:
        target = os.path.join(local_root, rel.replace("/", os.sep))
        current = None
        if os.path.isfile(target) and os.path.getsize(target) == size:
            current = md5_of(target)
        if current == digest:
            continue
        need += 1

    print(f"[fetch] files to download: {need}")
    done = 0
    bytes_total = 0
    for idx, (rel, size, digest) in enumerate(entries):
        target = os.path.join(local_root, rel.replace("/", os.sep))
        current = None
        if os.path.isfile(target) and os.path.getsize(target) == size:
            current = md5_of(target)
        if current == digest:
            continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        url = base.rstrip("/") + "/" + rel
        for attempt in range(3):
            try:
                with urllib.request.urlopen(url, timeout=120) as resp, \
                        open(target + ".part", "wb") as out:
                    while True:
                        chunk = resp.read(1 << 20)
                        if not chunk:
                            break
                        out.write(chunk)
                break
            except Exception as exc:  # noqa: BLE001
                if attempt == 2:
                    print(f"[fetch] FAIL {rel}: {exc}", file=sys.stderr)
                    continue
        else:
            continue
        if os.path.getsize(target + ".part") == size and md5_of(target + ".part") == digest:
            os.replace(target + ".part", target)
            done += 1
            bytes_total += size
        else:
            try:
                os.remove(target + ".part")
            except OSError:
                pass
            print(f"[fetch] VERIFY-FAIL {rel}", file=sys.stderr)
        if done % 200 == 0 and done:
            print(f"[fetch] progress {done}/{need}  {bytes_total // (1 << 20)} MiB", flush=True)
    print(f"[fetch] DONE: {done} files, {bytes_total // (1 << 20)} MiB")
    return 0 if done == need else 1


if __name__ == "__main__":
    sys.exit(main())
