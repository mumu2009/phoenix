import json
from pathlib import Path

p = Path(r"d:\_phoenix\_079\v6.0Alixander\phoenix\runtime_store\rdk_scope_soak_3h_retest3.json")
d = json.loads(p.read_text(encoding="utf-8"))
d["llamaPid"] = 1033191
d["llamaKept"] = True
d["gwPid"] = 1049547
d["frontendPid"] = 1049593
d["gwBinaryMtime"] = "2026-09-22T08:55"
d["gwMd5"] = "cb47bf7c998298916cfd6e747d6e44f4"
d["crosstalk"] = False
d["trainableMemoryForeign"] = False
d["missionTickUncapped"] = True
d["askHourHadBodies"] = False
d["fullDurationSec"] = d.get("elapsedSec")
d["gwAskEvidence"] = {
    "askSoakChatsLogged": 23,
    "allHttp200": True,
    "askReplyLen": 0,
    "missionTickReplyLens": [1271, 1458, 1442, 1438, 1437],
    "missionReplyLenMax": 1458,
    "chatReplyOkDuringMission": 6,
    "chatFailAfterReport": 25,
    "generateTimeout": 0,
    "note": (
        "Mission ticks produced real bodies (replyLen 1271-1458, no 120s generate-timeout). "
        "After report, POST /api/chat -> 200 but [chat] ok=0 replyLen=0 (aborted). "
        "Client urllib status=0 is consistent with empty/abort, not a hidden 200 body. "
        "Did not stop the remaining ask hour."
    ),
}
d["verdictReason"] = (
    "Ran full 3h (90min mission + 90min ask). Mission grew 0->6671 chars, not 1.1.1, "
    "canarySeen=false but deliverable kept growing; generate-timeout=0; leak=[]; "
    "llama 1033191 kept; busy=0. Soak script verdict=PASS because isolationOk and "
    "mission gw bodies exist. Ask after complete never produced a body "
    "(23 client downs, gw 200 + replyLen=0). That is leftover abort-after-report, "
    "not the old 120s short-cap storm."
)
d["vsRetest2"] = {
    "retest2": {
        "missionId": "rdk-retest2-0032273",
        "missionPhase": "stopped ~21min; 20 junk chars 1.1.1...; generate-timeout storm",
        "askPhase": "not started",
        "verdict": "FAIL_ENGINEERING",
        "root": "120s short-generate cap on 256-token mission ticks",
    },
    "retest3": {
        "missionId": "rdk-retest3-39325",
        "missionPhase": "90min 6671 chars growing, onesJunk=false, generate-timeout=0, ticks replyLen<=1458",
        "askPhase": "full 90min; client down=23; gw 200 replyLen=0; not busy",
        "improved": "uncap worked: ticks >120s still write; no 1.1.1; no generate-timeout storm; ran full 3h",
        "stillBroken": "complete then ask still abort/empty (same family as earlier post-report abort)",
    },
}
d["note"] = (
    "retest3 after mission-tick uncap. old watch PASS not reused. "
    "no llama /health. no Windows-over-WiFi chat. no git commit. llama 1033191 kept."
)
p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
print("rdk report enriched", p)
print("verdict", d["verdict"], "elapsed", d["elapsedSec"])
