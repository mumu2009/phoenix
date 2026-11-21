#!/usr/bin/env python3
import argparse
import sys
import time

import paramiko

HOST = "192.168.0.107"
USER = "sunrise"
PASS = "sunrise"


def connect():
    last = None
    for i in range(8):
        try:
            client = paramiko.SSHClient()
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            client.connect(
                HOST,
                username=USER,
                password=PASS,
                timeout=30,
                banner_timeout=90,
                auth_timeout=90,
            )
            return client
        except Exception as e:
            last = e
            print(f"ssh-fail {i} {type(e).__name__}: {e}", flush=True)
            time.sleep(4)
    raise last


def run(cmd: str, timeout: int = 120) -> int:
    client = connect()
    print(f"ssh-run {cmd}", flush=True)
    try:
        stdin, stdout, stderr = client.exec_command(cmd, get_pty=False, timeout=timeout)
        chan = stdout.channel
        deadline = time.time() + timeout
        while True:
            if chan.recv_ready():
                chunk = chan.recv(4096).decode("utf-8", errors="replace")
                if chunk:
                    sys.stdout.write(chunk)
                    sys.stdout.flush()
            if chan.recv_stderr_ready():
                chunk = chan.recv_stderr(4096).decode("utf-8", errors="replace")
                if chunk:
                    sys.stderr.write(chunk)
                    sys.stderr.flush()
            if chan.exit_status_ready() and not chan.recv_ready() and not chan.recv_stderr_ready():
                break
            if time.time() > deadline:
                print("ssh-timeout", flush=True)
                break
            time.sleep(0.2)
        rc = chan.recv_exit_status() if chan.exit_status_ready() else 124
        print(f"ssh-rc {rc}", flush=True)
        return rc
    except Exception as e:
        print(f"ssh-exec-fail {type(e).__name__}: {e}", flush=True)
        return 1
    finally:
        client.close()


def put(local: str, remote: str) -> None:
    client = connect()
    sftp = client.open_sftp()
    print(f"put {local} -> {remote}", flush=True)
    sftp.put(local, remote)
    sftp.close()
    client.close()
    print("put-ok", flush=True)


def main() -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="action")
    r = sub.add_parser("run")
    r.add_argument("cmd")
    r.add_argument("--timeout", type=int, default=180)
    u = sub.add_parser("put")
    u.add_argument("local")
    u.add_argument("remote")
    args = p.parse_args()
    if args.action == "run":
        return run(args.cmd, args.timeout)
    if args.action == "put":
        put(args.local, args.remote)
        return 0
    p.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
