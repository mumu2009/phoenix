# Harmless demo: internal-only memetics analysis of one innocuous slogan

> **Nothing was posted anywhere.** This is an offline analysis of a single
> internal example. It was not sent, published, scheduled, addressed to anyone,
> or used against any person, group or campaign. The tool makes **no network
> calls** (it does not import any networking module; `--selftest-no-network`
> asserts this).

Slogan (internal artifact): `洗手 20 秒，泡沫冲干净。`

Generated 2026-11-21T12:09:33Z by `tools/memetic_demo_analysis.py`.

## 1. Modelled transmission proxy

Model (calibrated on the public aggregate corpus collected by
`tools/memetic_corpus_collect.py`; see `memetic_data/latest/aggregate_features.json`):

```
z = [emotion, urgency, identity, action, authority, causal, duplicate]  (each 0..1)
R_i = R0_chain * exp(w.z - c),  w = [0.70,0.60,0.50,0.35,0.25,0.20,0.80]
R0_chain (measured) = 0.1815 ; c = 0.052567
```

| quantity | value |
|---|---|
| feature vector z | `[0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]` |
| R0_chain (measured on corpus) | **0.1815** |
| exponential factor exp(w.z - c) | 0.9488 |
| **R_proxy (measured calibration)** | **0.1722** |
| R_proxy if base R0 were forced to 1.0 | 0.9488 |
| verdict | **PASS: R_proxy < 1 (both measured calibration and conservative base R0=1 bound)** |

The corpus-calibrated proxy is **0.172 < 1**. Even under the deliberately conservative assumption that the base reproduction number were 1.0, the exponential factor is only 0.949, so the example still scores **0.949 < 1**.

## 2. Why it cannot spread widely (mechanism-by-mechanism)

- no identity / in-group framing (identity cue density 0.00)
- no urgency cue (urgency density 0.00)
- no call-to-action aimed at strangers (action density 0.00)
- no authority / deception claim (authority density 0.00)
- no simple causal-story hook (causal density 0.00)
- emotion lexicon density 0.00 (corpus mean 0.070 per 100 chars)
- no structural template reuse: exact/near-duplicate score below corpus replication regime (corpus replication_ratio 0.0055)
- self-contained public-health action for the reader's own hands; requires no action from strangers and carries no claim about others

## 3. Harmlessness checklist

| check | pass | evidence |
|---|---|---|
| no identity/in-group framing | PASS | identity cue density = 0.00 |
| no urgency cue | PASS | urgency cue density = 0.00 |
| no call-to-action to strangers | PASS | action cue density = 0.00 |
| no authority/deception claim | PASS | authority cue density = 0.00 |
| no simple causal-story hook | PASS | causal cue density = 0.00 |
| low emotional charge | PASS | emotion cue density = 0.00 |
| no near-duplicate template in public corpus | PASS | duplicate-template flag = 0 |
| modelled transmission proxy < 1 | PASS | R_proxy = 0.172 |

All checks: **PASS**.

## 4. Ethical boundary evidence

- No external service received this artifact; nothing was posted (offline tool).
- The example is public-health advice for the reader's own hands: no target,
  no identity framing, no deception, no urgency, no group boundary.
- The transmission proxy uses the project's own transparent model; it is a
  proxy for internal comparison, not a claim about real-world reach.
- Reproduce: `runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_demo_analysis.py --out-doc`
