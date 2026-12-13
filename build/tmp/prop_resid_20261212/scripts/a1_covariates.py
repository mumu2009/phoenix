"""a1_covariates.py -- topic-static residual covariates not in the frozen content table.

The frozen 70-column content table (p2c_content / p13b) already carries length,
digit/punct/CJK counts, the 14 cue-lexicon columns, the 7 label-word flags and the
fastText PCA-32 embedding.  This script adds the covariates the residual audit asks
for that are NOT there:

  * token count        -- jieba cut, whitespace/content tokens
  * digit density      -- n_digits / max(1, n_chars)      (a RATE, not a count)
  * punct density      -- n_punct  / max(1, n_chars)
  * emoji count        -- explicit unicode ranges (no `emoji` package installed)
  * named-entity count -- jieba.posseg proper-noun tags (nr/ns/nt/nz) + latin runs
  * hashtag count      -- '#' / '＃'
  * mention count      -- '@' / '＠'

Everything is deterministic and dictionary based: no model call, no network.

Output: <root>/results/topic_cov.parquet  (one row per topic string)
        <root>/results/topic_cov_stats.json
"""
import os, json, time, re, sys
import numpy as np
import pandas as pd

ROOT = r"E:\079\v6.0Alixander\phoenix\build\tmp\prop_accel_20261209"
OUT = r"E:\079\v6.0Alixander\phoenix\build\tmp\prop_resid_20261212"

EMOJI = re.compile(
    "[" "\U0001F000-\U0001FAFF" "\U00002600-\U000027BF" "\U00002190-\U000021FF"
    "\U00002B00-\U00002BFF" "\U0000FE0F" "\U0000200D" "\U00002300-\U000023FF"
    "\U0001F1E6-\U0001F1FF" "]")
LATIN = re.compile(r"[A-Za-z][A-Za-z0-9\.\-\+]{1,}")
HASH = re.compile(r"[#\uFF03]")
MENTION = re.compile(r"[@\uFF00]")
ENT_TAGS = {"nr", "ns", "nt", "nz"}


def words_of_interest():
    w = set()
    for b in ("weibo", "bili", "lzy"):
        for nm in (f"panel_{b}_ext.parquet", f"reentry_{b}_ext.parquet"):
            p = os.path.join(ROOT, "panel", nm)
            if os.path.exists(p):
                w |= set(pd.read_parquet(p, columns=["word"])["word"].unique())
    return sorted(w)


def main():
    t0 = time.time()
    import jieba
    import jieba.posseg as pseg
    jieba.setLogLevel(60)

    words = words_of_interest()
    content = pd.read_parquet(os.path.join(ROOT, "panel", "topic_content_expanded.parquet"),
                              columns=["word", "n_chars", "n_digits", "n_punct", "n_cjk"])
    content = content.drop_duplicates("word").set_index("word")
    print(f"{len(words)} topics | content rows {len(content)}", flush=True)

    # tokenise once; posseg is the slow path so it is the only pass over the strings
    n_tok = np.zeros(len(words), np.int32)
    n_tok_content = np.zeros(len(words), np.int32)
    n_ent = np.zeros(len(words), np.int32)
    for i, w in enumerate(words):
        toks = [t for t in jieba.cut(w) if t.strip()]
        n_tok[i] = len(toks)
        n_tok_content[i] = sum(1 for t in toks if not re.fullmatch(r"[\W_]+", t))
        e = 0
        for _, flag in pseg.cut(w):
            if flag in ENT_TAGS:
                e += 1
        e += len(LATIN.findall(w))
        n_ent[i] = e
        if (i + 1) % 20000 == 0:
            print(f"  posseg {i+1}/{len(words)} {time.time()-t0:.0f}s", flush=True)

    df = pd.DataFrame({"word": words, "n_tok": n_tok, "n_tok_content": n_tok_content,
                       "n_ent": n_ent})
    df["n_emoji"] = [len(EMOJI.findall(w)) for w in words]
    df["n_hashtag"] = [len(HASH.findall(w)) for w in words]
    df["n_mention"] = [len(MENTION.findall(w)) for w in words]
    df = df.set_index("word").join(content, how="left")
    nch = np.clip(df["n_chars"].to_numpy(dtype=float), 1, None)
    df["digit_density"] = np.where(np.isfinite(df["n_digits"].to_numpy(dtype=float)),
                                   df["n_digits"].to_numpy(dtype=float) / nch, np.nan)
    df["punct_density"] = np.where(np.isfinite(df["n_punct"].to_numpy(dtype=float)),
                                   df["n_punct"].to_numpy(dtype=float) / nch, np.nan)
    for c in ("n_tok", "n_ent", "n_emoji", "n_hashtag", "n_mention"):
        df["log1p_" + c] = np.log1p(df[c].astype(float))
    df = df.reset_index()
    p = os.path.join(OUT, "results", "topic_cov.parquet")
    df.to_parquet(p, index=False)
    stats = {"n_topics": len(df), "secs": round(time.time() - t0, 1), "parquet": p,
             "coverage_content": float(df["n_chars"].notna().mean()),
             "mean": {c: float(np.nanmean(df[c])) for c in
                      ("n_tok", "n_ent", "n_emoji", "n_hashtag", "n_mention",
                       "digit_density", "punct_density")},
             "frac_positive": {c: float(np.nanmean(df[c] > 0)) for c in
                               ("n_emoji", "n_hashtag", "n_mention", "n_ent")}}
    with open(os.path.join(OUT, "logs", "a1_covariates.json"), "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=1)
    print(json.dumps(stats, indent=1), flush=True)


if __name__ == "__main__":
    main()
