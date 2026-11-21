#!/usr/bin/env python3
import json, time, urllib.request
B="http://127.0.0.1:5080"

def post(path, obj, timeout=60):
    req=urllib.request.Request(B+path,data=json.dumps(obj).encode(),headers={"Content-Type":"application/json"},method="POST")
    with urllib.request.urlopen(req,timeout=timeout) as r: return json.load(r)
def get(path, timeout=30):
    with urllib.request.urlopen(B+path,timeout=timeout) as r: return json.load(r)

post("/api/mission/assign",{"goal":"Write two short paragraphs about context windows.","enabled":True,"deadlineSec":600,"ctxSize":4096,"contextPack":"summary","includeGnnSummary":False})
post("/api/cognition/autonomy/loop",{"action":"start","intervalSec":20,"maxStepsPerTick":1})
print("started")
for i in range(6):
    time.sleep(60)
    ms=get("/api/mission/status")
    m=((ms.get("result") or {}).get("stats") or {}).get("mission") or {}
    d=m.get("deliverable") or ""
    print(f"t={(i+1)*60}s len={len(d)}")
    if len(d)>50:
        print("OK", d[:300].replace("\n"," | "))
        break
try: post("/api/cognition/autonomy/loop",{"action":"stop"}, timeout=30)
except Exception as e: print("stop",e)
print("END")
