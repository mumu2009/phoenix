# daily.dev drafts (2026-12-08)

The account token works (`/public/v1/profile` -> `mumu2009`, squad `Phoenix Project`), but
publishing through the API is **blocked by the plan**:

```
POST /public/v1/squads/<id>/posts
403 {"error":"forbidden","message":"Posting through the API needs a daily.dev for Startups plan on this squad: https://daily.dev/startups"}
```

Drafts are ready to paste in the daily.dev UI (Squad: **Phoenix Project**, handle `phoenixgareth`):

| file | direction | title |
|---|---|---|
| `01_engineering.md` | 实际工程 | Phoenix 10.1.0: image-search cold start 49s -> 1.7s, and what it took |
| `02_reliability.md` | 实际工程 | Our Windows supervisor died silently every 72 hours - here is the postmortem |
| `03_rsi.md` | RSI | RSI on a 2-hour-a-day rented GPU: the window protocol we ended up with |
| `04_research.md` | 研究 | How much data is enough? We spent a week finding out for an LLM-judge experiment |
| `05_memetics.md` | 模因论 | Minute-level memetics: content adds nothing, platform history dominates |

Notes:
- Each file has YAML front matter with a title and suggested tags; the body is markdown suitable for the composer.
- The API caps a written post at 20,000 characters; all drafts are well under it.
- To publish via API after the plan is enabled, keep the token in `E:\phx_data\.dailydev_token` (never commit it) and use the same endpoint with `{title, content}`.

Token location (outside the repo): `E:\phx_data\.dailydev_token`.
