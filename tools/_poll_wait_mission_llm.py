import time
for i in range(60):
    t = open("/tmp/wait_mission_llm_out.log", encoding="utf-8", errors="ignore").read()
    if any(x in t for x in ("RUN_DONE", "FAIL_COMPILE", "STALE_BINARY")):
        print("HIT")
        print(t[-4500:])
        break
    lines = [ln for ln in t.strip().splitlines() if ln.strip()]
    print("p", i, lines[-1] if lines else "empty", flush=True)
    time.sleep(60)
else:
    print("TIMEOUT")
    print(open("/tmp/wait_mission_llm_out.log", encoding="utf-8", errors="ignore").read()[-2500:])
