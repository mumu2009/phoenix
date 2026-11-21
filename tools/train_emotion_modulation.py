"""Train the v10.1 emotion modulation matrix W (8x8).

The corpus is self-developed: anchor (appraisal -> reference VAD) pairs.
The input X row = padToTensor(fromFineAppraisal(B,H,N,C,U,O)) flattened;
the target Y row = padToTensor(V_ref, A_ref, D_ref) flattened.
W = least squares argmin ||X W - Y|| (numpy, no torch needed).

The anchors encode the distinctions the fixed formulas miss (the alarm vs
the urgency distinction from the literature: same valence, different
arousal/dominance), plus the four quadrants.  More anchors can be added by
editing ANCHORS; the output matrix is deterministic given the anchors.
"""

import json
import math

import numpy as np

# (B, H, N, C, U, O, V_ref, A_ref, D_ref)
ANCHORS = [
    # the four quadrants of benefit/harm
    (0.9, 0.1, 0.0, 0.9, 0.0, 0.0, 0.80, 0.50, 0.70),   # strong gain
    (0.6, 0.1, 0.1, 0.7, 0.0, 0.0, 0.55, 0.30, 0.45),   # mild gain
    (0.1, 0.9, 0.0, 0.1, 0.0, 0.0, -0.80, 0.40, -0.70), # strong loss
    (0.1, 0.6, 0.0, 0.3, 0.0, 0.0, -0.55, 0.20, -0.40), # mild loss
    # the alarm / urgency distinction the VAD lexicon cannot make
    (0.2, 0.9, 0.0, 0.2, 0.2, 0.0, -0.75, 0.95, -0.80), # alarm
    (0.6, 0.4, 0.0, 0.6, 0.2, 0.0, -0.20, 0.85, 0.10),  # urgency
    (0.5, 0.5, 0.0, 0.5, 0.1, 0.0, -0.10, 0.55, 0.00),  # conflict
    # the novelty / curiosity corners
    (0.5, 0.1, 0.9, 0.6, 0.1, 0.0, 0.35, 0.75, 0.20),   # curious novelty
    (0.4, 0.2, 0.8, 0.5, 0.4, 0.0, 0.10, 0.90, -0.10),  # startled surprise
    # the other-agency (blame) corners
    (0.3, 0.8, 0.0, 0.5, 0.0, 0.9, -0.70, 0.70, -0.55), # blamed loss -> anger
    (0.7, 0.2, 0.0, 0.5, 0.0, 0.0, 0.45, 0.20, 0.50),   # own gain -> trust
    # the control extremes
    (0.5, 0.5, 0.0, 0.95, 0.0, 0.0, 0.10, 0.30, 0.75),  # in control
    (0.5, 0.5, 0.0, 0.05, 0.0, 0.0, -0.10, 0.30, -0.75),# no control
]


def pad_to_tensor(v, a, d):
    v = max(-1.0, min(1.0, v))
    a = max(-1.0, min(1.0, a))
    d = max(-1.0, min(1.0, d))
    return [
        v, a, d,
        (v + d) * 0.5,          # trust
        (v + a) * 0.5,          # joy
        (-v - d) * 0.5,         # fear
        (-v + d) * 0.5,         # anger
        a * (1.0 - abs(d)),     # surprise
    ]


def from_fine_appraisal(b, h, n, c, u, o):
    b = max(0.0, min(1.0, b))
    h = max(0.0, min(1.0, h))
    n = max(0.0, min(1.0, n))
    c = max(0.0, min(1.0, c))
    u = max(0.0, min(1.0, u))
    o = max(0.0, min(1.0, o))
    eps = 1e-6
    U = (b - h) / (b + h + eps)
    A0 = 2.0 * min(b + h, 1.0) - 1.0
    A = max(-1.0, min(1.0, A0 + 0.55 * n * (1.0 - A0)))
    D = max(-1.0, min(1.0, U + 0.65 * (2.0 * c - 1.0) * (1.0 - abs(U))))
    t = pad_to_tensor(U, A, D)
    t[7] = max(-1.0, min(1.0, t[7] * (1.0 + 0.75 * u)))
    blame = o * h
    t[7 - 1] = max(-1.0, min(1.0, t[6] + 0.40 * blame * (1.0 - t[6])))  # anger
    t[3] = max(-1.0, min(1.0, t[3] - 0.35 * blame * (1.0 + t[3])))      # trust
    return t


def main():
    X = np.array(
        [from_fine_appraisal(*a[:6]) for a in ANCHORS], dtype=np.float64)
    Y = np.array(
        [pad_to_tensor(a[6], a[7], a[8]) for a in ANCHORS], dtype=np.float64)
    W, *_ = np.linalg.lstsq(X, Y, rcond=None)  # 8x8
    out = {"rows": [[float(v) for v in row] for row in W]}
    with open("runtime_store/emotion_modulation_matrix.json", "w",
              encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    pred = X @ W
    err = float(np.mean(np.abs(pred - Y)))
    print(f"anchors={len(ANCHORS)} mean-abs-error={err:.6f}")
    print("W rows:")
    for row in W:
        print("  " + " ".join(f"{v:+.4f}" for v in row))


if __name__ == "__main__":
    main()
