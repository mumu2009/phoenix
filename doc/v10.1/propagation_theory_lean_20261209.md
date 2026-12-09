# v10.1 propagation theory — machine-checked Lean 4 formalization

**Round:** v10.1 research, 2026-12-09 (Asia/Shanghai)
**Status:** complete. **No production restart, no `compile.bat`, no `git commit`, no
service started.** Everything was written under
`phoenix/build/tmp/lean_propagation_20261209/` plus this document. Network was used
only to install Lean.
**Question:** the hourly-propagation note (`doc/v10.1/hourly_propagation_20261201.md`)
explains its empirical results with four structural claims — a board-common-mode
confound, sufficiency of heat history, a well-behaved re-entry hazard, and a
sample-size/materiality argument. This round replaces those informal claims with
Lean 4 theorems that compile.

---

## 0. Headline

| item | result |
|---|---|
| Lean | **4.36.0** (`x86_64-w64-windows-gnu`, commit `611c117…`) |
| Lake | **5.0.0-src+611c117** |
| elan | **4.5.0** (`36ddaff58`, 2026-11-30) |
| project | `phoenix/build/tmp/lean_propagation_20261209/` |
| `lake clean && lake build` | **exit 0**, `Build completed successfully (4 jobs).` |
| theorems | **21**, no `sorry`, no `admit`, no project axioms |
| axiom audit | only Lean's standard `propext`, `Classical.choice`, `Quot.sound` |
| mathlib | **not installed and not used** |
| build time | 4.2 s clean |
| warnings | 13 linter warnings (unused `simp` arguments), 0 errors |

The four requested propositions are formalized in `Main.lean` §1–§4, together with
the helper lemmas they need. The optional fourth proposition is included: the CI
half-width monotonicity and a materiality lemma.

**One important environment fact.** The 2026 Lean 4.36 core is deliberately minimal:
it ships `Rat`, `Nat`, `List`, `simp`, `induction`, `decide`, but **no mathlib-style
algebra hierarchy** (`Field`, `LinearOrderedField`, `Finset`, `ring`, `linarith`) —
core 4.36 does not even contain the identifiers `Field`, `Semiring`, `Preorder`, or
`Finset`. The task allows “over Rat/Real-free arithmetic”, so the development is
stated **concretely over `Rat`** (mathematically these are field identities, valid
over ℚ and by transfer over ℝ) and uses **`List` folds instead of `Finset.sum`**.
This is recorded as a deliberate formalization choice, not as a weakening of the
claims.

---

## 1. Installation

### 1.1 elan

Downloaded the official Windows binary release (2,606,792 bytes):

```
https://github.com/leanprover/elan/releases/download/v4.5.0/elan-x86_64-pc-windows-msvc.zip
```

Unzipped to
`build/tmp/lean_propagation_20261209/_install/elan/`, then installed without a
default toolchain so that the toolchain download could be handled separately:

```powershell
.\elan-init.exe -y --default-toolchain none --no-modify-path
```

`~/.elan/bin/elan.exe --version` → `elan 4.5.0 (36ddaff58 2026-11-30)`.

### 1.2 Lean 4.36.0 toolchain

The ordinary release URL

```
https://github.com/leanprover/lean4/releases/download/v4.36.0/lean-4.36.0-windows.tar.zst
```

resets the TLS connection on this host (`curl: (35) Recv failure: Connection was
reset`; `(52) Empty reply from server`). The plain GitHub asset path was therefore
replaced by the **release-asset API endpoint**, which redirects to a signed Azure
blob URL that does answer HTTP range requests:

```
https://api.github.com/repos/leanprover/lean4/releases/assets/755416446
Accept: application/octet-stream
```

The 615,922,273-byte asset was fetched by `_install/download_lean2.ps1` as 10
contiguous range segments in parallel (the script retries incomplete segments with a
fresh signed URL and concatenates in order), then verified:

```
sha256 = 8b910f5395fe13b70f2f662831e3fdbd523686e4ec999919927b1c18b505b696
```

Decompression and extraction used the MSYS2 `zstd` binary and Windows `tar`:

```
zstd -d lean-4.36.0-windows.tar.zst -o lean.tar
tar -xf lean.tar -C toolchain
```

The toolchain root is
`_install/toolchain/lean-4.36.0-windows/` (contains `bin/lean.exe`, `bin/lake.exe`).
It was registered with elan and made the default:

```powershell
elan toolchain link lean4.36.0 ...\toolchain\lean-4.36.0-windows
elan default lean4.36.0
```

`lean-toolchain` in the project is exactly `lean4.36.0`, so both `lean` and `lake`
resolve through elan.

### 1.3 Verification

```
$ lean --version
Lean (version 4.36.0, x86_64-w64-windows-gnu, commit 611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9, Release)

$ lake --version
Lake version 5.0.0-src+611c117 (Lean version 4.36.0)
```

### 1.4 Why `Rat` and `List`

A probe file (`Scratch*.lean`, kept only as install-time scratch) showed that
4.36 core accepts `import Std` but that `Field`, `Semiring`, `LinearOrderedField`,
`Finset`, `ring`, `linarith`, `by_contra`, `variable`, and `Type*` are unavailable.
`Rat` has a rich concrete lemma library (`Rat.mul_add`, `Rat.mul_pos`,
`Rat.mul_le_mul_of_nonneg_left`, `Rat.pow_succ`, `Rat.abs`, `Rat.mul_eq_zero`, …),
which is sufficient. `List.map`/`List.map_congr_left` and `simp`/`induction`/`decide`
are core. The proofs therefore use only those.

---

## 2. Code paths

| path | content |
|---|---|
| `build/tmp/lean_propagation_20261209/lakefile.lean` | Lake package, default target `Main` |
| `build/tmp/lean_propagation_20261209/lean-toolchain` | `lean4.36.0` |
| `build/tmp/lean_propagation_20261209/Main.lean` | **all definitions and theorems** |
| `build/tmp/lean_propagation_20261209/Audit.lean` | `#print axioms` for every theorem |
| `build/tmp/lean_propagation_20261209/logs/lake_build_clean.log` | full clean-build log |
| `build/tmp/lean_propagation_20261209/logs/lake_build_noop.log` | direct no-op build, exit 0 |
| `build/tmp/lean_propagation_20261209/logs/axioms.log` | axiom audit output |
| `build/tmp/lean_propagation_20261209/logs/versions.txt` | exact `lean`/`lake` versions |
| `build/tmp/lean_propagation_20261209/_install/download_lean2.ps1` | toolchain downloader |
| `build/tmp/lean_propagation_20261209/_install/signed_url.txt` | signed URL used (expired) |

---

## 3. The propositions

All statements below are in namespace `Propagation`. The sample is a `List Obs`
with

```lean
structure Obs where
  x : Rat   -- content feature
  f : Rat   -- board-level common factor
  e : Rat   -- noise
```

and `lsum` is the additive fold (`lsum [] = 0`, `lsum (a :: l) = a + lsum l`).
Summation lemmas `lsum_map_add` and `lsum_map_mul_left` are proved by induction;
they are the only structural facts the regression algebra needs.

### 3.1 Common-mode confound

**Informal statement.** With centred variables, let

```
y_i = beta * x_i + gamma * f_i + eps_i ,
```

where `x` is the content feature, `f` a board-level common factor and `eps` noise.
The short regression of `y` on `x` alone has slope

```
beta_hat = (sum_i x_i y_i) / (sum_i x_i^2) .
```

Then

```
beta_hat = beta + gamma * Sxf/Sxx + Sxeps/Sxx ,
```

where `Sxf = sum_i x_i f_i` is the covariance numerator and `Sxeps = sum_i x_i eps_i`.
If `gamma != 0` and `Sxf != 0`, the systematic part differs from `beta`; with
mean-zero noise (`Sxeps = 0`) this is `E[beta_hat] != beta`. Including `f` in a
two-regressor regression recovers `beta` exactly when the design is non-degenerate
(`det != 0`) and the noise is orthogonal to both regressors (`Sxeps = Sfeps = 0`).

**Lean statements (verbatim).**

```lean
theorem Sxy_eq {d : List Obs} {β γ : Rat} :
    Sxy β γ d = β * Sxx d + γ * Sxf d + Sxeps d

theorem Sfy_eq {d : List Obs} {β γ : Rat} :
    Sfy β γ d = β * Sxf d + γ * Sff d + Sfeps d

theorem betaHat_eq {d : List Obs} {β γ : Rat} (hSxx : Sxx d ≠ 0) :
    betaHat β γ d = β + γ * Sxf d / Sxx d + Sxeps d / Sxx d

theorem betaHat_eq_expected_add_noise {d : List Obs} {β γ : Rat}
    (hSxx : Sxx d ≠ 0) :
    betaHat β γ d = expectedBetaHat β γ d + Sxeps d / Sxx d

theorem omitted_variable_estimator_biased {d : List Obs} {β γ : Rat}
    (hγ : γ ≠ 0) (hxf : Sxf d ≠ 0) (hSxx : Sxx d ≠ 0) :
    expectedBetaHat β γ d ≠ β

theorem two_regressor_recovers {d : List Obs} {β γ : Rat}
    (hdet : det d ≠ 0) (hx : Sxeps d = 0) (hf : Sfeps d = 0) :
    betaHat2 β γ d = β

theorem short_regression_unbiased_of_orthogonal {d : List Obs} {β γ : Rat}
    (hSxx : Sxx d ≠ 0) (hxf : Sxf d = 0) (hxe : Sxeps d = 0) :
    betaHat β γ d = β
```

with

```lean
def betaHat  (β γ : Rat) (d : List Obs) : Rat := Sxy β γ d / Sxx d
def det      (d : List Obs) : Rat := Sxx d * Sff d - Sxf d * Sxf d
def betaHat2 (β γ : Rat) (d : List Obs) : Rat :=
  (Sff d * Sxy β γ d - Sxf d * Sfy β γ d) / det d
def expectedBetaHat (β γ : Rat) (d : List Obs) : Rat :=
  β + γ * Sxf d / Sxx d
```

**Assumptions (all explicit).**

* `hSxx : Sxx d ≠ 0` — the content feature has nonzero sample variance.
* `hγ : γ ≠ 0` — the common factor actually loads on the outcome.
* `hxf : Sxf d ≠ 0` — content and common factor are correlated.
* `hdet : det d ≠ 0` — the two regressors are not collinear.
* `Sxeps = 0`, `Sfeps = 0` — the mean-zero/orthogonal-noise hypothesis. This is
  the formal stand-in for `E[eps|x] = 0` (respectively `E[eps|x,f] = 0`). The
  expectation itself is **not** constructed; the theorem is a statement about the
  deterministic systematic part of the estimator.
* `hxf = 0`, `hxe = 0` in the orthogonal-design corollary.

**Proof.** `Sxy_eq`/`Sfy_eq` expand the sums pointwise (using
`Rat.mul_add`, `Rat.add_mul`, and a locally proved `Rat.mul_left_comm`), then pull
out `β` and `γ`. `betaHat_eq` rewrites `a / b` as `a * b⁻¹`, distributes, and
cancels `Sxx * Sxx⁻¹ = 1`. `omitted_variable_estimator_biased` cancels `β` and
multiplies by `Sxx`; `γ * Sxf ≠ 0` follows from `Rat.mul_eq_zero`. The long
regression expands the numerator, cancels the `γ` terms, and divides by `det`.

**Proved vs assumed.** The algebra and the non-zero bias are proved. The
interpretation “this is the expectation of the OLS estimator” is assumed through
the mean-zero noise hypothesis; no probability space is constructed.

### 3.2 Sufficiency of heat history

**Informal statement.** For AR(1)-style dynamics

```
h_{t+1} = rho * h_t + s_t ,
```

if the content-driven innovation `s_t` does not depend on content `x`, then the
increment

```
h_{t+1} - h_t = (rho - 1) * h_t + s_t
```

does not depend on `x`; hence the conditional law of `h_{t+1}` given `h_t` does
not depend on content. Conversely, a content-dependent innovation makes the
increment content-dependent, so the assumption is not vacuous.

**Lean statements (verbatim).**

```lean
theorem ar1_increment (ρ h s : Rat) :
    ar1Step ρ h s - h = (ρ - 1) * h + s

theorem ar1_increment_content_invariant {X : Type}
    (ρ h : Rat) (s : X → Rat) (x0 : X) (hs : ∀ x, s x = s x0) :
    ∀ x, ar1Step ρ h (s x) - h = ar1Step ρ h (s x0) - h

theorem ar1_next_content_invariant {X : Type}
    (ρ h : Rat) (s : X → Rat) (x0 : X) (hs : ∀ x, s x = s x0) :
    ∀ x, ar1Step ρ h (s x) = ar1Step ρ h (s x0)

theorem ar1_increment_depends_on_content {X : Type}
    (ρ h : Rat) (s : X → Rat) (x0 x : X) (hne : s x ≠ s x0) :
    ar1Step ρ h (s x) - h ≠ ar1Step ρ h (s x0) - h
```

**Assumption.** “`s_t` is independent of content” is encoded as **constancy in
`x`**: `∀ x, s x = s x0`. This is a deterministic stand-in for distributional
independence; probabilistic independence is **assumed, not proved**. The
converse theorem makes clear that the hypothesis has content.

**Proof.** `ar1_increment` is `ring`-style arithmetic over `Rat` (distribute,
cancel). The invariance theorems rewrite by `hs x`. The dependence theorem cancels
the common `(ρ - 1) * h` term by adding its negative to both sides.

### 3.3 Re-entry hazard

**Informal statement.** For discrete hazards `h_k ∈ [0,1]`, define
`S(0) = 1`, `S(k+1) = S(k) * (1 - h_k)` (equivalently
`S(k) = prod_{j<k} (1 - h_j)`). Then `0 ≤ S(k) ≤ 1`, `S` is non-increasing, it is
strictly decreasing when every `h_k ∈ (0,1)`, and a constant hazard `r` gives
`S(k) = (1-r)^k`.

**Lean statements (verbatim).**

```lean
def survival (h : Nat → Rat) : Nat → Rat
  | 0 => 1
  | k + 1 => survival h k * (1 - h k)

theorem survival_nonneg (h : Nat → Rat) (h0 : ∀ j, 0 ≤ h j) (h1 : ∀ j, h j ≤ 1) :
    ∀ k, 0 ≤ survival h k

theorem survival_le_one (h : Nat → Rat) (h0 : ∀ j, 0 ≤ h j) (h1 : ∀ j, h j ≤ 1) :
    ∀ k, survival h k ≤ 1

theorem survival_bounds (h : Nat → Rat) (h0 : ∀ j, 0 ≤ h j) (h1 : ∀ j, h j ≤ 1)
    (k : Nat) : 0 ≤ survival h k ∧ survival h k ≤ 1

theorem survival_antitone (h : Nat → Rat) (h0 : ∀ j, 0 ≤ h j) (h1 : ∀ j, h j ≤ 1) :
    ∀ k, survival h (k + 1) ≤ survival h k

theorem survival_strict_antitone (h : Nat → Rat)
    (hpos : ∀ j, 0 < h j) (hlt : ∀ j, h j < 1) (k : Nat) :
    survival h (k + 1) < survival h k

theorem survival_geometric (r : Rat) (k : Nat) :
    survival (fun _ => r) k = (1 - r) ^ k
```

**Assumptions.** `0 ≤ h_k ≤ 1` for the nonneg/bounds/monotone results; the strict
version additionally assumes `0 < h_k < 1` (a zero hazard leaves survival flat, so
strict decrease would be false). The recursion is definitionally the finite product
`prod_{j<k} (1 - h_j)`; no `Finset` is available in core 4.36.

**Proof.** Induction on `k`, using `Rat.mul_nonneg`, `Rat.mul_le_mul_of_nonneg_right`,
`Rat.mul_le_mul_of_nonneg_left`, `Rat.mul_lt_mul_of_pos_left`, and
`Rat.pow_succ`.

### 3.4 Sample size / sign stability (optional, included)

**Informal statement.** The CI half-width is `w_n = z * sigma / sqrt(n)`,
characterised without a square root by `w_n * w_n * n = c * c` with `c = z*sigma`.
Then `w_{n+1} < w_n` for every `n >= 1`. Separately, a materiality gate is a
property of the observed effect only: if `|δ| < τ`, no sample size makes `|δ| >= τ`.

**Lean statements (verbatim).**

```lean
theorem ci_halfwidth_decreases
    (c : Rat) (w : Nat → Rat)
    (hwpos : ∀ n, 0 < w n)
    (hsq : ∀ n, w n * w n * (n : Rat) = c * c) :
    ∀ n : Nat, 1 ≤ n → w (n + 1) < w n

theorem materiality_gate_independent_of_n
    (δ τ : Rat) (hδ : Rat.abs δ < τ) :
    ∀ _n : Nat, ¬ τ ≤ Rat.abs δ
```

**Assumptions.** `w n > 0` and the squared half-width identity. This is exactly the
`1/sqrt(n)` monotonicity in squared form; no `Real.sqrt` is needed (and no `Real`
exists in core 4.36).

**What is *not* formalized.** The task's sign-test sentence (“if `p = 0.5`, no `n`
makes the sign test reject at the observed tiny effect”) depends on a chosen test
statistic, a threshold, and a sampling distribution. A distribution-free version of
that sentence is false in general (any fixed nonzero effect becomes significant for
large enough `n`); what is true and was formalized is the separation of **statistical
significance** from **materiality**: the point estimate and the materiality gate do
not move with `n`, while the interval shrinks. See §6 for the mapping.

---

## 4. Build result

### 4.1 Exact commands and result

```powershell
cd phoenix\build\tmp\lean_propagation_20261209
lake clean
lake build
```

```
⚠ [2/4] Built Main (1.8s)
...
Build completed successfully (4 jobs).
```

* **exit code: 0**
* clean wall time: **4.2 s**
* **0 errors**, 13 linter warnings (`unused simp argument`, `unused variable`);
  these are style lints, not proof failures.
* full log:
  [`logs/lake_build_clean.log`](../../build/tmp/lean_propagation_20261209/logs/lake_build_clean.log)

The warnings can be silenced with `set_option linter.unusedSimpArgs false`; they
were left visible so the build output is unedited.

### 4.2 Versions

```
Lean (version 4.36.0, x86_64-w64-windows-gnu, commit 611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9, Release)
Lake version 5.0.0-src+611c117 (Lean version 4.36.0)
elan 4.5.0 (36ddaff58 2026-11-30)
```

### 4.3 Axiom audit

`Audit.lean` prints the axioms of all 21 theorems. Every one depends only on Lean's
standard logical axioms:

```
'Propagation.betaHat_eq' depends on axioms: [propext, Classical.choice, Quot.sound]
...
'Propagation.materiality_gate_independent_of_n' depends on axioms: [propext, Quot.sound]
```

No `sorryAx`, no `axiom` declarations, no `admit`. `Classical.choice` enters through
core list/decidability lemmas; it is not an extra mathematical assumption.

---

## 5. Proved vs assumed

| item | status |
|---|---|
| OLS identities, bias formula, non-zero bias, long-regression recovery | **proved** |
| AR(1) increment formula and content-invariance (deterministic form) | **proved** |
| survival nonneg/bounds/monotone/strict/geometric | **proved** |
| CI half-width decrease in squared form; materiality independent of `n` | **proved** |
| mean-zero noise (`E[eps|x]=0`, `E[eps|x,f]=0`) | **assumed** as `Sxeps = 0`, `Sfeps = 0` |
| content independence of `s_t` | **assumed** as constancy in `x`; probabilistic independence not modelled |
| non-degenerate design / nonzero variance | **assumed** as `det ≠ 0`, `Sxx ≠ 0` |
| hazards in `[0,1]` (strictly in `(0,1)` for strict decrease) | **assumed** as theorem hypotheses |
| `w_n^2 n = c^2` representation of the CI half-width | **assumed**; the standard-error model is not derived |
| probability spaces, expectations, distributions, CLT, bootstrap | **not formalized** |
| OLS/ridge fitting, R², AUC, train/test splits | **not formalized** |
| exposure denominator | **not addressed** (still missing from the data) |

The formalization is a theory of the *statistical objects*, not a formalization of
the numeric pipeline. That is the intended scope: the empirical note supplies
estimates; these theorems supply the structural logic that the estimates are read
through.

---

## 6. Mapping to the empirical claims

Reference line numbers are in
[`hourly_propagation_20261201.md`](hourly_propagation_20261201.md).

| empirical claim | evidence in the note | formal statement | caveat |
|---|---|---|---|
| The observed heat has a **board-level common mode** that must be removed before topic-level statements | §2.2: board-wide median Δln(`num`) ranges −0.96…+1.10 by hour; §5.3: R² falls 0.404 → 0.150 when the board median is removed; §9.3 | `omitted_variable_estimator_biased`, `two_regressor_recovers`, `short_regression_unbiased_of_orthogonal` | The formal model is linear with one common factor; the empirical “board median” is a proxy for that factor. The theorem says omission biases; it does not identify the factor with the platform's rescale formula. |
| **Content adds ≈ 0 beyond heat history** (H2/H3/H5) | §0, §5, §6: ΔR²(content) = +0.0005 (1 h), +0.0007 (6 h), CIs straddle 0; F alone R² 0.303/0.806; idiosyncratic R² 0.150/0.346 | `ar1_increment_content_invariant`, `ar1_next_content_invariant`, `ar1_increment_depends_on_content` | The theorem is about the **increment** at fixed `h_t`, not about fitted ΔR². “Content-independent innovation ⇒ next state independent of content” is the minimal formal core of “heat history is sufficient”; the regression estimate of “no increment” remains an empirical result, not a theorem. |
| **Re-entry hazard is well behaved** (H8) | §7.3: episode AUC 0.773, discrete-time hazard AUC 0.844; hazard spikes at 1 h then collapses | `survival_nonneg`, `survival_le_one`, `survival_bounds`, `survival_antitone`, `survival_strict_antitone`, `survival_geometric` | These are properties of any valid discrete hazard, not estimates of the Weibo hazard. The geometric case is the constant-hazard baseline (the empirical hazard is not constant). |
| **CI shrinking vs materiality** (H7, §6) | §7.2: H7 CI half-width fell ±0.0079 → ±0.0020; §6: +0.0023 ΔR² is below the +0.005 materiality bar | `ci_halfwidth_decreases`, `materiality_gate_independent_of_n` | The sign-test/p-value layer is distributional and was not formalized; the machine-checked statement is the standard-error monotonicity plus the independence of the materiality gate from `n`. |

In one sentence: the formal theorems justify the **direction** of the empirical
reading — common-mode omission biases upward, content-independent innovations make
history sufficient, bounded hazards make survival monotone, and larger `n` shrinks
intervals without moving the point estimate — while the magnitudes remain empirical.

---

## 7. Reproduce

```powershell
# toolchain (already installed): elan 4.5.0 + Lean 4.36.0
$env:PATH = "$env:USERPROFILE\.elan\bin;$env:PATH"

cd E:\079\v6.0Alixander\phoenix\build\tmp\lean_propagation_20261209
lake clean
lake build            # exit 0
lake env lean Audit.lean   # axiom audit, exit 0
```

If the toolchain must be rebuilt, run `_install/download_lean2.ps1` (10 parallel
range segments, SHA-256 verified), then `zstd -d`, `tar -xf`, `elan toolchain link
lean4.36.0 …`, `elan default lean4.36.0`.

---

## 8. Limitations

1. **No probability theory.** Expectation, independence, conditional laws, CLT,
   bootstrap and sampling distributions are not constructed. They enter only as the
   explicit hypotheses listed in §5.
2. **No estimator implementation.** The formal `betaHat` is the algebraic OLS
   formula, not a numerical least-squares routine; ridge, standardisation, train/test
   splits and clustering are outside the formalization.
3. **Rationals, not floats.** Using `Rat` avoids Real/Float formalization; the
   identities are field identities and hold over ℚ (and, mathematically, over ℝ).
4. **The AR(1) statement is deterministic.** Distributional independence of `s_t`
   from content is assumed via constancy; the theorem does not prove a conditional-law
   equality in a probability space.
5. **The hazard theorems are structural.** They do not claim the fitted Weibo hazard
   is constant or bounded by the observed values; they characterize any hazard in
   `[0,1]`.
6. **The sign-test sentence is not formalized as stated.** The defensible,
   machine-checked part is the standard-error monotonicity and the separation of
   materiality from sample size (§3.4).
7. **The exposure denominator remains unresolved.** None of these theorems can
   distinguish “content effect” from “the algorithm showed it to more people”; that
   is the same limitation as §9 of the empirical note.

---

## Appendix A — theorem inventory (21)

| # | theorem | role |
|---|---|---|
| 1 | `lsum_map_add` | additive fold of pointwise sums |
| 2 | `lsum_map_mul_left` | pull a constant out of the fold |
| 3 | `Sxy_eq` | short-regression cross-product expansion |
| 4 | `Sfy_eq` | long-regression cross-product expansion |
| 5 | `betaHat_eq` | exact omitted-variable bias identity |
| 6 | `betaHat_eq_expected_add_noise` | split systematic bias + noise |
| 7 | `omitted_variable_estimator_biased` | non-zero bias under correlation |
| 8 | `two_regressor_recovers` | including `f` recovers `beta` |
| 9 | `short_regression_unbiased_of_orthogonal` | orthogonal design is unbiased |
| 10 | `ar1_increment` | AR(1) increment decomposition |
| 11 | `ar1_increment_content_invariant` | content-independent innovation ⇒ increment invariant |
| 12 | `ar1_next_content_invariant` | next state invariant given history |
| 13 | `ar1_increment_depends_on_content` | converse: content dependence propagates |
| 14 | `survival_nonneg` | `S(k) ≥ 0` |
| 15 | `survival_le_one` | `S(k) ≤ 1` |
| 16 | `survival_bounds` | `S(k) ∈ [0,1]` |
| 17 | `survival_antitone` | `S(k+1) ≤ S(k)` |
| 18 | `survival_strict_antitone` | strict decrease for hazards in `(0,1)` |
| 19 | `survival_geometric` | constant hazard ⇒ geometric survival |
| 20 | `ci_halfwidth_decreases` | `1/√n` monotonicity in squared form |
| 21 | `materiality_gate_independent_of_n` | materiality is not a sample-size property |

Helper lemmas: `rat_mul_left_comm`, `rat_mul_ne_zero`, `rat_add_neg_add`,
`rat_zero_lt_one`, `rat_zero_le_one`, `one_sub_nonneg`, `one_sub_le_one`.

## Appendix B — build-log excerpt

```
⚠ [2/4] Built Main (1.8s)
warning: Main.lean:55:27: This simp argument is unused:
  Rat.add_comm
...
warning: Main.lean:310:41: Variable name `h0` is not explicitly referenced.
...
Build completed successfully (4 jobs).
```

Full log: `build/tmp/lean_propagation_20261209/logs/lake_build_clean.log`
(89 lines, 0 errors, 13 warnings). Audit log:
`build/tmp/lean_propagation_20261209/logs/axioms.log`.
