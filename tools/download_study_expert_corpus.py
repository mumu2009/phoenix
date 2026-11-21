#!/usr/bin/env python3
"""Download a small public corpus for the tiny goal expert.

Uses a Chinese Hugging Face mirror. Writes an excerpt plus PROVENANCE.json
(source URL, the license string published with the dataset, byte count).
Does not touch llama-server or any GGUF weights.
"""

from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "runtime_store" / "datasets" / "study_expert"
CORPUS = OUT_DIR / "corpus.txt"
PROVENANCE = OUT_DIR / "PROVENANCE.json"
MAX_BYTES = 400_000

CANDIDATES = [
    "https://hf-mirror.com/datasets/Salesforce/wikitext/resolve/main/wikitext-2-raw-v1/test-00000-of-00001.parquet",
]
README_URLS = [
    "https://hf-mirror.com/datasets/Salesforce/wikitext/resolve/main/README.md",
]

FALLBACK_LICENSE = (
    "cc-by-sa-3.0 and gfdl, as listed on the Salesforce/wikitext dataset card "
    "(hf-mirror). WikiText-2 is Wikipedia text; the card names both licenses."
)


def fetch(url: str, limit: int | None = None) -> bytes:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "phoenix-study-development/1.0"},
    )
    with urllib.request.urlopen(req, timeout=90) as resp:
        if limit is None:
            return resp.read()
        return resp.read(limit)


def license_from_readme(text: str) -> str:
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.strip() != "license:":
            continue
        names = []
        for nxt in lines[i + 1 : i + 8]:
            stripped = nxt.strip()
            if stripped.startswith("- "):
                names.append(stripped[2:].strip())
            elif stripped:
                break
        if names:
            return (
                " and ".join(names)
                + " (Salesforce/wikitext dataset card, WikiText-2 raw test split)"
            )
    return ""


def parquet_to_text(blob: bytes) -> str:
    import io

    import pyarrow.parquet as pq

    table = pq.read_table(io.BytesIO(blob), columns=["text"])
    parts = []
    for value in table.column("text").to_pylist():
        if not isinstance(value, str):
            continue
        line = " ".join(value.split())
        if line:
            parts.append(line)
    return "\n".join(parts) + ("\n" if parts else "")


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    blob = b""
    used = ""
    errors: list[str] = []
    for url in CANDIDATES:
        try:
            blob = fetch(url)
        except Exception as exc:  # noqa: BLE001 - record every mirror failure
            errors.append(f"{url}: {exc}")
            continue
        if blob.startswith(b"version https://git-lfs"):
            errors.append(f"{url}: git-lfs pointer")
            blob = b""
            continue
        if len(blob) < 1000 or blob[:200].lower().find(b"<html") >= 0:
            errors.append(f"{url}: payload is not a parquet file ({len(blob)} bytes)")
            blob = b""
            continue
        if not blob.startswith(b"PAR1"):
            errors.append(f"{url}: missing PAR1 magic")
            blob = b""
            continue
        used = url
        break
    if not blob or not used:
        print("[study-expert] all mirrors failed", file=sys.stderr)
        for line in errors:
            print("  " + line, file=sys.stderr)
        return 1

    try:
        text = parquet_to_text(blob)
    except Exception as exc:  # noqa: BLE001
        print(f"[study-expert] parquet parse failed: {exc}", file=sys.stderr)
        return 1
    encoded = text.encode("utf-8")
    truncated = len(encoded) > MAX_BYTES
    if truncated:
        text = encoded[:MAX_BYTES].decode("utf-8", errors="ignore")
        if "\n" in text:
            text = text[: text.rfind("\n")]
        if not text.endswith("\n"):
            text += "\n"
    CORPUS.write_text(text, encoding="utf-8")

    license_text = ""
    readme_url = ""
    for url in README_URLS:
        try:
            readme = fetch(url).decode("utf-8", errors="replace")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{url}: {exc}")
            continue
        license_text = license_from_readme(readme)
        if license_text:
            readme_url = url
            break
    if not license_text:
        license_text = FALLBACK_LICENSE

    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    provenance = {
        "name": "WikiText-2 raw test excerpt",
        "sourceUrl": used,
        "readmeUrl": readme_url,
        "license": license_text,
        "licenseFallback": not bool(readme_url),
        "bytes": len(text.encode("utf-8")),
        "lines": text.count("\n"),
        "truncated": truncated,
        "sha256": digest,
        "purpose": "Train and forward-check the local tiny goal expert. Not used as chat prompt text.",
        "mirrorErrors": errors,
    }
    PROVENANCE.write_text(json.dumps(provenance, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[study-expert] wrote {CORPUS} bytes={provenance['bytes']} lines={provenance['lines']}")
    print(f"[study-expert] source {used}")
    print(f"[study-expert] license {license_text[:180]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
