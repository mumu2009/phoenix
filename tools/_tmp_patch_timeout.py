#!/usr/bin/env python3
import json
from pathlib import Path

p = Path("/media/KINGSTON/v6.0Alixander/phoenix/config/phoenix.json")
d = json.loads(p.read_text(encoding="utf-8"))
mission = d.setdefault("mission", {})
mission["llmTimeoutMs"] = 5400000
mission["goalClipChars"] = 8000
p.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print("patched", p, "llmTimeoutMs", mission["llmTimeoutMs"], "goalClipChars", mission["goalClipChars"])
