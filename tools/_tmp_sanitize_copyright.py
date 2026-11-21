# _tmp_sanitize_copyright.py -- strip the "079 Project" copyright/license
# header lines from every tracked file (project has a top-level LICENSE).
# Byte-level, CRLF-safe. Idempotent.
import re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Order matters: full GPL block first, then single-line variants.
RULES = [
    # full GPL block ending with " */"  ->  close the comment after the
    # one-line description: "/* desc\n */"
    (re.compile(
        rb'\r?\n   Copyright \(C\) 2026 079 Project\r?\n\r?\n'
        rb'   This file is part of 079 Project\.\r?\n\r?\n'
        rb'   079 Project is free software:[\s\S]*?'
        rb'   along with 079 Project\.  If not, see '
        rb'<http://www\.gnu\.org/licenses/>\. \*/\r?\n'),
     b' */\n'),
    # full GPL block, comment continues afterwards -> drop block, keep the
    # following comment lines intact
    (re.compile(
        rb'\r?\n   Copyright \(C\) 2026 079 Project\r?\n\r?\n'
        rb'   This file is part of 079 Project\.\r?\n\r?\n'
        rb'   079 Project is free software:[\s\S]*?'
        rb'   along with 079 Project\.  If not, see '
        rb'<http://www\.gnu\.org/licenses/>\.\r?\n'),
     b'\n'),
    # single-line block-comment ending: "/* desc\n   Copyright ... */"
    (re.compile(
        rb'\r?\n   Copyright \(C\) 2026 079 Project \*/\r?\n'),
     b' */\n'),
    # batch REM line
    (re.compile(rb'REM Copyright \(C\) 2026 079 Project\r?\n'), b''),
    # standalone line anywhere
    (re.compile(rb'[ \t]*Copyright \(C\) 2026 079 Project\r?\n'), b''),
    # inline fragment with trailing period
    (re.compile(rb'  Copyright \(C\) 2026 079 Project\.'), b''),
    # GPL block WITHOUT a copyright line; blank lines may carry trailing
    # spaces; block may be truncated after "any later version."
    (re.compile(
        rb'\r?\n   This file is part of 079 Project\.[ \t]*\r?\n'
        rb'[ \t]*\r?\n'
        rb'   079 Project is free software:[\s\S]*?'
        rb'(?:licenses/>\.|any later version\.)'
        rb'( \*/)?[ \t]*\r?\n'),
     None),  # handled in sanitize() via match function
    # GPL block WITH copyright line; same leniency
    (re.compile(
        rb'\r?\n   Copyright \(C\) 2026 079 Project[ \t]*\r?\n'
        rb'[ \t]*\r?\n'
        rb'   This file is part of 079 Project\.[ \t]*\r?\n'
        rb'[ \t]*\r?\n'
        rb'   079 Project is free software:[\s\S]*?'
        rb'(?:licenses/>\.|any later version\.)'
        rb'( \*/)?[ \t]*\r?\n'),
     None),
    # leftover tail of a GPL block whose head was removed in pieces
    (re.compile(
        rb'\r?\n   079 Project is distributed[\s\S]*?'
        rb'licenses/>\.( \*/)?[ \t]*\r?\n'),
     None),
    # "for 079 Project" inside a one-line description comment
    (re.compile(rb' for 079 Project'), b''),
    # docstring author line
    (re.compile(rb'Author: 079 Project\r?\n'), b''),
]

def sanitize(data: bytes) -> bytes:
    for pat, rep in RULES:
        if rep is None:
            # GPL block rules: keep the comment closed iff the block
            # itself carried the closing " */".
            data = pat.sub(
                lambda m: b' */\n' if m.group(1) else b'', data)
        else:
            data = pat.sub(rep, data)
    return data

def main():
    out = subprocess.run(
        ["git", "grep", "-l", "-F", "079 Project"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    files = [ln.strip() for ln in out.stdout.splitlines() if ln.strip()]
    changed = 0
    leftovers = []
    for rel in files:
        p = ROOT / rel
        data = p.read_bytes()
        new = sanitize(data)
        if new != data:
            p.write_bytes(new)
            changed += 1
        if b"079 Project" in new:
            leftovers.append(rel)
    print(f"scanned={len(files)} changed={changed} leftover={len(leftovers)}")
    for rel in leftovers:
        print("LEFTOVER:", rel)
    return 1 if leftovers else 0

if __name__ == "__main__":
    sys.exit(main())
