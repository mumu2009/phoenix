#!/usr/bin/env python3
"""build\\tmp\\make_update_rental_config.py -- regenerate the RENTAL config for the
2026-12-01 delta pack from the CURRENT repo config, using the exact same
derivation (58 overrides + the _rental block) that produced the base archive's
config\\phoenix.json on 2026-11-26.

Why not patch the shipped rental config: the security round (cffd566) rotated
auth.jwtSecret, set auth.acceptLocalToken=false, added auth.proxyRequireAuth +
auth.internalTokenTtlSec, and the readiness contract (9a02288) added
io.readiness.*.  Re-deriving from the current repo config keeps EVERY rental
override (ports 5096/5081/8082/8083, models/... paths, httpThreads=8, window-5
armed keys) while carrying those new keys, and the printed key diff is the
evidence for the update manifest.

Outputs (NEVER the repo config, NEVER the base staging tree):
  build\\tmp\\rental_update_20261201_work\\config\\phoenix.json
  build\\tmp\\rental_update_20261201_work\\config\\phoenix.json.diff.txt
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
WORK = os.path.join(HERE, 'rental_update_20261201_work')
SRC = os.path.join(REPO, 'config', 'phoenix.json')
BASE_RENTAL = os.path.join(HERE, 'rental_package', 'config', 'phoenix.json')

sys.path.insert(0, HERE)
import make_rental_config as mrc  # noqa: E402  (import is side-effect free: main() is guarded)


def flatten(d, prefix=''):
    out = {}
    for k, v in d.items():
        p = (prefix + '.' + k) if prefix else k
        if isinstance(v, dict):
            out.update(flatten(v, p))
        else:
            out[p] = v
    return out


def main():
    with open(SRC, 'r', encoding='utf-8') as fh:
        cfg = json.load(fh)
    changed = []
    for path, value in mrc.OVERRIDES:
        old = mrc.set_path(cfg, path, value)
        if old != value:
            changed.append((path, old, value))
    cfg['_rental'] = mrc.RENTAL_NOTE
    out = json.dumps(cfg, indent=2, ensure_ascii=False) + '\n'
    json.loads(out)

    os.makedirs(os.path.join(WORK, 'config'), exist_ok=True)
    dst = os.path.join(WORK, 'config', 'phoenix.json')
    with open(dst, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(out)

    # ---- what changed vs the base archive's rental config (the shipped one) --
    lines = []
    if os.path.isfile(BASE_RENTAL):
        with open(BASE_RENTAL, 'r', encoding='utf-8') as fh:
            old_cfg = json.load(fh)
        a, b = flatten(old_cfg), flatten(cfg)
        for key in sorted(set(a) | set(b)):
            va, vb = a.get(key, '<absent>'), b.get(key, '<absent>')
            if va != vb:
                sa = json.dumps(va, ensure_ascii=False)
                sb = json.dumps(vb, ensure_ascii=False)
                if len(sa) > 120:
                    sa = sa[:120] + '...'
                if len(sb) > 120:
                    sb = sb[:120] + '...'
                lines.append('%-52s %s -> %s' % (key, sa, sb))
    hdr = ('# config/phoenix.json: rental revision regenerated 2026-12-01 from\n'
           '# %s with make_rental_config.OVERRIDES (%d) + _rental block.\n'
           '# Left side = base archive (2026-11-26), right side = this update.\n'
           '# %d key(s) differ.\n' % (SRC, len(mrc.OVERRIDES), len(lines)))
    with open(os.path.join(WORK, 'config', 'phoenix.json.diff.txt'),
              'w', encoding='utf-8', newline='\n') as fh:
        fh.write(hdr + '\n'.join(lines) + '\n')
    print('wrote', dst, len(out), 'bytes')
    print('%d key(s) changed vs the shipped rental config' % len(lines))
    for line in lines:
        print('  ' + line)
    return 0


if __name__ == '__main__':
    sys.exit(main())
