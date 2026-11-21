"""One loaded conditional model, many decisions.

Each TCP connection to 127.0.0.1:8107 carries one JSON line and
receives one JSON line. The decision is meme_cond_once.decide.
THRESHOLD is not refit. Logs go to stderr. A second process that
cannot bind the port exits without loading another copy.
"""

from __future__ import annotations

import json
import socket
import sys

import torch

from meme_cond_once import THRESHOLD, decide

HOST = "127.0.0.1"
PORT = 8107


def main() -> int:
    from transformers import AutoModelForCausalLM, AutoTokenizer
    import meme_pair_train as pair

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind((HOST, PORT))
    except OSError as exc:
        sys.stderr.write(f"bind failed {exc}\n")
        return 2
    tokenizer = AutoTokenizer.from_pretrained(str(pair.MODEL_DIR))
    model = AutoModelForCausalLM.from_pretrained(
        str(pair.MODEL_DIR), torch_dtype=torch.float32
    )
    model.eval()
    sys.stderr.write(f"loaded threshold={THRESHOLD}\n")
    sys.stderr.flush()
    sock.listen(4)
    sock.settimeout(None)
    sys.stderr.write(f"listening {HOST}:{PORT}\n")
    sys.stderr.flush()
    while True:
        conn, _addr = sock.accept()
        try:
            conn.settimeout(60)
            buf = b""
            while b"\n" not in buf and len(buf) < 1000000:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                buf += chunk
            path, margin = "", 0.0
            line = buf.split(b"\n", 1)[0]
            if line:
                request = json.loads(line.decode("utf-8"))
                description = str(request.get("description", ""))
                profiles = request.get("profiles") or []
                if description and isinstance(profiles, list):
                    path, margin = decide(model, tokenizer, description, profiles)
            payload = json.dumps({"path": path, "margin": margin}) + "\n"
            conn.sendall(payload.encode("utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeError):
            try:
                conn.sendall(b'{"path":"","margin":0.0}\n')
            except OSError:
                pass
        finally:
            conn.close()


if __name__ == "__main__":
    sys.exit(main())
