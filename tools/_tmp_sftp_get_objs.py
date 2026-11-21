#!/usr/bin/env python3
"""Pull RDK obj/*.o except the three TUs we will rebuild on the host."""
import posixpath
import sys
from pathlib import Path

import paramiko

HOST = "192.168.0.107"
USER = "sunrise"
PASS = "sunrise"
REMOTE = "/media/KINGSTON/v6.0Alixander/phoenix/build/rdk-aarch64/obj"
LOCAL = Path(__file__).resolve().parents[1] / "build" / "rdk-aarch64" / "obj"
SKIP = {"main.o", "autonomy_stack.o", "mission_lifecycle.o"}


def main() -> int:
    LOCAL.mkdir(parents=True, exist_ok=True)
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username=USER, password=PASS, timeout=20)
    sftp = client.open_sftp()
    names = [n for n in sftp.listdir(REMOTE) if n.endswith(".o") and n not in SKIP]
    for i, name in enumerate(names, 1):
        dest = LOCAL / name
        print(f"[{i}/{len(names)}] {name}", flush=True)
        sftp.get(posixpath.join(REMOTE, name), str(dest))
    sftp.close()
    client.close()
    print(f"got {len(names)} objects -> {LOCAL}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
