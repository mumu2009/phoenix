"""Flame graph export for the Phoenix long-run logs.

Usage:
  python tools/flamegraph.py [--gateway build/tmp/live_gateway_full.log] [--out build/tmp/flamegraph.svg]

The gateway does not ship a sampling profiler; it logs the cost of each
mission-deliberate stage (gnnQueryMs/gnnMs and the stage transitions) and each
plugin offer.  This script aggregates those measurements into a flame-graph
SVG (width = accumulated milliseconds, one row per stage class), which is the
practical "where does the time go" view for this pipeline.

The output is deterministic: same log -> same SVG.  No network, no deps.
"""
import argparse
import html
import re
from collections import defaultdict

STAGE_RE = re.compile(r"\[mission-deliberate\]\s*(.*)")
MS_RE = re.compile(r"([A-Za-z_]+Ms)=(\d+)")
STAGE_RE2 = re.compile(r"stage=([a-z\-]+)")


def parse(path):
    """Return {label: total_ms} plus a hit count per label."""
    totals = defaultdict(float)
    counts = defaultdict(int)
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if "[mission-deliberate]" not in line:
                    continue
                body = line.split("[mission-deliberate]", 1)[1]
                for name, value in MS_RE.findall(body):
                    totals[name] += float(value)
                    counts[name] += 1
                for name in STAGE_RE2.findall(body):
                    counts["stage:" + name] += 1
                if "plugin-offer" in body:
                    # the plugin offer line carries reply=<chars>
                    counts["plugin-offer"] += 1
                    m = re.search(r"reply=(\d+)", body)
                    if m:
                        totals["pluginReplyChars"] += float(m.group(1))
                if "file-edit" in body:
                    counts["file-edit"] += 1
    except FileNotFoundError:
        raise SystemExit("log not found: %s" % path)
    return totals, counts


def svg(totals, counts, width=1200, row=26):
    """Render one bar per metric; width proportional to total ms."""
    items = sorted(totals.items(), key=lambda kv: -kv[1])
    items = [(k, v) for k, v in items if v > 0]
    if not items:
        # fall back to counts so an empty-timing log still renders something
        items = [(k, float(v)) for k, v in
                 sorted(counts.items(), key=lambda kv: -kv[1]) if v > 0][:24]
    peak = max(v for _, v in items) or 1.0
    height = row * (len(items) + 2)
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d">'
        % (width, height),
        '<style>text{font:12px monospace}</style>',
        '<rect width="100%" height="100%" fill="#1e1e1e"/>',
        '<text x="8" y="18" fill="#eee">Phoenix flame graph (mission-deliberate stages, accumulated ms)</text>',
    ]
    for i, (label, value) in enumerate(items):
        y = 30 + i * row
        w = max(2.0, (value / peak) * (width - 220))
        out.append('<rect x="170" y="%d" width="%.1f" height="%d" fill="#ff7f2a" opacity="0.85"/>'
                   % (y, w, row - 4))
        out.append('<text x="8" y="%d" fill="#ccc">%s</text>' % (y + 15, html.escape(label)))
        out.append('<text x="%.1f" y="%d" fill="#fff">%s</text>'
                   % (176 + w + 4, y + 15, html.escape("%.0f" % value)))
    out.append("</svg>")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gateway", default="runtime_store/long_run/gateway.log")
    ap.add_argument("--out", default="build/tmp/flamegraph.svg")
    args = ap.parse_args()
    totals, counts = parse(args.gateway)
    doc = svg(totals, counts)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(doc)
    print("flame graph ->", args.out)
    for k, v in sorted(totals.items(), key=lambda kv: -kv[1])[:12]:
        print("  %-22s %10.0f ms  hits=%d" % (k, v, counts.get(k, 0)))
    for k, v in sorted(counts.items(), key=lambda kv: -kv[1])[:12]:
        if k.startswith("stage:") or k in ("plugin-offer", "file-edit"):
            print("  %-22s hits=%d" % (k, v))


if __name__ == "__main__":
    main()
