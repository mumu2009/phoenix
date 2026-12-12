import json
import sqlite3
from collections import Counter

db = r"E:\079\v6.0Alixander\phoenix\runtime_store\frontend_world_model.sqlite"
uri = "file:" + db.replace("\\", "/") + "?mode=ro&immutable=1"
con = sqlite3.connect(uri, uri=True, timeout=10)
cur = con.cursor()

rows = cur.execute(
    "select key,value from kv_store where namespace='session' and key like 'world:prediction:%'"
).fetchall()
print("prediction docs:", len(rows))
samples_hist = Counter()
last_scores = []
avg_scores = []
modalities = Counter()
contradiction_has_crossmodal = 0
n = 0
for key, val in rows:
    try:
        d = json.loads(val)
    except Exception:
        continue
    n += 1
    cal = d.get("calibration") or {}
    s = int(cal.get("samples") or 0)
    samples_hist[min(s, 10)] += 1
    if s > 0:
        last_scores.append(float(cal.get("lastAlignmentScore") or 0.0))
        avg_scores.append(float(cal.get("avgAlignmentScore") or 0.0))
    mods = [r.get("object") for r in (d.get("expectedNextState", {}).get("relations") or [])]
    for m in mods:
        modalities[m] += 1
    cons = d.get("contradictions") or []
    if any("cross-modal" in c for c in cons):
        contradiction_has_crossmodal += 1

print("parsed:", n)
print("samples histogram (0..10+):", dict(sorted(samples_hist.items())))
print("with samples>0:", len(last_scores), "of", n)
if last_scores:
    import statistics as st
    print("lastAlignmentScore: mean=%.4f median=%.4f min=%.4f max=%.4f stdev=%.4f" % (
        st.mean(last_scores), st.median(last_scores), min(last_scores), max(last_scores), st.pstdev(last_scores)))
    print("avgAlignmentScore: mean=%.4f median=%.4f min=%.4f max=%.4f" % (
        st.mean(avg_scores), st.median(avg_scores), min(avg_scores), max(avg_scores)))
    # distribution buckets
    buckets = Counter()
    for x in last_scores:
        buckets[round(min(1.0, max(0.0, x)) * 5) / 5] += 1
    print("last alignment buckets (0.2 steps):", dict(sorted(buckets.items())))
print("cross-modal contradiction docs:", contradiction_has_crossmodal)
print("relations object top:", modalities.most_common(10))

# media evidence count
med = Counter()
for (val,) in cur.execute("select value from kv_store where namespace='kvm' and key like 'world:evidence:%'"):
    try:
        d = json.loads(val)
    except Exception:
        continue
    med[d.get("modality", "?")] += 1
print("evidence modalities:", med.most_common())
con.close()
