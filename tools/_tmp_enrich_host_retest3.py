import json
import re
from pathlib import Path

p = Path(r"d:\_phoenix\_079\v6.0Alixander\phoenix\runtime_store\host_scope_soak_2h_retest3.json")
d = json.loads(p.read_text(encoding="utf-8"))
log = Path(
    r"d:\_phoenix\_079\v6.0Alixander\phoenix\runtime_store\eng_fix_tick_gw.out.log"
).read_text(encoding="utf-8", errors="replace")
chat_ok_lens = [
    int(m) for m in re.findall(r"\[chat\] llamacpp\(split\) ok=1 replyLen=(\d+)", log)
]
chat200 = len(re.findall(r"POST /api/chat -> 200", log))
gent = len(re.findall(r"generate-timeout", log))
d["llamaPid"] = 35572
d["llamaKept"] = True
d["gwPid"] = 11880
d["frontendPid"] = 2804
d["crosstalk"] = True
d["crosstalkKind"] = "chat-canary-echo-across-sessions"
d["trainableMemoryForeign"] = False
d["missionTickUncapped"] = True
d["fullDurationSec"] = d.get("elapsedSec")
d["gwAskEvidence"] = {
    "askSoakChatsLogged": chat200,
    "allHttp200": chat200 > 0,
    "chatReplyOk": len(chat_ok_lens),
    "replyLenRange": [min(chat_ok_lens), max(chat_ok_lens)] if chat_ok_lens else [],
    "generateTimeout": gent,
    "clientDowns": d.get("clientDowns"),
    "note": (
        "13 client urllib status=0 did not stop the 1h ask. "
        "gw has 200+replyLen bodies; downs are client-side."
    ),
}
d["verdictReason"] = (
    "Ran full 2h (mission 1h + ask 1h). leak is 3 chat-canary-echo across A/B/C "
    "sessions (model repeated SCOPECANARY-CHAT-* pattern), not foreign mission keys "
    "and not 1.1.1. generate-timeout=0, deliverable 39631 with canary, immediate ask "
    "327 chars / 56.8s not busy, busy=0 empty=0 timeout=0, llama 35572 kept. "
    "Client down=13 ignored per gw 200 bodies. isolationOk=false so soak "
    "verdict=FAIL (not FAIL_ENGINEERING)."
)
d["vsRetest2"] = {
    "retest2": {
        "missionId": "scope-retest-32276",
        "missionPhase": "1h 49466 chars canary leak=[]",
        "completeAsk": "ok 46276ms real body",
        "askPhase": "ok=15 empty=0 busy=0 down=5; STOPPED at ~24min on client down storm",
        "verdict": "FAIL_ENGINEERING (did not finish 1h ask)",
    },
    "retest3": {
        "missionId": "scope-retest3-39324",
        "missionPhase": "1h 39631 chars canary onesJunk=false generate-timeout=0",
        "completeAsk": "ok 56809ms 327 chars not busy",
        "askPhase": "ok=35 empty=0 busy=0 timeout=0 down=13; FULL 1h ask finished",
        "improved": "did not stop on client down; generate-timeout=0; llama never died",
        "worse": "3 session canary echoes (retest2 leak=[])",
    },
}
d["note"] = (
    "retest3 after mission-tick uncap. old watch PASS not reused. "
    "no llama /health. no git commit. llama 35572 kept. client timeout 240s."
)
p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
print("host report enriched", p)
print("verdict", d["verdict"], "elapsed", d["elapsedSec"])
