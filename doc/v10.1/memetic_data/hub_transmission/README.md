# hub_transmission/ — artifacts for `doc/v10.1/meme_hub_transmission.md`

Does structural proximity to high-hub words predict continued transmission,
controlling for exposure and history?  Offline CPU round, 2026-11-26.  No
production code, no `compile.bat`, no git, no network, no GPU.

| file | tool | content |
|---|---|---|
| `features_events.npz` | `memetic_hub_transmission.py` | 108,809 events: `S` (structure, 12) · `X` exposure (6) · `H` history (3) · `C` surface (14) · `cal` (11) · `cats` (45) · targets `y7/y30/y3`, `y_l24`, `y_loghalf` · masks `train`, dates |
| `features_panel.npz` | same | 6,131 item-days: `S` (all-title graph) and `S_tr` (train-title graph), `C/cal/P/F`, target `y_reapp` (douyin next-day persistence), `y_next_lv`, `dt` |
| `features_units.npz` | `memetic_hub_transmission_units.py` | task 4: LSA phrase embedding → 256 meme units, unit-level structure block, per-event unit sequence |
| `graph_stats.json` | `memetic_hub_transmission.py` | event graph = 31,481 nodes / 462,427 edges / 10,702 communities (bit-identical to the lifecycle word graph); panel graphs; tokeniser |
| `results.json` | `memetic_hub_transmission_eval.py` | AUC / ΔAUC with date-cluster bootstraps, cluster-robust coefficients, ablations, calibration, power |
| `results_units.json` | `memetic_hub_transmission_units.py` | the same endpoints with the unit-structure block |

Robustness included in 
esults.json: censoring-excluded test fold (644 events
in the last 7 days dropped), residualised structure block, hub-only / bridge-only
ablations, train-side permutation nulls (500 refits for E1, 300 for E1b;
p = 0.21 and p = 0.0033), per-genre strata, an L2 × 10 sweep on the panel and a
train-only-vocabulary graph variant.

Headline: the hub term is statistically zero on every target (−0.04 [−0.30,
+0.22] log-odds/SD on 7-day topic re-entry; −0.03 [−0.10, +0.04] on the 24 h
level).  The only surviving structure is **bridging position**: +0.0019 ΔAUC
[+0.0007, +0.0034] on all topics and +0.0073 [+0.0031, +0.0119] on first-time
topics, absent on the 2026 panel and at a 30-day horizon.  Read
`meme_hub_transmission.md` §0 and §5 for the verdict.

Reproduce (~11 min CPU total; Python 3.11 with jieba injected from
`runtime_store/venv_lve_cpu`):

```
python tools/memetic_hub_transmission.py          # ~3.5 min
python tools/memetic_hub_transmission_eval.py     # ~5 min
python tools/memetic_hub_transmission_units.py    # ~2.5 min
```

Deterministic, seed 20261126.  Smoke checks: event graph node/edge/community
counts above; `results.json.events.y7.n_test` = 41,559 with 586 positives;
`results.json.panel.persistence.n_test` = 735 with 70 positives.
