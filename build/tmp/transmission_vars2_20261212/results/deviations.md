# Deviations and runtime log - transmission_vars2_20261212

Every entry is timestamped; nothing here changes payloads, prompts, sampling
(distribution), scoring, cell definitions or the analysis plan.

## D1 (2026-12-13T09:31, before the first experimental call) - lane configuration

The prereg (section 2) inherited the parent lane `-t 32 -np 20`, runner
concurrency 20.  A 40-call probe at that configuration achieved **11.89
calls/min** (p50 latency 94.4 s), 3.3x worse than the parent run's probe on the
same blob.  The host is co-tenanted: production llama-server PID 15268, another
session's MMLU evaluator on `:8199` (PID 37192), two more servers on `:8100` and
`:8101`, a python evaluator driver (PID 62836) and the IDE together keep both
sockets at 100% load, and 32 spinning decode threads lose the scheduler fight.

Three configuration probes (all logged under `probe/`):

| config | calls | conc | calls/min | p50 latency |
|---|---:|---:|---:|---:|
| t32 np20 c20 | 40 | 20 | 11.89 | 94.4 s |
| t12 np8 c8 | 16 | 8 | 24.49 | 21.2 s |
| **t16 np12 c12** | 24 | 12 | **30.41** | 25.9 s |
| t20 np16 c16 | 32 | 16 | 16.01 | 66.4 s |

**Change:** the run lane is `-t 16 -tb 16 -c 6144 -np 12`, runner concurrency 12.
Prompts, sampling distribution (`temperature` 0.7, `top_p` 0.95/0.90/1.00,
`repeat_penalty` 1.0/1.15), decode caps, payloads, cell definitions and the
analysis plan are unchanged.  This is a throughput/interference parameter, not a
design parameter; a 0.90 vs 1.00 top_p contrast is unaffected by lane threads.
No experimental call had been made when this was changed (the four probe runs
are instrument calibration and are not analysed as cells).

## D2 (2026-12-13T09:40) - throughput confound declared

Calls/min will drift with the co-tenant load.  The achieved rate per lane is
recorded in `progress.json` and the ledger timestamps; the document reports the
achieved N, not the planned N, and no cell is imputed.

## D3 (2026-12-13T09:47) - replicate counts trimmed to fit the clock, after 84 calls

Sustained throughput in the first 4.6 min of the `topo` tier was **15.3
calls/min** (mean latency 43.5 s at conc 12), not the 30.4/min of the probe: a
co-tenant llama-server on `:8101` (PID 48904, `-t 48 -np 32`) started during the
probe window and now saturates the box.  The prereg's 3,824-call grid would need
~4.2 h of wall clock and leave no analysis window.

Trimmed **before** the payload-type, cross-lingual and knob tiers made any call,
and before the star/tree arms made any call (only `conv` and `line` hop 1 had
run, 84 rows, and those cells keep their original R = 2):

| tier | prereg plan | run plan | change |
|---|---:|---:|---|
| `pt` (Qwen payload type) | 960 (R=3) | **640 (R=2)** | one fewer replicate chain per payload |
| `topo` star | 384 (R=2) | **192 (R=1)** | one replicate fold |
| `topo` tree | 240 (R=2) | **120 (R=1)** | one replicate fold |
| `topo` conv / line | 512 / 128 (R=2) | **unchanged** | already started |
| `xl`, `knob`, `s_pt`, `s_topo`, `s_knob` | unchanged | unchanged | |
| **total** | 3,824 | **3,192** | |

Cells remain small by design (8 payload clusters per cell); all payloads, prompts,
kinds, cells, contrasts and the analysis plan are unchanged.  The CI is a
payload-cluster bootstrap, so dropping a replicate fold widens the cell estimate
without invalidating the paired contrast; `pt` keeps R = 2, inside the
"2-3 replicate chains per cell" range in the brief.

## D4 (2026-12-13T09:49) - one reproducibility bug, caught before any scored row

`vs2_run.py` resolved the payload id for `pt`/`s_pt` twice (`entities|entities|p3`)
and crashed the first completed `pt` call before it was written; zero `pt` rows
were produced.  Fixed and re-validated (all 3,192 tasks resolve to a frozen
payload).  The `render` path also used `t["pick"]` on tasks that do not branch;
changed to `t.get("pick")`.  Both fixes predate every scored row of every cell
that is analysed.

## D5 (2026-12-13T11:02) - date scorer extended to English month names, all rows rescored

Discovered while the `xl` tier was running: the frozen 2026-12-05 date matcher
knows ISO, Chinese, slash and dot forms only.  The English arm writes the same
date as `May 12, 2026` / `August 9, 2026` / `12 May 2026`, so **preserved dates
were scored as lost** - 14 of the first 30 `en8` calls scored 3/4 with the date
missing while the raw text contains it.  Left unfixed, the cross-lingual contrast
would have been an artefact of the scorer, not a property of transmission.

**Fix:** `en_date_regex()` in `vs2_run.py` accepts the English month-name
renderings (full and 3-letter forms, either order, with or without a comma,
ordinal suffixes) in addition to the frozen patterns.  Every ledger row is
**rescored from its stored raw text** at analysis time with the final matcher
(`meta.rescored_rows` reports how many rows changed; raw texts are never
modified).  The matcher change is applied identically to every arm and every
tier; no cell, payload, prompt, sampling parameter or contrast was changed.
New calls made after this timestamp use the same matcher at call time.

## D6 (2026-12-13T12:16) - SmolLM2 server died mid-tier; s_topo / s_knob rerun

The SmolLM2 server on :8161 disappeared during s_topo (the stderr log ends mid-generation with no crash line; PID gone). 241 s_topo and 64 s_knob calls then failed with connection errors and were written as error rows (error non-empty). Error rows are excluded by the analysis loader and were never scored. The lane was relaunched with one model resident and a smaller lane (-np 8 -conc 8); s_topo (256/256) and s_knob (64/64) completed. The 15 valid s_topo rows written before the crash were reused by call_id (resume is by call_id), so no call is counted twice and no row is duplicated. Final SmolLM2 ledger: 640 valid rows, 305 error rows excluded.
