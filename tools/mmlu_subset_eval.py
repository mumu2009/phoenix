"""MMLU subset eval against an OpenAI-compatible endpoint (the llama-server's
/v1).  Baseline harness for the v10.1 large-scale testing: sample N
questions (deterministic seed), ask the model with the 4 choices, grade by
the letter.  Prints per-subject and total accuracy.  Non-destructive."""
import argparse
import random
import re

import pandas as pd
from openai import OpenAI

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="build/tmp/mmlu.csv")
    ap.add_argument("--n", type=int, default=60)
    ap.add_argument("--seed", type=int, default=20261108)
    ap.add_argument("--base-url", default="http://127.0.0.1:8082/v1")
    ap.add_argument("--model", default="deepseek-v4.1-flash-1214")
    args = ap.parse_args()

    df = pd.read_csv(args.csv)
    rng = random.Random(args.seed)
    sample = df.sample(n=min(args.n, len(df)), random_state=args.seed)
    client = OpenAI(base_url=args.base_url, api_key="local-probe")

    correct = 0
    total = 0
    by_subject = {}
    for _, row in sample.iterrows():
        question = (
            f"Question: {row['Question']}\nA. {row['A']}\nB. {row['B']}\n"
            f"C. {row['C']}\nD. {row['D']}\n"
            "Answer with exactly one letter (A, B, C or D)."
        )
        try:
            r = client.chat.completions.create(
                model=args.model,
                messages=[{"role": "user", "content": question}],
                max_tokens=1024,
                temperature=0,
            )
            ans = (r.choices[0].message.content or "").strip()
        except Exception as e:
            print(f"ERR {e}")
            continue
        letters = re.findall(r"[A-Da-d]", ans)
        letter = letters[-1].upper() if letters else ""
        gold = str(row["Answer"]).strip().upper()
        subj = str(row["Subject"])
        ok = letter == gold
        by_subject.setdefault(subj, [0, 0])
        by_subject[subj][1] += 1
        if ok:
            by_subject[subj][0] += 1
            correct += 1
        total += 1

    print(f"baseline mmlu subset: {correct}/{total} = "
          f"{correct / max(1, total):.4f}")
    for subj, (c, t) in sorted(by_subject.items()):
        print(f"  {subj}: {c}/{t} = {c / max(1, t):.3f}")

if __name__ == "__main__":
    main()
