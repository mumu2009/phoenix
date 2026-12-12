# -*- coding: utf-8 -*-
"""Frozen prompt instruments for the judge parameter sweep (2026-12-12).

3 prompt languages x 3 rubrics = 9 user templates, plus 3 system-prompt levels
(none / literal / think) rendered in the prompt language.

All three rubrics present the SAME pair in both slot orders, so position is
identified for every rubric:
  letter  : which of A/B survives -> one token A or B
  score   : 0-100 confidence that A is more likely than B to survive
  yesno   : "is A more likely than B to survive?" -> yes (A) / no (B)

Do not edit after design.json is hashed.
"""

BOARD = {
    "weibo": {
        "zh": "微博热搜榜",
        "en": "Weibo hot-search board",
        "mixed": "微博热搜榜 / Weibo hot-search board",
    },
    "bili": {
        "zh": "B站热搜榜",
        "en": "Bilibili hot-search board",
        "mixed": "B站热搜榜 / Bilibili hot-search board",
    },
}

# ---------------------------------------------------------------- user prompts
# zh
ZH_LETTER = """下面给你两个{board}话题，A 和 B。

A: {a}
B: {b}

根据你对网络传播的了解判断：6 小时后，哪一个更可能仍然在{board}上？

只回答 A 或 B。
答案："""

ZH_SCORE = """下面给你两个{board}话题，A 和 B。

A: {a}
B: {b}

根据你对网络传播的了解判断：6 小时后，哪一个更可能仍然在{board}上？
请用 0 到 100 的整数表示 A 比 B 更可能在榜的把握（50 表示完全拿不准，100 表示一定是 A，
0 表示一定是 B）。只写一个数字，不要写百分号，不要解释。
答案："""

ZH_YESNO = """下面给你两个{board}话题，A 和 B。

A: {a}
B: {b}

6 小时后，A 比 B 更可能仍然在{board}上吗？
只回答“是”或“否”。
答案："""

# en
EN_LETTER = """You are given two topics from the {board}, labelled A and B.

A: {a}
B: {b}

Based on your knowledge of online diffusion, which one is more likely to still be on the {board} 6 hours from now?

Answer with only A or B.
Answer:"""

EN_SCORE = """You are given two topics from the {board}, labelled A and B.

A: {a}
B: {b}

Based on your knowledge of online diffusion, which one is more likely to still be on the {board} 6 hours from now?
Give an integer from 0 to 100 for your confidence that A is MORE likely than B to still be on the board
(50 = completely unsure, 100 = certainly A, 0 = certainly B). Write only the number, no percent sign, no explanation.
Answer:"""

EN_YESNO = """You are given two topics from the {board}, labelled A and B.

A: {a}
B: {b}

Is A more likely than B to still be on the {board} 6 hours from now?
Answer with only yes or no.
Answer:"""

# mixed (English frame + Chinese restatement, same content)
MX_LETTER = """Two topics from the {board}.

A: {a}
B: {b}

根据你对网络传播的了解判断 / Based on your knowledge of online diffusion:
6 小时后，哪一个更可能仍然在榜？ / which one is more likely to still be on the board 6 hours from now?

只回答 A 或 B。 / Answer with only A or B.
答案 / Answer:"""

MX_SCORE = """Two topics from the {board}.

A: {a}
B: {b}

根据你对网络传播的了解判断 / Based on your knowledge of online diffusion:
6 小时后，哪一个更可能仍然在榜？ / which one is more likely to still be on the board 6 hours from now?
请用 0 到 100 的整数表示 A 比 B 更可能在榜的把握 / give an integer 0-100 for your confidence that A is MORE likely than B
（50 表示完全拿不准 / 50 = completely unsure，100 表示一定是 A / 100 = certainly A，0 表示一定是 B / 0 = certainly B）。
只写一个数字，不要解释。 / Write only the number, no explanation.
答案 / Answer:"""

MX_YESNO = """Two topics from the {board}.

A: {a}
B: {b}

6 小时后，A 比 B 更可能仍然在榜吗？ / Is A more likely than B to still be on the board 6 hours from now?
只回答“是”或“否”。 / Answer with only yes or no.
答案 / Answer:"""

USER_TEMPLATES = {
    ("zh", "letter"): ZH_LETTER,
    ("zh", "score"): ZH_SCORE,
    ("zh", "yesno"): ZH_YESNO,
    ("en", "letter"): EN_LETTER,
    ("en", "score"): EN_SCORE,
    ("en", "yesno"): EN_YESNO,
    ("mixed", "letter"): MX_LETTER,
    ("mixed", "score"): MX_SCORE,
    ("mixed", "yesno"): MX_YESNO,
}

# ---------------------------------------------------------------- system prompts
# Localised so that system language never differs from prompt language.
SYSTEM = {
    "none": {"zh": None, "en": None, "mixed": None},
    "literal": {
        "zh": "照字面回答，保持简洁。不要解释，只输出要求的答案。",
        "en": "Be literal and terse. Do not explain. Output only the requested answer.",
        "mixed": "照字面回答，保持简洁 / Be literal and terse. 不要解释 / Do not explain. 只输出要求的答案 / Output only the requested answer.",
    },
    "think": {
        "zh": "先简短思考，然后只输出要求的最终答案。",
        "en": "Think briefly, then answer with only the requested final answer.",
        "mixed": "先简短思考，然后只输出要求的最终答案 / Think briefly, then answer with only the requested final answer.",
    },
}

# ---------------------------------------------------------------- parsing
import re

LETTER_RE = re.compile(r"(?<![A-Za-z])([ABab])(?![A-Za-z])")
NUM_RE = re.compile(r"(?<!\d)(\d{1,3})(?!\d)")
YES_RE = re.compile(r"(?<![A-Za-z])(yes|y|是|对|会|true)(?![A-Za-z])", re.I)
NO_RE = re.compile(r"(?<![A-Za-z])(no|n|否|不|不会|false)(?![A-Za-z])", re.I)
# CJK is never matched by [A-Za-z] lookarounds, so the CJK alternatives still work.


def parse_answer(text, rubric, slot_a_is_survivor):
    """Return (parsed, score_surv 0..100, parse_err).

    score_surv: 100 = judge says the survivor survives, 0 = says it does not.
    For letter/yesno this is 0/100.  For score the 0-100 A-over-B value is
    converted by slot position so 100 always means "survivor favoured".
    """
    raw = (text or "").strip()
    if not raw:
        return None, None, "empty"
    if rubric == "letter":
        tail = raw.split("答案")[-1] if "答案" in raw else raw
        if "答案 / Answer" in raw:
            tail = raw.split("答案 / Answer")[-1]
        if "Answer:" in raw:
            tail = raw.split("Answer:")[-1]
        ms = LETTER_RE.findall(tail)
        if not ms and "\n" in raw:
            ms = LETTER_RE.findall(raw)
        if not ms:
            return None, None, "no_letter"
        ch = ms[-1].upper()
        surv_slot = "A" if slot_a_is_survivor else "B"
        return ch, (100.0 if ch == surv_slot else 0.0), ""
    if rubric == "score":
        tail = raw
        for marker in ("答案 / Answer:", "答案：", "答案:", "Answer:"):
            if marker in raw:
                tail = raw.split(marker)[-1]
                break
        vals = [int(x) for x in NUM_RE.findall(tail) if 0 <= int(x) <= 100]
        if not vals:
            vals = [int(x) for x in NUM_RE.findall(raw) if 0 <= int(x) <= 100]
        if not vals:
            return None, None, "no_number"
        s = float(vals[-1])
        return s, (s if slot_a_is_survivor else 100.0 - s), ""
    # yesno: the question is always "is A more likely than B?", so yes -> A and
    # no -> B, independent of which slot happens to hold the survivor.
    tail = raw
    for marker in ("答案 / Answer:", "答案：", "答案:", "Answer:"):
        if marker in raw:
            tail = raw.split(marker)[-1]
            break
    m_yes = YES_RE.search(tail)
    m_no = NO_RE.search(tail)
    # use whichever marker occurs last (the final answer)
    if m_yes and (not m_no or m_yes.end() > m_no.end()):
        choice = "A"
    elif m_no:
        choice = "B"
    else:
        return None, None, "no_yesno"
    surv_slot = "A" if slot_a_is_survivor else "B"
    return choice, (100.0 if choice == surv_slot else 0.0), ""


def choose_a_from(parsed, rubric):
    """1.0 = chose slot A, 0.0 = chose slot B, 0.5 = score tie, None = unparsed."""
    if parsed is None:
        return None
    if rubric == "score":
        try:
            v = float(parsed)
        except (TypeError, ValueError):
            return None
        if v > 50:
            return 1.0
        if v < 50:
            return 0.0
        return 0.5
    return 1.0 if str(parsed).upper() == "A" else 0.0


def render(language, rubric, board, a, b):
    return USER_TEMPLATES[(language, rubric)].format(
        board=BOARD[board][language], a=a, b=b)


def system_for(level, language):
    return SYSTEM[level][language]


def templates_sha256():
    import hashlib
    import json
    blob = json.dumps({"user": {f"{k[0]}|{k[1]}": v for k, v in USER_TEMPLATES.items()},
                       "system": SYSTEM, "board": BOARD},
                      sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()
