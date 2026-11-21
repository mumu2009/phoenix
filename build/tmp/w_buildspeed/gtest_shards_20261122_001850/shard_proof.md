# GTest sharding equivalence proof

- executable: `E:\079\v6.0Alixander\phoenix\build\tmp\w_buildspeed\gtest.parallel.exe`
- filter: `*Autonomy*:*Mission*:*Study*:*Population*:*Summon*:*Memetic*:*TinyExpert*:*Expert*`
- shards: 8 (mode: native-env)

| run | wall (s) | suites | tests | exit |
|---|---|---|---|---|
| serial | 19.92 | 38 | 271 | 0 |
| parallel | 7.12 | 38 | 271 | max 0 / 0 nonzero |

- identical suite set: **True**
- identical test-name set: **True** (missing 0, extra 0)
- identical per-test PASS/FAIL/SKIP status: **True** (0 mismatches)
- duplicate tests across shards: 0
- exit semantics identical: **True** (serial exit 0, 0 nonzero shard(s))
- speedup: **2.8x**

**equivalent: True**
