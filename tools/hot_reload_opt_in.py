#!/usr/bin/env python3
"""Production opt-in toggle for Phoenix config/feature hot reload.

The merged code starts the reload watcher only when both
main.configHotReload (legacy switch) and main.configHotReloadOptIn are true.
The opt-in key is absent from production config, so the watcher stays off until
an operator runs this tool and restarts the gateway.

This tool:
  * reads and validates the JSON before writing;
  * writes atomically (same-directory temp file + os.replace);
  * keeps the file's CRLF/LF style;
  * makes a timestamped backup next to the config before changing it;
  * changes only main.configHotReloadOptIn.

Usage:
  python tools/hot_reload_opt_in.py status
  python tools/hot_reload_opt_in.py enable --dry-run
  python tools/hot_reload_opt_in.py enable
  python tools/hot_reload_opt_in.py disable
  python tools/hot_reload_opt_in.py --config <path> status
"""

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config" / "phoenix.json"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def state_of(doc: dict) -> dict:
    main = doc.get("main")
    if not isinstance(main, dict):
        raise SystemExit("invalid config: main is not an object")
    legacy = main.get("configHotReload")
    if not isinstance(legacy, bool):
        # The C++ reader's default for the legacy switch is true (unchanged).
        legacy_effective = True
    else:
        legacy_effective = legacy
    opt = main.get("configHotReloadOptIn")
    opt_effective = opt if isinstance(opt, bool) else False
    return {
        "legacy_configHotReload_present": isinstance(legacy, bool),
        "legacy_configHotReload_effective": legacy_effective,
        "configHotReloadOptIn_present": isinstance(opt, bool),
        "configHotReloadOptIn_effective": opt_effective,
        "watcher_would_start": bool(legacy_effective and opt_effective),
    }


def read_config(path: Path):
    raw = path.read_bytes()
    has_crlf = b"\r\n" in raw
    has_bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    doc = json.loads(text)
    if not isinstance(doc, dict):
        raise SystemExit("invalid config: root is not an object")
    return raw, text, doc, has_crlf, has_bom


def write_atomic(path: Path, raw_text: str, has_crlf: bool, has_bom: bool):
    doc = json.loads(raw_text)  # validate before replacing
    if not isinstance(doc, dict):
        raise SystemExit("refusing to write: root is not an object")
    payload = json.dumps(doc, indent=2, ensure_ascii=False)
    if has_crlf:
        payload = payload.replace("\n", "\r\n")
    data = payload.encode("utf-8")
    if has_bom:
        data = b"\xef\xbb\xbf" + data
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default=str(DEFAULT_CONFIG))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-backup", action="store_true")
    ap.add_argument("command", choices=["status", "enable", "disable"])
    args = ap.parse_args()
    path = Path(args.config).resolve()
    if not path.is_file():
        print(f"config not found: {path}", file=sys.stderr)
        return 2

    raw, text, doc, has_crlf, has_bom = read_config(path)
    before = state_of(doc)

    if args.command == "status":
        print(
            json.dumps(
                {
                    "path": str(path),
                    "sha256": sha256_bytes(raw),
                    **before,
                },
                indent=2,
            )
        )
        return 0

    main_obj = doc["main"]
    if args.command == "enable":
        main_obj["configHotReloadOptIn"] = True
    else:
        main_obj.pop("configHotReloadOptIn", None)

    after = state_of(doc)

    if args.command == "enable" and before["configHotReloadOptIn_effective"] is True:
        print(json.dumps({"path": str(path), "changed": False, **before}, indent=2))
        return 0
    if args.command == "disable" and not before["configHotReloadOptIn_present"]:
        print(json.dumps({"path": str(path), "changed": False, **before}, indent=2))
        return 0

    if args.dry_run:
        print(
            json.dumps(
                {
                    "path": str(path),
                    "dry_run": True,
                    "changed": True,
                    "before": before,
                    "after": after,
                },
                indent=2,
            )
        )
        return 0

    backup_path = None
    if not args.no_backup:
        stamp = time.strftime("%Y%m%d_%H%M%S")
        backup_path = path.with_name(path.name + f".bak-hot-reload-{stamp}")
        shutil.copy2(path, backup_path)

    write_atomic(path, json.dumps(doc, indent=2, ensure_ascii=False), has_crlf, has_bom)
    new_raw = path.read_bytes()
    new_sha = sha256_bytes(new_raw)
    print(
        json.dumps(
            {
                "path": str(path),
                "changed": True,
                "backup": str(backup_path) if backup_path else None,
                "sha256_before": sha256_bytes(raw),
                "sha256_after": new_sha,
                "before": before,
                "after": after,
                "note": "Restart the gateway to apply; the opt-in is read at startup.",
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
