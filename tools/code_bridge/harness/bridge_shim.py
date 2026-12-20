#!/usr/bin/env python3
"""Isolated DeepSeek 1214 shim for the ShortGoal code bridge.

This is the existing llama.cpp/OpenAI-compatible DeepSeek shim
(E:\\phx_cand\\deepseek_shim.py) copied into this task's own tree. The only
functional addition is tool-call passthrough: the A1.4 five-tool code agent
needs the OpenAI `tools` request field and the assistant `tool_calls` reply.

It listens on 127.0.0.1:8097 by default, uses the existing
E:\\phx_data\\.deepseek_base/.deepseek_token credentials, and pins the existing
model id `deepseek-v4.1-flash-1214`. It never starts or touches the 8B server,
the production 8082/8199 shims, or any local llama-server.
"""
from __future__ import annotations

import argparse
import json
import os
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CRED = Path(os.environ.get("BRIDGE_CRED_DIR", r"E:\phx_data"))
BASE = (CRED / ".deepseek_base").read_text().strip().rstrip("/")
KEY = (CRED / ".deepseek_token").read_text().strip()
MODEL = "deepseek-v4.1-flash-1214"
FALLBACK_MODELS = [MODEL]
BRIDGE_ROOT = Path(os.environ.get("BRIDGE_ROOT", str(Path(__file__).resolve().parents[1])))
EVIDENCE_DIR = Path(os.environ.get("BRIDGE_EVIDENCE_DIR", str(BRIDGE_ROOT / "evidence")))
LOG = EVIDENCE_DIR / "shim_calls.jsonl"
USAGE_LOG = EVIDENCE_DIR / "shim_usage.jsonl"
ERROR_LOG = EVIDENCE_DIR / "shim_errors.log"
LOG_LOCK = threading.Lock()


def _append(path: Path, obj: dict):
    line = json.dumps(obj, ensure_ascii=False) + "\n"
    with LOG_LOCK:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(line)


def strip_template(prompt: str) -> str:
    text = prompt
    for tok in ("<|im_start|>", "<|im_end|>", "<|startoftext|>", "<|endoftext|>",
                "<|system|>", "<|user|>", "<|assistant|>", "### Instruction:",
                "### Response:"):
        text = text.replace(tok, "")
    return text.strip()


def call_deepseek(messages, max_tokens, temperature, top_p, tools=None,
                  tool_choice=None, reasoning_effort=None, model=None):
    last = None
    deadline = time.time() + 280
    for attempt in range(2):
        use_model = model if attempt == 0 else FALLBACK_MODELS[0]
        if time.time() > deadline:
            break
        body = {
            "model": use_model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": False,
            "reasoning_effort": reasoning_effort or "none",
        }
        if top_p is not None:
            body["top_p"] = top_p
        if tools:
            body["tools"] = tools
        if tool_choice is not None:
            body["tool_choice"] = tool_choice
        req = urllib.request.Request(
            BASE + "/chat/completions", data=json.dumps(body).encode(),
            headers={"Authorization": "Bearer " + KEY,
                     "Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                j = json.loads(r.read().decode())
            msg = ((j.get("choices") or [{}])[0].get("message") or {})
            if msg.get("content") or msg.get("tool_calls"):
                j["_shim_model"] = use_model
                return j
            last = RuntimeError("empty content and no tool_calls")
        except Exception as exc:  # noqa: BLE001
            last = exc
            try:
                code = int(getattr(exc, "code", 0) or 0)
            except Exception:
                code = 0
            if code and code not in (429, 500, 502, 503, 504):
                break
        try:
            with open(ERROR_LOG, "a", encoding="utf-8") as fh:
                fh.write(f"{time.strftime('%H:%M:%S')} model={use_model} "
                         f"attempt={attempt} {last}\n")
        except OSError:
            pass
        time.sleep(1)
    raise last if last else RuntimeError("empty provider response")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        data = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b"{}"

    def do_GET(self):
        if self.path.startswith("/health"):
            return self._json(200, {"status": "ok", "shim": "shortgoal-bridge",
                                    "model": MODEL})
        if self.path.startswith("/props"):
            return self._json(200, {"model_path": MODEL})
        if self.path.startswith("/v1/models"):
            return self._json(200, {"data": [{"id": MODEL, "object": "model"}]})
        return self._json(200, {"ok": True, "path": self.path})

    def _log_usage(self, j, max_tokens, tool_count):
        try:
            u = j.get("usage") or {}
            _append(USAGE_LOG, {
                "ts": time.time(), "path": self.path,
                "model": j.get("_shim_model") or MODEL,
                "prompt_tokens": u.get("prompt_tokens"),
                "completion_tokens": u.get("completion_tokens"),
                "total_tokens": u.get("total_tokens"),
                "reasoning_tokens": u.get("reasoning_tokens") or 0,
                "max_tokens": max_tokens, "tool_count": tool_count,
            })
        except OSError:
            pass

    def do_POST(self):
        try:
            raw = self._body()
            try:
                obj = json.loads(raw.decode("utf-8", "replace") or "{}")
            except Exception:
                obj = {}
            try:
                _append(LOG, {"path": self.path, "keys": list(obj)[:16],
                              "has_tools": bool(obj.get("tools")),
                              "tool_count": len(obj.get("tools") or [])})
            except OSError:
                pass
            if self.path.startswith("/v1/chat/completions"):
                msgs = obj.get("messages") or [{"role": "user", "content": obj.get("prompt", "")}]
                tools = obj.get("tools") or None
                j = call_deepseek(
                    msgs, int(obj.get("max_tokens") or 2048),
                    float(obj.get("temperature", 0.2)), obj.get("top_p"),
                    tools=tools, tool_choice=obj.get("tool_choice"),
                    reasoning_effort=obj.get("reasoning_effort"),
                    model=obj.get("model") or MODEL)
                self._log_usage(j, int(obj.get("max_tokens") or 2048),
                                len(tools or []))
                ch0 = (j.get("choices") or [{}])[0]
                msg = ch0.get("message") or {}
                out_msg = {"role": "assistant",
                           "content": msg.get("content") or ""}
                if msg.get("tool_calls"):
                    out_msg["tool_calls"] = msg["tool_calls"]
                if msg.get("reasoning_content"):
                    out_msg["reasoning_content"] = msg["reasoning_content"]
                return self._json(200, {
                    "id": "cmpl", "object": "chat.completion", "model": MODEL,
                    "choices": [{"index": 0, "message": out_msg,
                                 "finish_reason": ch0.get("finish_reason", "stop")}],
                    "usage": j.get("usage") or {}})
            prompt = strip_template(str(obj.get("prompt", "")))
            j = call_deepseek([{"role": "user", "content": prompt}],
                              int(obj.get("n_predict") or obj.get("max_tokens") or 1024),
                              float(obj.get("temperature", 0.2)), obj.get("top_p"),
                              reasoning_effort=obj.get("reasoning_effort"),
                              model=obj.get("model") or MODEL)
            self._log_usage(j, int(obj.get("n_predict") or obj.get("max_tokens") or 1024), 0)
            ch = ((j.get("choices") or [{}])[0].get("message") or {}).get("content", "")
            return self._json(200, {"content": ch, "stop": True, "model": MODEL,
                                    "tokens_predicted": (j.get("usage") or {}).get(
                                        "completion_tokens", 0)})
        except Exception as exc:  # never crash the server; report the error
            return self._json(500, {"error": f"{type(exc).__name__}: {exc}"})


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8097)
    a = ap.parse_args()
    for p in (LOG, USAGE_LOG, ERROR_LOG):
        p.parent.mkdir(parents=True, exist_ok=True)
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    print(f"shortgoal DeepSeek 1214 shim on 127.0.0.1:{a.port} -> {BASE} {MODEL}",
          flush=True)
    srv.serve_forever()
