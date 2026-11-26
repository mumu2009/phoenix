# W5 / I12 capability bench

Built 2026-11-26T05:31:01.821002+00:00 from local files only, CPU only. **No production touch,
no `compile.bat`, no git commit.**

- Pre-registration: `../capability_bench_prereg.md`
- Pre-registration sha256: `7519fd4c306f78eb6595dd2887b9eb9aa6b99706f653323417cae901dbe11d2c`
- Master split seed: `20261126`
- Total: **2000** items = 600 text + 600 image + 400 audio + 400 video
- Split: **1000 dev / 1000 test** (test frozen)
- Media bytes: **205,524,718**; bench size before manifest: **213,095,457** (cap 1 GiB)

## Files

| file | contents |
|---|---|
| `items/text_qa.jsonl` | 600 text QA items |
| `items/image.jsonl` | 600 image items (top-1 + caption) |
| `items/audio.jsonl` | 400 audio items (command/music/noise + WORD) |
| `items/video.jsonl` | 400 video items (action + optional temporal) |
| `items/all.jsonl` | 2,000 items in one file |
| `labels.csv` | id/modality/stratum/split/gold/source |
| `splits/dev_ids.txt`, `splits/test_ids.txt` | frozen id lists |
| `manifest.json` | counts, hashes, self-test, MDE, leakage summary |
| `provenance/provenance.json` | dataset/licence/attribution record |
| `provenance/exclusions.json` | exact train/held-out/eval paths excluded |
| `provenance/power_table.json` | MDE table at N=2000/1000/600/400 |
| `tools/build_items.py` | deterministic builder |
| `tools/verify_bench.py` | independent verifier |

## Item counts per stratum

| stratum | n |
|---|---:|
| `audio_command` | 200 |
| `audio_music` | 100 |
| `audio_noise` | 100 |
| `image_tiny_val` | 600 |
| `text_comparison` | 150 |
| `text_domain` | 150 |
| `text_first_author` | 150 |
| `text_year` | 150 |
| `video_hmdb_unselected` | 400 |

## How to evaluate an arm

For each item, run `prompt`, then apply `checker` to the response with the declared
`match`/`flags`. A pass is 1, otherwise 0. Secondary tasks (`secondary_tasks`) are
reported separately. Use the test split only for the gate; dev is for loader/checker
debugging. Report Wilson 95% CIs per stratum and the Newcombe difference interval
between arms. The headline MDE is **6.2645 pp** at N=2,000,
worst case p=0.5.

## Licences / attribution

**Non-commercial research use only** because FSC is **CC BY-NC 4.0**. See
`provenance/provenance.json` for Tiny-ImageNet (ImageNet terms), MUSAN (CC BY 4.0 /
per-file CC), HMDB51 (research use; no explicit mirror licence), and the text metadata.
FSC attribution: Lugosch, Ravanelli, Ignoto, Tomar, Bengio, arXiv:1904.03670.
MUSAN: Snyder, Chen, Povey, arXiv:1510.08484. HMDB51: Kuehne et al., ICCV 2011.
Tiny-ImageNet: Deng et al., CVPR 2009 / Stanford CS231N.

## Rental bundle

`rental_bundle_manifest.md` G2 expects `runtime_store/eval/w5/`; this assembly is under
`doc/v10.1/capability_bench/` per the W5 task. Copy or point the generator at this path
when closing G2. The bench is well under the 1 GiB part-A allowance.
