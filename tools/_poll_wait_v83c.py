import time
for i in range(50):
    t = open("/tmp/poll_v83c_out.log", encoding="utf-8", errors="ignore").read()
    if any(x in t for x in ("RUN_DONE", "FAIL_COMPILE", "STALE_BINARY")):
        print("HIT")
        print(t[-4000:])
        break
    lines = [ln for ln in t.strip().splitlines() if ln.strip()]
    print("p", i, lines[-1] if lines else "empty")
    time.sleep(60)
else:
    print("TIMEOUT")
    print(open("/tmp/poll_v83c_out.log", encoding="utf-8", errors="ignore").read()[-2000:])
