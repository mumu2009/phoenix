# -*- coding: utf-8 -*-
"""Diagnostic probe (NOT a design cell): verify the server honours the sampling
fields we sweep (top_p, repeat_penalty, max_tokens).  Not written to any ledger.
"""
import json
import sys

import requests

port = int(sys.argv[1])
base = f"http://127.0.0.1:{port}"

props = requests.get(base + "/props", timeout=15).json()
print("model_path:", props.get("model_path"))
print("defaults:", {k: props.get(k) for k in
                    ("default_generation_settings", "total_slots", "n_ctx")})

prompt = "A: 某地暴雨预警\nB: 明星离婚\n6小时后哪个更可能仍在榜？只答 A 或 B。\n答案："


def one(**kw):
    body = {"messages": [{"role": "user", "content": prompt}],
            "max_tokens": kw.pop("max_tokens", 8), "stream": False}
    body.update(kw)
    r = requests.post(base + "/v1/chat/completions", json=body, timeout=60)
    r.raise_for_status()
    j = r.json()
    return (j["choices"][0]["message"]["content"] or "").strip(), j.get("usage", {})


print("\n-- max_tokens=1 vs 8 (temp 0) --")
for mt in (1, 8):
    out, u = one(temperature=0.0, top_p=1.0, max_tokens=mt)
    print(mt, repr(out), u.get("completion_tokens"))

print("\n-- repeat_penalty 1.0 vs 2.0 (temp 1.0, 5 samples each) --")
for rp in (1.0, 2.0):
    outs = [one(temperature=1.0, top_p=1.0, repeat_penalty=rp)[0] for _ in range(5)]
    print(rp, outs)

print("\n-- top_p 0.1 vs 1.0 (temp 1.0, 5 samples each) --")
for tp in (0.1, 1.0):
    outs = [one(temperature=1.0, top_p=tp, repeat_penalty=1.0)[0] for _ in range(5)]
    print(tp, outs)

print("\n-- system prompt acceptance --")
body = {"messages": [{"role": "system", "content": "Be literal and terse. Output only A or B."},
                     {"role": "user", "content": prompt}],
        "temperature": 0.0, "max_tokens": 4, "stream": False}
r = requests.post(base + "/v1/chat/completions", json=body, timeout=60)
print(r.status_code, repr((r.json()["choices"][0]["message"]["content"] or "").strip()))
