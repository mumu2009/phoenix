#!/usr/bin/env python3
import json, re, urllib.request
from collections import Counter

h = {"Authorization": "Bearer local-rdk-debug"}
req = urllib.request.Request("http://127.0.0.1:5080/api/mission/status", headers=h)
d = json.loads(urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace"))
m = ((d.get("result") or {}).get("stats") or {}).get("mission") or {}
t = m.get("deliverable") or ""
print("id", m.get("id"), "len", len(t), "words", len(t.split()))

# paragraph-ish chunks
paras = [p.strip() for p in re.split(r"\n\s*\n", t) if p.strip()]
print("paragraphs", len(paras))

# near-duplicate paragraphs (first 80 chars)
heads = [re.sub(r"\s+", " ", p)[:80] for p in paras]
c = Counter(heads)
dups = [(k, v) for k, v in c.items() if v >= 2 and len(k) >= 40]
print("dup_para_prefixes", len(dups))
for k, v in dups[:12]:
    print(f"  x{v} {k!r}")

# chapter mentions
for ch in re.findall(r"(?im)chapter\s+\d+", t):
    pass
chs = Counter(re.findall(r"(?i)Chapter\s+(\d+)", t))
print("chapter_mentions", dict(chs))

# fence balance
print("fence_ticks", t.count("```"))

# mid-cut ends
print("ends_mid", not t.rstrip().endswith((".", ":", ")", "`", "*", "-")))

# write for local read
open("/tmp/helios_deliv.txt", "w", encoding="utf-8").write(t)
print("wrote /tmp/helios_deliv.txt")
