# propagation/ — artifacts for `doc/v10.1/memetic_propagation_v2.md`

Everything here is produced by the four additive tools below, from one
unauthenticated `git clone` of the Apache-2.0 ModelScope dataset
`zuiqingfeng6/data-factory` (HEAD `bbd5d0be37fce2bff9288a826f4680012aa07741`).
CPU only, no network at run time, no production code, no git commit.

| file | tool | content |
|---|---|---|
| `panel.parquet` | `memetic_propagation_extract.py` | 6,131 rows: one per (snapshot, board, item) |
| `items.parquet` | same | one row per (board, item): first/last/peak, first two steps |
| `panel_subday.parquet` | same | the 463 rows from same-day retry runs (the only sub-daily data) |
| `subday_pairs.parquet` | same | 399 intraday pairs: gap hours + log change over the gap |
| `extract_manifest.json` | same | per-file SHA-256, row counts, coverage, day gaps |
| `features_ep1.npz` / `features_ep2.npz` / `features_s2.npz` | `memetic_propagation_features.py` | frozen blocks C/K/T/G/P/F + targets + train mask + dates |
| `features_meta.json` | same | block dims, endpoint sizes, sub-day gaps, prereg hash |
| `results.json` | `memetic_propagation_eval.py` | R²/ρ/AUC with date- and item-cluster CIs, contrasts, α sweep |
| `gen_demo.json` | `memetic_propagation_gen.py` | 50-text scores, knob table with CIs, 5 edits, clipping check |
| `prereg.sha256` | `sha256` | frozen pre-registration hash `969068B5…504402` |

Reproduce (~90 s, after the clone into
`doc/v10.1/memetic_data/raw/modelscope_datafactory`):

```
python tools/memetic_propagation_extract.py
python tools/memetic_propagation_features.py
python tools/memetic_propagation_eval.py
python tools/memetic_propagation_gen.py
```

Environment used: `E:\Anaconda\python.exe` 3.13.5 (numpy 2.1.3, pandas 2.2.3,
pyarrow 19.0.0). Seed 20261125.

Headline: the rate is predictable (`R² 0.409`) from lifecycle history, **not**
from text (`ΔR² < 0`); content has a real but small rank signal (ρ `+0.105`) and
a real persistence signal (AUC `0.623`). Read `memetic_propagation_v2.md` §5 for
the verdict and §6 for what a 6 h forecast would need.
