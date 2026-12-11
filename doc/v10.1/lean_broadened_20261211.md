# v10.1 broadened Lean formalization — matrix OVB, sequential R², half-life, sign test, selection null, judge interaction

**Round:** v10.1 research, 2026-12-11 (Asia/Shanghai)
**Status:** complete. **No production restart, no `compile.bat`, no `git commit`, no
service started.** Everything is in
`phoenix/build/tmp/lean_propagation_20261209/` (the existing Lean project, extended)
plus this document.
**Owner priority:** broadening the Lean proofs has the same top priority as the
memetics experiments. This round adds six new machine-checked sections (§7–§12 of
`Main.lean`) on top of the existing v10.1 propagation development (§0–§6).

---

## 0. Headline

| item | result |
|---|---|
| Lean | **4.36.0** (`x86_64-w64-windows-gnu`, commit `611c117…`) |
| Lake | **5.0.0-src+611c117** |
| project | `phoenix/build/tmp/lean_propagation_20261209/`, single library `Main` |
| `lake clean && lake build` | **exit 0**, `Build completed successfully (4 jobs).` |
| **total theorems in `Main.lean`** | **142** (`grep '^theorem '`) |
| **new theorems this round** | **86** (sections 7–12) |
| previous theorems (kept intact) | **56** (sections 0–6) |
| new definitions / structures | 36 `def` + 1 `structure` (`Layout2`) |
| `sorry` / `admit` / project `axiom` | **0** |
| axiom audit | 62 audited theorems, all only `propext`, `Classical.choice`, `Quot.sound` |
| mathlib | **not installed and not used** |
| clean build time | **6.1 s** (`Main` itself 4.3 s) |
| warnings | 44 linter warnings (deprecated alias names, unused simp args/variables), 0 errors |
| wall clock this round | ≈ 35 min (limit 4 h) |

The six new sections:

| § | topic | new theorems |
|---|---|---|
| 7 | general omitted-variable formula in matrix form + the scalar bias identity as its `1×1` instance | 21 |
| 8 | sequential R² monotonicity and the strict-improvement iff | 17 |
| 9 | geometric half-life (existence/uniqueness, integer characterisation) | 13 |
| 10 | sign test: exact null distribution and its resolution | 22 |
| 11 | random-selection null (zero expected selection differential) | 4 |
| 12 | judge position interaction (2×2 balanced layout, rational example) | 9 |
| | **total new** | **86** |

`lake build` output (verbatim, from `logs/lake_build_broadened.log`):

```
⚠ [2/4] Built Main (4.3s)
...
Build completed successfully (4 jobs).
```

---

## 1. Environment facts that shaped the formalization

The 2026 Lean 4.36 core is deliberately minimal. It was re-probed this round; the
following is the *measured* capability list, because it determines which proof
strategies are available at all.

**Available and used.**

* `Rat` with a rich but low-level lemma set: `add_assoc/comm/left_comm`,
  `mul_assoc/comm`, `mul_add`, `add_mul`, `sub_eq_add_neg`, `le_antisymm`,
  `le_trans`, `le_total`, `le_iff_lt_or_eq`, `lt_iff_sub_pos`, `le_iff_sub_nonneg`,
  `mul_le_mul_of_nonneg_left/right`, `mul_lt_mul_of_pos_left`, `mul_pos`,
  `mul_nonneg`, `mul_eq_zero`, `inv_pos`, `mul_inv_cancel`, `inv_mul_cancel`,
  `div_mul_cancel`, `mul_div_cancel`, `pow_succ`, `pow_pos`, `pow_nonneg`,
  `natCast_add/mul/pos`, `intCast_*`, `floor`, `ceil`, `le_ceil`, `not_le`,
  `lt_irrefl`, `le_refl`, `sub_self`, `add_sub_cancel`, `sub_add_cancel`.
* Tactic `grind` — **the workhorse of this round**. It decides linear arithmetic
  over `Rat`, normalises commutative-ring identities (`(a+b)*(a+b) = a*a+2ab+b*b`,
  `a/a = 1`, `(1/u)^k * (1/u) = (1/u)^(k+1)`), and discharges `mul_eq_zero`
  case splits. Almost every algebraic step below is `grind`.
* Tactics `omega` (Nat linear arithmetic, truncating subtraction, `%`),
  `decide` (only for *concrete* `Nat`/`Bool`; it gets stuck on `Rat` division),
  `simp`, `rw`, `induction`, `rcases`, `cases … using Fin.cases`, `by_cases`
  (needs a `Decidable` instance; see below), `funext`, `congr`, `exfalso`,
  `absurd`, `Nat.lt_trichotomy`, `Nat.le_sub_one_of_lt`, `Nat.le_pred_of_lt`,
  `Nat.lt_succ_iff`, `Nat.sub_one_lt`, `Nat.eq_zero_or_pos`, `dif_pos`/`dif_neg`
  (now aliased to `dite_eq_left/right`), `Classical.em`,
  `Classical.byContradiction`, `Classical.not_not`.
* Structural recursion with `if h : … then … else …` in a `def`, with the generated
  equational lemma usable by `rw [f]` (this is how `firstBelow` is defined without
  `Nat.find`).

**Not available (important for the next round).**

* No `linarith`, `ring`, `norm_num`, `field_simp`, `push_neg`, `interval_cases`.
* No `set` tactic (use `let`, or inline the term).
* No `by_contra` / `byContradiction` *tactic* (use `Classical.byContradiction`
  as a term, or `exfalso` + `Classical.em`).
* No `Nat.find`, no `∃!` notation, no `Nat.le_induction`, no `Finset`, no `Real`,
  no `List.range` enumeration helpers beyond the basics.
* No `Rat.lt_trans`, `Rat.inv_one`, `Rat.div_pos`, `Rat.div_nonneg`,
  `Rat.div_le_iff`, `Rat.mul_left_cancel`, `Rat.mul_right_cancel`. These were
  reproved locally (see §2 and §4).
* `Decidable` instances are **not** synthesised through a `def`-defined `Prop`:
  `if more b then …` fails until a local `instance (n) (b) : Decidable (more b)` is
  declared (`unfold more; infer_instance`). This was needed for §10.

Two further consequences worth recording:

1. **`def`-unfolding is not automatic in `rw`.** Both `rssGen n f y b` and
  `(fun b => mulVec X b) b'` are `rw`-opaque until `unfold …` plus `dsimp only`
   β-reduces the application. `dsimp only` is available and is used in §8.
2. **`rw` under a lambda with a definitionally-equal argument can fail** when the
   rewritten lemma's parameters are implicit (`rssDir ?r ?z ?t` with `r` a lambda).
   The fix is to instantiate the lemma explicitly:
   `rss_along (r := fun i => …) (z := …) (t := …)`. This appears twice in §8.

---

## 2. §7 — the general omitted-variable formula in matrix form

### 2.1 Informal statement

For a partitioned design `[X Z]` with `X` the `n×p` included block and `Z` the
`n×q` omitted block, if the true model is

```
y = X beta + Z gamma + e
```

and `X'X` is invertible, then the short (omitted-block) least-squares coefficient

```
beta_hat = (X'X)^{-1} X'y
```

satisfies

```
beta_hat = beta + (X'X)^{-1} X'Z gamma + (X'X)^{-1} X'e .
```

The middle term is the **bias**; the last term is the sampling-noise contribution
and vanishes exactly when `X'e = 0` (the formal stand-in for `E[e|X]=0`). Setting
`Z = z` (one omitted column) gives `beta + gamma * (X'X)^{-1} X'z + (X'X)^{-1}X'e`;
evaluating the `1×1` block then reproduces the scalar bias identity already proved
in §1 of the existing development (`betaHat_eq`).

### 2.2 The linear-algebraic layer (new definitions)

There is no matrix library in core 4.36, so the layer is concrete:

```lean
def Vec (n : Nat) : Type := Fin n → Rat
def Mat (m n : Nat) : Type := Fin m → Fin n → Rat
def mulVec {m n : Nat} (A : Mat m n) (v : Vec n) : Vec m :=
  fun i => vsum n (fun j => A i j * v j)
def gramCross {n p q : Nat} (X : Mat n p) (Z : Mat n q) : Mat p q :=
  fun j k => vsum n (fun i => X i j * Z i k)
def gram {n p : Nat} (X : Mat n p) : Mat p p := gramCross X X
def xty {n p : Nat} (X : Mat n p) (y : Vec n) : Vec p :=
  fun j => vsum n (fun i => X i j * y i)
def ols {n p : Nat} (X : Mat n p) (y : Vec n) (Ginv : Mat p p) : Vec p :=
  mulVec Ginv (xty X y)
def model {n p q : Nat} (X : Mat n p) (Z : Mat n q) (β : Vec p) (γ : Vec q)
    (e : Vec n) : Vec n :=
  fun i => mulVec X β i + mulVec Z γ i + e i
```

**Invertibility is stated explicitly** as an operator-inverse predicate (both
one-sided identities, on all coefficient vectors):

```lean
def HasInverse {p : Nat} (G Ginv : Mat p p) : Prop :=
  (∀ v : Vec p, mulVec Ginv (mulVec G v) = v) ∧
  (∀ v : Vec p, mulVec G (mulVec Ginv v) = v)
```

For `G = gram X` this is exactly "`X` has full column rank and
`Ginv = (X'X)^{-1}`". No determinant, no rank, no inverse construction is assumed
beyond these two equations.

### 2.3 Lean statements (verbatim)

```lean
theorem gram_apply {n p : Nat} (X : Mat n p) (v : Vec p) :
    mulVec (gram X) v = xty X (mulVec X v)

theorem gramCross_apply {n p q : Nat} (X : Mat n p) (Z : Mat n q) (g : Vec q) :
    mulVec (gramCross X Z) g = xty X (mulVec Z g)

theorem ovb_matrix_formula {n p q : Nat} (X : Mat n p) (Z : Mat n q)
    (β : Vec p) (γ : Vec q) (e : Vec n) (Ginv : Mat p p)
    (hG : HasInverse (gram X) Ginv) :
    ols X (model X Z β γ e) Ginv =
      fun j => β j + mulVec Ginv (mulVec (gramCross X Z) γ) j
        + mulVec Ginv (xty X e) j

theorem ovb_matrix_single {n p : Nat} (X : Mat n p) (z : Vec n) (β : Vec p)
    (γ : Rat) (e : Vec n) (Ginv : Mat p p) (hG : HasInverse (gram X) Ginv) :
    ols X (fun i => mulVec X β i + γ * z i + e i) Ginv =
      fun j => β j + γ * mulVec Ginv (fun k => vsum n (fun i => X i k * z i)) j
        + mulVec Ginv (xty X e) j

theorem betaHat_eq_ols {d : List Obs} {β γ : Rat} :
    betaHat β γ d = ols (xcol d) (ycol β γ d) (mat1 (Sxx d)⁻¹) 0

theorem bias_identity_from_matrix_ovb {d : List Obs} {β γ : Rat} (hSxx : Sxx d ≠ 0) :
    betaHat β γ d = β + γ * Sxf d / Sxx d + Sxeps d / Sxx d
```

The last theorem is proved **through** `ovb_matrix_single`, i.e. the existing
scalar bias identity is literally the `1×1` instance of the general formula:

1. `xcol d : Mat d.length 1` is the content column, `zcol d`, `ycol β γ d`,
   `ecol d` are the omitted column, the outcome and the noise;
2. the `1×1` Gram is `Sxx d` (`gram_xcol`), and `mat1 (Sxx d)⁻¹` is its inverse
   (`mat1_hasInverse`, from `Sxx * Sxx⁻¹ = 1`);
3. `betaHat_eq_ols` identifies the List-based estimator with the matrix `ols`;
4. `ovb_matrix_single` then yields `β + γ*(X'z/Sxx) + (X'e/Sxx)`, and the
   `1×1` evaluations `Sxf`, `Sxeps` are the `bridge_*` lemmas (List sums = `Fin`
   sums over `List.get`).

### 2.4 Assumptions (all explicit)

* `hG : HasInverse (gram X) Ginv` — `X'X` is invertible with the exhibited
  inverse. This is the *only* algebraic assumption.
* `hSxx : Sxx d ≠ 0` in the scalar corollary — nonzero content variance.
* No probabilistic assumption. The model is an exact algebraic relation on the
  realised sample; the "noise" term is a vector, not a random variable.
* Only the left-inverse component of HasInverse is used in the proof (hG.1);
  the right-inverse component is stated so that the hypothesis really means
  "invertible" rather than "left-cancellable".

### 2.5 Proof sketch

`gram_apply` and `gramCross_apply` are the two double-sum interchanges
(`vsum` swap + pulling scalars out), proved with `vsum_swap`, `vsum_mul_left`,
`vsum_mul_right`. `ovb_matrix_formula` expands `X'y` pointwise
(`xty_add`), distributes `mulVec Ginv` over the three summands (`mulVec_add`),
cancels the first one with `hG.1`, and rewrites the second by `← gramCross_apply`.
`ovb_matrix_single` instantiates `q = 1`, collapses the `1×1` block
(`vsum 1` is a single term) and pulls the scalar `gamma` out with `mulVec_smul`.

### 2.6 Proved vs assumed

| item | status |
|---|---|
| `(X'X)v = X'(Xv)` and `(X'Z)γ = X'(Zγ)` | **proved** |
| `beta_hat = beta + (X'X)^{-1}X'Zγ + (X'X)^{-1}X'e` | **proved** (given `hG`) |
| single-column case `Z = z` as a corollary | **proved** |
| scalar `betaHat_eq` as the `1×1` instance | **proved** (re-derived via the matrix theorem) |
| invertibility of `X'X` | **assumed** (`hG : HasInverse (gram X) Ginv`) |
| `E[e|X]=0` | **not formalized**; only its algebraic shadow `X'e = 0` can be assumed |

---

## 3. §8 — sequential R² monotonicity

### 3.1 Informal statement

Adding a regressor block cannot lower the fitted R², because every fitted value of
the short model is available in the long model by setting the new coefficients to
zero. The strict version is one-dimensional least-squares geometry: adding the
direction `z` to a fit with residual `r` changes the RSS by

```
sum_i (r_i - t z_i)^2 = sum_i r_i^2 - 2 t (r.z) + t^2 (z.z) ,
```

minimised at `t* = (r.z)/(z.z)`, where the achievable RSS drops by
`(r.z)^2/(z.z)`. Hence the *minimal* RSS strictly decreases **iff** `r.z ≠ 0` — iff
the added block is **not orthogonal to the residual**, and then the optimal
coefficient is nonzero.

### 3.2 Lean statements (verbatim)

```lean
def rssGen {ι : Type} (n : Nat) (f : ι → Vec n) (y : Vec n) (b : ι) : Rat :=
  vsum n (fun i => (y i - f b i) * (y i - f b i))

def IsMinRSS {ι : Type} (n : Nat) (f : ι → Vec n) (y : Vec n) (b : ι) : Prop :=
  ∀ b' : ι, rssGen n f y b ≤ rssGen n f y b'

def rssDir {n : Nat} (r z : Vec n) (t : Rat) : Rat :=
  vsum n (fun i => (r i - t * z i) * (r i - t * z i))

def tStar {n : Nat} (r z : Vec n) : Rat :=
  vsum n (fun i => r i * z i) / vsum n (fun i => z i * z i)

theorem rss_along {n : Nat} (r z : Vec n) (t : Rat) :
    rssDir r z t = vsum n (fun i => r i * r i) - 2 * t * vsum n (fun i => r i * z i)
      + t * t * vsum n (fun i => z i * z i)

theorem rssDir_min {n : Nat} (r z : Vec n)
    (hZ : 0 < vsum n (fun i => z i * z i)) (t : Rat) :
    rssDir r z (tStar r z) ≤ rssDir r z t

theorem rssDir_strict {n : Nat} (r z : Vec n)
    (hZ : 0 < vsum n (fun i => z i * z i)) :
    (rssDir r z (tStar r z) < rssDir r z 0) ↔ vsum n (fun i => r i * z i) ≠ 0

theorem rss_add_block_le {ι κ : Type} (n : Nat) (f : ι → Vec n) (F : ι × κ → Vec n)
    (y : Vec n) (zκ : κ)
    (hemb : ∀ b : ι, F (b, zκ) = f b)
    (b0 : ι) (hX : IsMinRSS n f y b0) (bg : ι × κ) (hJ : IsMinRSS n F y bg) :
    rssGen n F y bg ≤ rssGen n f y b0

theorem residual_orthogonal_of_min {n p : Nat} (X : Mat n p) (y : Vec n) (b0 : Vec p)
    (hmin : IsMinRSS n (fun b => mulVec X b) y b0) (d : Vec p) :
    vsum n (fun i => (y i - mulVec X b0 i) * mulVec X d i) = 0

theorem rss_add_block_strict_iff {n p q : Nat} (X : Mat n p) (Z : Mat n q) (y : Vec n)
    (b0 : Vec p)
    (hX : IsMinRSS n (fun b => mulVec X b) y b0) :
    (∃ bg : Vec p × Vec q,
        rssGen n (fun bg : Vec p × Vec q => fun i => mulVec X bg.1 i + mulVec Z bg.2 i)
          y bg < rssGen n (fun b => mulVec X b) y b0)
      ↔ (∃ g : Vec q, vsum n (fun i => (y i - mulVec X b0 i) * mulVec Z g i) ≠ 0)
```

### 3.3 The iff conditions, stated explicitly

With `b0` a minimiser of the short model and `r = y - X b0`:

* **Weak monotonicity**: for *any* joint minimiser `bg`, `RSS_joint(bg) ≤ RSS_X(b0)`
  (`rss_add_block_le`).
* **Normal equation**: a short minimiser's residual is orthogonal to every design
  direction, `r . Xd = 0` for all `d` (`residual_orthogonal_of_min`) — this is
  derived from minimality alone, without any matrix inverse, using the quadratic
  identity and `orthogonality_core`.
* **Strict decrease iff not orthogonal**: some joint fit beats the short optimum
  **iff** there is a coefficient vector `g` with `r . (Z g) ≠ 0`
  (`rss_add_block_strict_iff`). "Not orthogonal to the residual span" is exactly
  `∃ g, r.(Zg) ≠ 0`.
* **Nonzero coefficient**: in the single-direction case the optimal coefficient is
  `t* = (r.z)/(z.z)`, and `rssDir_strict` proves
  `rss(t*) < rss(0) ↔ r.z ≠ 0`; since `t* = (r.z)/(z.z)` and `z.z > 0`, `t* ≠ 0`
  exactly in that case.

So the two conditions in the task — "a component orthogonal to the residual span"
and "non-zero coefficient" — are the same condition, machine-checked as the two
sides of `rssDir_strict` plus `rss_add_block_strict_iff`.

### 3.4 Proof sketch

`rss_along` expands the square pointwise and splits the sum (`vsum_add`,
`vsum_sub`, `vsum_mul_left`). `rssDir_min` uses the identity
`rss(t) - rss(t*) = (z.z) * (t - t*)^2` (`grind`). `rssDir_strict` reduces to
`(r.z)^2/(z.z) > 0`. `residual_orthogonal_of_min` applies minimality at
`b0 + t*.d`; `mulVec_lin` (`X(b + t d) = Xb + t Xd`) and the quadratic expansion
give `0 < (r.Xd)^2/(Xd.Xd)`, contradicting the assumed bound unless `r.Xd = 0`;
`orthogonality_core` packages the scalar step. The strict iff decomposes a joint
fit's residual as `r - w` with `w = X(b1-b0) + Z g1`; the cross term collapses to
`r.(Z g1)` by the normal equation.

### 3.5 Proved vs assumed

| item | status |
|---|---|
| quadratic RSS expansion, optimal direction coefficient | **proved** |
| minimal RSS non-increasing under block addition | **proved** |
| normal equation from minimality | **proved** |
| strict-decrease iff (orthogonality criterion) | **proved** |
| "fitted R²" = `1 - RSS/TSS` rewriting | **not formalized**; the theorem is stated on RSS, which is the monotone quantity (TSS is constant across specifications) |
| existence of minimisers | **assumed** as hypotheses (`IsMinRSS`); for a rational quadratic this is provable but not needed |

---

## 4. §9 — geometric half-life

### 4.1 Informal statement

For survival `S(k) = (1-r)^k` with `0 < r < 1`:

* `S` is strictly decreasing in `k`;
* `S` eventually drops below `1/2`;
* therefore there is a **unique integer** `k*` with
  `S(k*) ≤ 1/2 < S(k*-1)`, i.e. the first index at which survival is at most one
  half; equivalently `S(k) ≤ 1/2 ↔ k* ≤ k`.

The rational logarithm `log(1/2)/log(1-r)` is deliberately avoided: over `Rat` the
value `(1-r)^{k*}` is in general **not** exactly `1/2`, so the correct provable
statement is the integer ceiling/floor characterisation (as the task allows).

### 4.2 Lean statements (verbatim)

```lean
def geom (r : Rat) (k : Nat) : Rat := (1 - r) ^ k

theorem pow_lt_pow_of_lt_one {t : Rat} (h0 : 0 < t) (h1 : t < 1) (k : Nat) :
    t ^ (k + 1) < t ^ k

theorem geom_step_lt {r : Rat} (h0 : 0 < r) (h1 : r < 1) (k : Nat) :
    geom r (k + 1) < geom r k

theorem geom_antitone {r : Rat} (h0 : 0 < r) (h1 : r < 1) {k j : Nat} (hkj : k ≤ j) :
    geom r j ≤ geom r k

theorem geom_strict_of_lt {r : Rat} (h0 : 0 < r) (h1 : r < 1) {k j : Nat} (hkj : k < j) :
    geom r j < geom r k

theorem rat_archimedean (x : Rat) : ∃ k : Nat, x ≤ (k : Rat)

theorem one_add_mul_le_pow (s : Rat) (hs : 0 ≤ s) (k : Nat) :
    1 + (k : Rat) * s ≤ (1 + s) ^ k

theorem geom_decay_exists {t : Rat} (h0 : 0 < t) (h1 : t < 1) :
    ∃ k : Nat, t ^ k ≤ 1/2

theorem geom_half_life (r : Rat) (h0 : 0 < r) (h1 : r < 1) :
    ∃ k : Nat, (geom r k ≤ 1/2 ∧ 1/2 < geom r (k - 1)) ∧
      ∀ j : Nat, (geom r j ≤ 1/2 ∧ 1/2 < geom r (j - 1)) → j = k

theorem geom_half_life_le_iff (r : Rat) (h0 : 0 < r) (h1 : r < 1) {kstar : Nat}
    (hk : geom r kstar ≤ 1/2 ∧ 1/2 < geom r (kstar - 1)) :
    ∀ k, geom r k ≤ 1/2 ↔ kstar ≤ k
```

The *existence* proof needs the Archimedean property of `Rat`, which is not in
core. It is proved via `Rat.ceil` (`rat_archimedean`), and the decay bound is
Bernoulli's inequality applied to `t = 1/(1+s)` with `s = (1-t)/t`:
`t^k = 1/(1+s)^k ≤ 1/(1+ks) ≤ 1/2` once `ks ≥ 1`.

The unique integer is *computed* by a bounded backward search from any known
witness `b` (no `Nat.find` in this core):

```lean
def firstBelow (r : Rat) : (b : Nat) → (1 - r) ^ b ≤ 1 / 2 → Nat
  | 0, _ => 0
  | b + 1, h => if h' : (1 - r) ^ b ≤ 1 / 2 then firstBelow r b h' else b + 1

theorem firstBelow_spec … : (1 - r) ^ (firstBelow r b h) ≤ 1 / 2
theorem firstBelow_le   … : firstBelow r b h ≤ b
theorem firstBelow_min  … : ∀ j, j < firstBelow r b h → ¬ ((1 - r) ^ j ≤ 1 / 2)
```

### 4.3 Proof sketch

`geom_step_lt` multiplies `(1-r)^k > 0` by `1-r < 1`. Monotonicity iterates it.
Existence: `geom_decay_exists` (Archimedean + Bernoulli + `one_div_pow`).
`firstBelow_spec/le/min` are structural inductions on the witness `b`; the `min`
case where `(1-r)^b > 1/2` uses antitonicity to rule out *every* smaller index.
Uniqueness in `geom_half_life` compares any other candidate `k` with `k*` by
trichotomy, using `geom_antitone` on both sides.

### 4.4 Proved vs assumed

| item | status |
|---|---|
| `S` strictly decreasing for `0 < r < 1` | **proved** |
| `S` eventually `≤ 1/2` | **proved** (Archimedean property of ℚ, via `ceil`) |
| unique integer half-life `S(k*) ≤ 1/2 < S(k*-1)` | **proved** |
| characterisation `S(k) ≤ 1/2 ↔ k* ≤ k` | **proved** |
| `(1-r)^{k*} = 1/2` exactly | **not claimed and false in general over ℚ** (would need `1/2` to be a power of `1-r`); the integer characterisation is the correct statement |
| continuous time / `Real` log | **not formalized** (no `Real` in core 4.36) |

---

## 5. §10 — sign test: exact null distribution and its resolution

### 5.1 Informal statement

A sample is `b : Fin n → Bool`, with `nSucc b` successes. The null model is the
uniform distribution on `{0,1}^n`; "probability" is `sumAll … / 2^n`, where
`sumAll` is the unweighted finite sum over all samples.

The task asked for the union-bound power statement
`P(majority) ≤ 1/2 + 2|eps|√n`. **Documented relaxation:** that statement needs a
square root and a tail bound over weighted sums; core 4.36 has neither `Real` nor
`Finset`. Following the task's explicit alternative ("prove the simpler exact
statement"), this round proves:

1. complementing the sample swaps successes and failures exactly
   (`nSucc (compl b) + nSucc b = n`);
2. **exact null**: for **odd** `n`, the number of samples with strictly more
   successes than failures is exactly `2^(n-1)`; i.e. the majority event has
   probability exactly `1/2`;
3. for **every** `n`, that count is at most `2^(n-1)` (even `n` has ties, which are
   the only discrepancy — so the sign test has size ≤ 1/2 and no level-α test below
   1/2 can be built from it);
4. an effect of size `eps = 1/n` shifts the expected number of successes by exactly
   `n·(1/n) = 1`, i.e. **one net success**; a strict majority is exactly
   "at least one net success" (`more b ↔ n + 1 ≤ 2·nSucc b`). One net success is
   itself produced by the fair coin (the majority event has probability 1/2 for odd
   `n`), so observing it does not certify an effect: with `n` samples the `1/n`
   effect is not resolvable by the counting argument.

This is deliberately a **modest, exact** claim; the asymptotic power bound is left
open and stated as such.

### 5.2 Lean statements (verbatim)

```lean
def nsum : (n : Nat) → (Fin n → Nat) → Nat
  | 0, _ => 0
  | n + 1, g => g 0 + nsum n (fun i => g i.succ)

def nSucc {n : Nat} (b : Fin n → Bool) : Nat := nsum n (fun i => if b i then 1 else 0)
def compl {n : Nat} (b : Fin n → Bool) : Fin n → Bool := fun i => !b i
def more  {n : Nat} (b : Fin n → Bool) : Prop := n < 2 * nSucc b
def less  {n : Nat} (b : Fin n → Bool) : Prop := 2 * nSucc b < n
def tie   {n : Nat} (b : Fin n → Bool) : Prop := 2 * nSucc b = n
def IsOdd (n : Nat) : Prop := ∃ m, n = 2 * m + 1

theorem nSucc_compl_add {n : Nat} (b : Fin n → Bool) :
    nSucc (compl b) + nSucc b = n

theorem more_compl_iff {n : Nat} (b : Fin n → Bool) : more (compl b) ↔ less b

theorem sumAll_partition (n : Nat) :
    sumAll n (fun b => (if more b then (1 : Rat) else 0) + (if less b then (1 : Rat) else 0)
        + (if tie b then (1 : Rat) else 0)) = (2 : Rat) ^ n

theorem sumAll_more_eq_less (n : Nat) :
    sumAll n (fun b => if more b then (1 : Rat) else 0)
      = sumAll n (fun b => if less b then (1 : Rat) else 0)

theorem sumAll_tie_eq_zero {n : Nat} (hodd : IsOdd n) :
    sumAll n (fun b => if tie b then (1 : Rat) else 0) = 0

theorem sign_test_null_odd {n : Nat} (hodd : IsOdd n) :
    2 * sumAll n (fun b => if more b then (1 : Rat) else 0) = (2 : Rat) ^ n

theorem sign_test_null_le_half (n : Nat) :
    2 * sumAll n (fun b => if more b then (1 : Rat) else 0) ≤ (2 : Rat) ^ n

theorem effect_one_over_n_excess (n : Nat) (hn : 0 < n) :
    (n : Rat) * (1 / (n : Rat)) = 1

theorem one_success_resolution {n : Nat} (b : Fin n → Bool) :
    more b ↔ n + 1 ≤ 2 * nSucc b
```

`sumAll` is the uniform sum over `Fin n → Bool`, defined by recursion on `n`
(`sumAll_succ` is definitional); `sumAll_const` gives
`sumAll n (fun _ => c) = 2^n * c`.

### 5.3 Proof sketch

`nSucc_compl_add` and the `bcons`/`compl_bcons` structure lemmas are inductions on
`n` with `Fin.cases`. `more_compl_iff` is `omega` on
`nSucc (compl b) = n - nSucc b`. `sumAll_comp` (complementing the sample does not
change the uniform sum) is an induction where the two branches swap, closing with
`Rat.add_comm`. `sumAll_more_eq_less` composes the two.
`sumAll_partition` says the three events partition the sample space; `sumAll_add`
splits the sum and `ind_partition` (a Nat trichotomy) gives the pointwise `1`.
`sumAll_tie_eq_zero` uses `IsOdd` to rule out `2s = n`. The two main theorems then
combine `2·M = M + F ≤ M + F + T = 2^n`, with equality for odd `n`.

### 5.4 Proved vs assumed

| item | status |
|---|---|
| complement swaps successes/failures | **proved** |
| `P(majority) = 1/2` for odd `n` (exact counting) | **proved** |
| `P(majority) ≤ 1/2` for all `n` | **proved** |
| `1/n` effect = one net success; not resolvable by counting | **proved** as stated |
| `P(majority) ≤ 1/2 + 2|eps|√n` (Hoeffding/union bound) | **not formalized** — documented relaxation (no `√`, no weighted tail sums) |
| nonuniform alternative distribution `p = 1/2 + eps` as a probability space | **not constructed**; the effect statement is arithmetic on the expected excess |

---

## 6. §11 — the random-selection null

### 6.1 Informal statement

A selection rule that chooses uniformly at random among `m` items cannot create a
selection differential: the expected value of the chosen item equals the population
mean, so the expected differential `E[v_chosen] - mean` is exactly zero. This is the
finite equal-weight sum identity `Σ_i (v_i - mean) = 0` and its probability-weighted
form `(1/m) Σ_i (v_i - mean) = 0`.

### 6.2 Lean statements (verbatim)

```lean
def selMean (m : Nat) (v : Fin m → Rat) : Rat := vsum m v / (m : Rat)

theorem vsum_const' (m : Nat) (c : Rat) : vsum m (fun _ => c) = (m : Rat) * c

theorem selection_differential_zero (m : Nat) (v : Fin m → Rat) (hm : (m : Rat) ≠ 0) :
    vsum m (fun i => v i - selMean m v) = 0

theorem expected_selection_differential_zero (m : Nat) (v : Fin m → Rat)
    (hm : (m : Rat) ≠ 0) :
    (1 / (m : Rat)) * vsum m (fun i => v i - selMean m v) = 0

theorem selection_uniform_expectation (m : Nat) (v : Fin m → Rat) (hm : (m : Rat) ≠ 0) :
    (1 / (m : Rat)) * vsum m v = selMean m v
```

### 6.3 Proof sketch

`vsum_sub` splits the sum; `vsum_const'` (induction, `Rat.natCast_add`) turns the
mean terms into `m * (Σv/m)`; `Rat.div_mul_cancel` cancels. The weighted forms are
immediate.

### 6.4 Proved vs assumed

| item | status |
|---|---|
| `Σ (v_i - mean) = 0` and weighted forms | **proved** |
| uniform distribution over `m` items as a probability space | **not constructed**; the equal-weight sum *is* the expectation |
| "selection differential" measured with finite samples | empirical, not formalized |

---

## 7. §12 — judge position interaction (2×2 balanced layout)

### 7.1 Informal statement

Two models, two positions, one score per cell. With a **balanced** layout (each
model judged in both positions) the pooled position main effect is the average of
the two within-model position effects. It can vanish while both within-model effects
are nonzero and of opposite sign — the formal counterpart of the measured
model × position interaction. A rational example is exhibited and verified.

### 7.2 Lean statements (verbatim)

```lean
structure Layout2 where
  a1 : Rat
  a2 : Rat
  b1 : Rat
  b2 : Rat

def withinA (l : Layout2) : Rat := l.a2 - l.a1
def withinB (l : Layout2) : Rat := l.b2 - l.b1
def pooledPosition (l : Layout2) : Rat := (withinA l + withinB l) / 2
def positionInteraction (l : Layout2) : Rat := withinA l - withinB l

theorem pooled_eq_mean_within (l : Layout2) :
    pooledPosition l = (withinA l + withinB l) / 2

theorem pooled_zero_of_opposite (l : Layout2) (h : withinA l = -withinB l) :
    pooledPosition l = 0

theorem opposite_both_nonzero (l : Layout2) (h : withinA l = -withinB l)
    (hA : withinA l ≠ 0) : withinA l ≠ 0 ∧ withinB l ≠ 0

theorem withinA_eq_pooled_add_interaction (l : Layout2) :
    withinA l = pooledPosition l + positionInteraction l / 2

def exampleLayout : Layout2 := { a1 := 1, a2 := 0, b1 := 0, b2 := 1 }

theorem example_withinA : withinA exampleLayout = -1
theorem example_withinB : withinB exampleLayout = 1
theorem example_pooled_zero : pooledPosition exampleLayout = 0

theorem example_opposite_nonzero_pooled_zero :
    withinA exampleLayout = -withinB exampleLayout
      ∧ withinA exampleLayout ≠ 0 ∧ withinB exampleLayout ≠ 0
      ∧ pooledPosition exampleLayout = 0
      ∧ positionInteraction exampleLayout ≠ 0

theorem pooled_zero_while_within_opposite (l : Layout2)
    (h : withinA l = -withinB l) (hA : withinA l ≠ 0) :
    pooledPosition l = 0 ∧ withinA l ≠ 0 ∧ withinB l ≠ 0 ∧ withinA l = -withinB l
```

The concrete example: model A scores `(1, 0)` in positions `(1, 2)`, model B scores
`(0, 1)`. Then `withinA = -1`, `withinB = +1` (nonzero, opposite), the pooled main
effect is `(−1 + 1)/2 = 0`, and the interaction `withinA − withinB = −2 ≠ 0`.

### 7.3 Proof sketch

`pooled_eq_mean_within` is `rfl` (the pooling is the definition). The rest is
`grind` over `Rat` after unfolding the four definitions; the example is decided by
`grind` on the numerals.

### 7.4 Proved vs assumed

| item | status |
|---|---|
| pooled effect = mean of within-model effects (balanced 2×2) | **proved** |
| zero pooled + nonzero opposite within-model effects | **proved** |
| explicit rational example | **proved** |
| interaction decomposition `withinA = pooled + interaction/2` | **proved** |
| mapping from a measured interaction to this model | empirical, not formalized |

---

## 8. Build result

### 8.1 Exact commands and result

```powershell
cd phoenix\build\tmp\lean_propagation_20261209
lake clean
lake build
```

```
⚠ [2/4] Built Main (4.3s)
...
Build completed successfully (4 jobs).
```

* **exit code: 0**
* clean wall time: **6.1 s** (`Main` 4.3 s)
* **0 errors**, 44 linter warnings: `if_pos/if_neg/dif_pos/dif_neg` deprecation
  aliases (24), unused `simp` arguments (14), unused variables (5), one
  "`simp` already closes the goal" (1). Style lints only, not proof failures.
* full log:
  [`logs/lake_build_broadened.log`](../../build/tmp/lean_propagation_20261209/logs/lake_build_broadened.log)

The warnings can be silenced with
`set_option linter.unusedSimpArgs false`; they were left visible so the build output
is unedited.

### 8.2 Versions

```
Lean (version 4.36.0, x86_64-w64-windows-gnu, commit 611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9, Release)
Lake version 5.0.0-src+611c117 (Lean version 4.36.0)
```

### 8.3 Exact theorem count

`grep -c '^theorem ' Main.lean` → **142**.

| § | lines in `Main.lean` | theorems |
|---|---|---|
| 0 finite sums | 25–65 | 2 |
| 1 common-mode confound | 66–223 | 10 |
| 2 AR(1) sufficiency | 224–274 | 4 |
| 3 re-entry hazard | 275–381 | 10 |
| 4 sample size / materiality | 382–451 | 2 |
| 5 topic-static content | 452–693 | 16 |
| 6 omitted-variable bias identity (vectors) | 694–859 | 12 |
| **7 general OVB in matrix form** | **860–1257** | **21** |
| **8 sequential R² monotonicity** | **1258–1622** | **17** |
| **9 geometric half-life** | **1623–1851** | **13** |
| **10 sign test** | **1852–2179** | **22** |
| **11 selection null** | **2180–2217** | **4** |
| **12 judge interaction** | **2218–2322** | **9** |
| | **total** | **142** |

= **56 pre-existing + 86 new**. (Three `instance` declarations —
`Decidable (more b)`, `Decidable (less b)`, `Decidable (tie b)` — are required by the
`if` in §10 and are not counted as theorems.) Definitions: 59 total (23 pre-existing
+ 36 new), structures 4 total (1 new: `Layout2`; pre-existing: `Obs`, `TopicStatic`,
`TPoint`). No line of sections 0–6 was modified; the new sections are appended.

### 8.4 Axiom audit

`Audit.lean` now prints the axioms of 62 theorems: the original 21 plus 41
representative new ones (every principal theorem of §7–§12). All lines are of the
form

```
'Propagation.sign_test_null_odd' depends on axioms: [propext, Classical.choice, Quot.sound]
```

No `sorryAx`, no `admit`, no project `axiom` declarations
(`grep 'sorry|admit|axiom ' Main.lean` → 0 hits). `Classical.choice` enters through
`Classical.em` in §8 and core decidability; it is not an extra mathematical
assumption. Full audit log:
[`logs/axioms_broadened.log`](../../build/tmp/lean_propagation_20261209/logs/axioms_broadened.log)
(62 lines, exit 0).

---

## 9. Proved vs assumed (whole round)

| item | status |
|---|---|
| `(X'X)v = X'(Xv)`, `(X'Z)γ = X'(Zγ)` double-sum interchange | **proved** |
| general matrix OVB formula and its single-column corollary | **proved** |
| scalar `betaHat_eq` as the `1×1` instance | **proved** |
| invertibility of `X'X` | **assumed** (`HasInverse`, explicit) |
| RSS quadratic expansion, optimal direction coefficient | **proved** |
| RSS non-increase under block addition; strict iff by orthogonality | **proved** |
| normal equation from minimality | **proved** |
| existence of least-squares minimisers | **assumed** as hypotheses |
| `S(k)=(1-r)^k` strictly decreasing, decays below `1/2` | **proved** |
| unique integer half-life and its `≤`-characterisation | **proved** |
| `(1-r)^{k*} = 1/2` exactly | **not claimed** (false in general over ℚ) |
| complement swaps successes/failures; exact null `1/2` (odd `n`) | **proved** |
| sign-test size `≤ 1/2` (all `n`); `1/n` effect = one net success | **proved** |
| Hoeffding/union-bound power bound | **not formalized** (documented relaxation) |
| random-selection expected differential `= 0` | **proved** |
| pooled position effect zero with opposite nonzero within-model effects | **proved** |
| probability spaces, expectations, distributions, CLT | **not formalized** |
| OLS/ridge fitting code, R²/AUC computation, train/test splits | **not formalized** |
| exposure denominator | **still not addressed** (data limitation) |

---

## 10. Mapping to the empirical claims

Reference documents are in `doc/v10.1/`.

| empirical claim | evidence in the notes | formal statement | caveat |
|---|---|---|---|
| **OVB**: omitting the board common mode biases the content coefficient; including it recovers `beta` | `hourly_propagation_20261201.md` §2.2, §5.3 (R² 0.404 → 0.150 when the board median is removed), §9.3; `propagation_expanded_20261209.md` | `ovb_matrix_formula`, `ovb_matrix_single`, `bias_identity_from_matrix_ovb` | Linear model with one included block and one omitted block; the empirical "board median" is a proxy. The theorem proves the algebraic decomposition, not the size of the empirical bias. |
| **Sequential R²**: adding a block cannot lower the fit; it helps iff the new block is not orthogonal to the residual | `propagation_expanded_20261209.md` ΔR²(content) = +0.0005 (1 h) / +0.0007 (6 h), CIs straddle 0; blocked regressions | `rss_add_block_le`, `rssDir_strict`, `rss_add_block_strict_iff`, `residual_orthogonal_of_min` | Stated on RSS (the monotone quantity), not on `R² = 1 - RSS/TSS`; "orthogonal to the residual span" is exactly `∃ g, r.(Zg) ≠ 0`. The magnitude of ΔR² remains empirical. |
| **Geometric half-life**: exponential decay with a well-defined half-life | `ai_memetics_transmission_20261205.md` (sim/retention half-lives per condition), `ai_memetics_transmission_20261205_prereg.md` §decay | `geom_step_lt`, `geom_antitone`, `geom_decay_exists`, `geom_half_life`, `geom_half_life_le_iff` | Constant per-period removal `r` only; the fitted decay is not asserted constant, and the rational-log form is replaced by the integer characterisation. |
| **Sign test / effect resolution**: a `1/n` effect is one success | `ai_memetics_transmission_20261205_prereg.md` §statistics (sign-test / selection-differential protocol) | `sign_test_null_odd`, `sign_test_null_le_half`, `effect_one_over_n_excess`, `one_success_resolution` | Exact null for odd `n`; the asymptotic power bound is not formalized. The claim is "not resolvable by counting", not "no effect exists". |
| **Selection null**: uniform random selection has zero selection differential | `ai_memetics_transmission_20261205_prereg.md` §148 (`selection differential = mean(selected) − mean(all 3)`) | `selection_differential_zero`, `expected_selection_differential_zero`, `selection_uniform_expectation` | The equal-weight sum is the expectation; no probability space is built. Any measured nonzero differential is then evidence *against* uniform random selection. |
| **Judge model × position interaction**: the pooled position main effect can be ~0 while within-model effects are large and opposite | `judge_factorial_20261209.md` §0 row 4 and §4.10: pooled position bias −0.113 [−0.138, −0.089] "but this is the average of opposite model signs"; the model×position interaction is reported as a design term | `pooled_eq_mean_within`, `pooled_zero_of_opposite`, `withinA_eq_pooled_add_interaction`, `example_opposite_nonzero_pooled_zero`, `pooled_zero_while_within_opposite` | The formal 2×2 layout is the *balanced* design with one score per cell; the measured interaction magnitude is empirical. The theorem shows the cancellation is forced by the balanced average, not a coincidence of the data. |

In one sentence: the machine-checked statements justify the **direction and the
cancellation logic** of the empirical readings — omission biases, added blocks only
help off the residual, exponential decay has a unique integer half-life, a `1/n`
effect is one success, uniform selection is null, and a balanced position average can
hide a large opposite-sign interaction — while all magnitudes remain empirical.

---

## 11. Limitations

1. **No probability theory.** Expectations, distributions, independence and tail
   bounds are not constructed. They enter as explicit hypotheses or as unweighted
   finite sums (`sumAll`, equal-weight `vsum`).
2. **Rationals, not reals.** Using `Rat` avoids `Real`/`Float` formalization; the
   algebraic identities are field identities valid over ℚ (and mathematically over
   ℝ), but `√n` and `log` are unavailable, which is why the sign-test power bound is
   replaced by the exact counting statement.
3. **Minimisers are hypotheses.** `IsMinRSS` is assumed rather than constructed;
   for a rational quadratic the existence is elementary but was not needed for the
   monotonicity statements.
4. **RSS, not R².** The theorems are stated on the residual sum of squares; the
   `TSS` normalisation is constant across nested specifications, so the monotonicity
   transfers, but that rewriting is not formalized.
5. **Half-life is integer and discrete.** The continuous `log(1/2)/log(1-r)` form is
   deliberately not claimed; `(1-r)^{k*} = 1/2` is generally false over ℚ.
6. **The `1/n` sign-test result is a resolution statement, not a power theorem.**
   The Hoeffding/union-bound form is out of reach of core 4.36 as used here.
7. **The judge layout is a 2×2 balanced design.** Larger layouts, unbalanced
   weights, and ordinal scores are not modelled; the formal example is rational, not
   a fitted effect.
8. **The exposure denominator remains unresolved**, as in the earlier rounds.

---

## 12. Reproduce

```powershell
# toolchain (already installed): Lean 4.36.0, bundled Std, no mathlib
$env:PATH = "E:\079\v6.0Alixander\phoenix\build\tmp\lean_propagation_20261209\_install\toolchain\lean-4.36.0-windows\bin;$env:PATH"

cd E:\079\v6.0Alixander\phoenix\build\tmp\lean_propagation_20261209
lake clean
lake build                     # exit 0, 142 theorems
lake env lean Audit.lean       # axiom audit, exit 0
```

`grep -c '^theorem ' Main.lean` → `142`.

---

## Appendix A — new theorem inventory (86)

**§7 matrix OVB (21).**
`vsum_succ_le`, `vsum_mul_left`, `vsum_mul_right`, `vsum_swap`, `mulVec_add`,
`mulVec_smul`, `xty_add`, `gram_apply`, `gramCross_apply`, `ovb_matrix_formula`,
`ovb_matrix_single`, `vsum_succ_len`, `bridge_Sxx`, `bridge_Sxf`, `bridge_Sxy`,
`bridge_Sxeps`, `gram_xcol`, `mat1_hasInverse`, `mulVec_xcol_vec1`,
`betaHat_eq_ols`, `bias_identity_from_matrix_ovb`.

**§8 sequential R² (17).**
`mul_self_nonneg`, `mul_self_pos`, `rat_div_pos`, `rat_div_nonneg`,
`rat_div_le_iff`, `rat_one_div_le_half`, `one_div_pow`, `vsum_sq_nonneg'`,
`vsum_sq_eq_zero'`, `rss_along`, `rssDir_min`, `rssDir_strict`, `rss_add_block_le`,
`mulVec_lin`, `orthogonality_core`, `residual_orthogonal_of_min`,
`rss_add_block_strict_iff`.

**§9 geometric half-life (13).**
`geom_zero`, `rat_archimedean`, `one_add_mul_le_pow`, `geom_decay_exists`,
`pow_lt_pow_of_lt_one`, `geom_step_lt`, `geom_antitone`, `geom_strict_of_lt`,
`firstBelow_spec`, `firstBelow_le`, `firstBelow_min`, `geom_half_life`,
`geom_half_life_le_iff`.

**§10 sign test (22).**
`nsum_succ`, `nSucc_bcons_false`, `nSucc_bcons_true`, `compl_bcons`, `nSucc_le`,
`nSucc_compl_add`, `more_compl_iff`, `sumAll_succ`, `sumAll_congr`, `sumAll_add`,
`sumAll_const`, `sumAll_zero`, `sumAll_nonneg`, `sumAll_comp`,
`sumAll_more_eq_less`, `ind_partition`, `sumAll_partition`, `sumAll_tie_eq_zero`,
`sign_test_null_odd`, `sign_test_null_le_half`, `effect_one_over_n_excess`,
`one_success_resolution`.

**§11 selection null (4).**
`vsum_const'`, `selection_differential_zero`,
`expected_selection_differential_zero`, `selection_uniform_expectation`.

**§12 judge interaction (9).**
`pooled_eq_mean_within`, `pooled_zero_of_opposite`, `opposite_both_nonzero`,
`withinA_eq_pooled_add_interaction`, `example_withinA`, `example_withinB`,
`example_pooled_zero`, `example_opposite_nonzero_pooled_zero`,
`pooled_zero_while_within_opposite`.

New definitions (36): `Vec`, `Mat`, `mulVec`, `gramCross`, `gram`, `xty`,
`HasInverse`, `ols`, `model`, `mat1`, `vec1`, `xcol`, `ycol`, `zcol`, `ecol`,
`rssGen`, `IsMinRSS`, `rssDir`, `tStar`, `geom`, `firstBelow`, `nsum`, `nSucc`,
`compl`, `bcons`, `IsOdd`, `more`, `less`, `tie`, `sumAll`, `selMean`, `Layout2`
(structure), `withinA`, `withinB`, `pooledPosition`, `positionInteraction`,
`exampleLayout`.

## Appendix B — build-log excerpt

```
⚠ [2/4] Built Main (4.3s)
warning: Main.lean:55:27: This simp argument is unused:
  Rat.add_comm
...
warning: Main.lean:2212:67: Variable name `hm` is not explicitly referenced.
...
Build completed successfully (4 jobs).
```

Full log: `build/tmp/lean_propagation_20261209/logs/lake_build_broadened.log`
(236 lines, 0 errors, 44 warnings). Audit log:
`build/tmp/lean_propagation_20261209/logs/axioms_broadened.log` (62 lines, exit 0).



