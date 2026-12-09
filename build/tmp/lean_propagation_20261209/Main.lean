/-
  v10.1 hourly-propagation theory: machine-checked core propositions.

  Toolchain: Lean 4.36.0 + bundled Std (NO mathlib).
  Build:     lake build   (from this directory)

  The 2026 Lean core is deliberately minimal: it ships `Rat`, `Nat`, `List`
  and the `simp`/`induction` tactics, but no typeclass-based algebra hierarchy
  (`Field`, `LinearOrderedField`, `Finset`, `ring`, `linarith`) and no mathlib.
  Every proposition below is therefore stated and proved concretely over
  `Rat` (the task explicitly allows "over Rat/Real-free arithmetic"), using
  only core Rat lemmas.  This keeps the development reproducible from a bare
  toolchain.

  Probabilistic notions (expectation, independence, sampling distributions)
  are encoded as explicit hypotheses, never postulated as axioms.  Each
  theorem's docstring states its assumptions; the accompanying markdown
  document lists proved-vs-assumed.
-/

import Std

namespace Propagation

/-! ## 0. Finite sample sums over `List`

  Core Lean 4.36 has no `Finset`, so the sample is a `List` and the sums are
  defined by recursion.  `lsum` is the additive fold; the two lemmas below are
  the only structural facts the regression algebra needs.
-/

/-- Sample point: content feature `x`, board common factor `f`, noise `e`. -/
structure Obs where
  x : Rat
  f : Rat
  e : Rat

/-- Additive fold over a list (core has no `Finset.sum`). -/
def lsum : List Rat → Rat
  | [] => 0
  | a :: l => a + lsum l

@[simp] theorem lsum_nil : lsum [] = 0 := rfl

@[simp] theorem lsum_cons (a : Rat) (l : List Rat) :
    lsum (a :: l) = a + lsum l := rfl

/-- `lsum` is additive over pointwise sums. -/
theorem lsum_map_add (d : List Obs) (u v : Obs → Rat) :
    lsum (d.map (fun o => u o + v o)) = lsum (d.map u) + lsum (d.map v) := by
  induction d with
  | nil => simp [Rat.add_zero]
  | cons o d ih =>
      simp only [List.map_cons, lsum_cons, ih]
      simp [Rat.add_assoc, Rat.add_comm, Rat.add_left_comm]

/-- Pulling a constant factor out of `lsum`. -/
theorem lsum_map_mul_left (a : Rat) (d : List Obs) (u : Obs → Rat) :
    lsum (d.map (fun o => a * u o)) = a * lsum (d.map u) := by
  induction d with
  | nil => simp
  | cons o d ih =>
      simp only [List.map_cons, lsum_cons, ih]
      rw [Rat.mul_add]

/-! ## 1. Common-mode confound

  Model (all variables centred, so no intercept):
      y_i = beta * x_i + gamma * f_i + eps_i
  where `x_i` is the content feature, `f_i` a board-level common factor and
  `eps_i` noise.  The short regression of `y` on `x` alone has slope
      beta_hat = (sum_i x_i y_i) / (sum_i x_i^2).
  Substituting the model gives
      beta_hat = beta + gamma * Sxf/Sxx + Sxeps/Sxx.
  `Sxf != 0` is the sample covariance of `x` and `f` (correlation, since the
  variables are centred).  The *systematic* part `expectedBetaHat` is what the
  expectation of `beta_hat` equals when the noise is mean-zero
  (`Sxeps = 0`, i.e. E[eps | x] = 0); it differs from `beta` whenever
  `gamma != 0` and `Sxf != 0`.  A long regression on `(x, f)` recovers `beta`
  exactly under the same mean-zero noise condition and a non-degenerate design.
-/

/-- `Sxx d = sum_i x_i^2`. -/
def Sxx (d : List Obs) : Rat := lsum (d.map (fun o => o.x * o.x))

/-- `Sxf d = sum_i x_i f_i`, the covariance numerator. -/
def Sxf (d : List Obs) : Rat := lsum (d.map (fun o => o.x * o.f))

/-- `Sff d = sum_i f_i^2`. -/
def Sff (d : List Obs) : Rat := lsum (d.map (fun o => o.f * o.f))

/-- `Sxy beta gamma d = sum_i x_i y_i`. -/
def Sxy (β γ : Rat) (d : List Obs) : Rat :=
  lsum (d.map (fun o => o.x * (β * o.x + γ * o.f + o.e)))

/-- `Sfy beta gamma d = sum_i f_i y_i`. -/
def Sfy (β γ : Rat) (d : List Obs) : Rat :=
  lsum (d.map (fun o => o.f * (β * o.x + γ * o.f + o.e)))

/-- Noise-content cross-product. -/
def Sxeps (d : List Obs) : Rat := lsum (d.map (fun o => o.x * o.e))

/-- Noise-common-factor cross-product. -/
def Sfeps (d : List Obs) : Rat := lsum (d.map (fun o => o.f * o.e))

/-- OLS slope of `y` on `x` alone (the omitted-variable estimator). -/
def betaHat (β γ : Rat) (d : List Obs) : Rat := Sxy β γ d / Sxx d

/-- Gram determinant of the two-regressor design. -/
def det (d : List Obs) : Rat := Sxx d * Sff d - Sxf d * Sxf d

/-- Long-regression slope on `x` when `f` is included. -/
def betaHat2 (β γ : Rat) (d : List Obs) : Rat :=
  (Sff d * Sxy β γ d - Sxf d * Sfy β γ d) / det d

/-- The noise-free systematic part of the short-regression slope. -/
def expectedBetaHat (β γ : Rat) (d : List Obs) : Rat :=
  β + γ * Sxf d / Sxx d

/-- Auxiliary commutativity lemma: core 4.36 lacks `Rat.mul_left_comm`. -/
theorem rat_mul_left_comm (a b c : Rat) : a * (b * c) = b * (a * c) := by
  rw [← Rat.mul_assoc, Rat.mul_comm a b, Rat.mul_assoc]

/-- A product of nonzero rationals is nonzero. -/
theorem rat_mul_ne_zero {a b : Rat} (ha : a ≠ 0) (hb : b ≠ 0) : a * b ≠ 0 := by
  intro h
  rcases Rat.mul_eq_zero.mp h with h' | h'
  · exact ha h'
  · exact hb h'

/-- `a + (-a + b) = b`. -/
theorem rat_add_neg_add (a b : Rat) : a + (-a + b) = b := by
  rw [← Rat.add_assoc, Rat.add_neg_cancel, Rat.zero_add]

theorem Sxy_eq {d : List Obs} {β γ : Rat} :
    Sxy β γ d = β * Sxx d + γ * Sxf d + Sxeps d := by
  simp only [Sxy, Sxx, Sxf, Sxeps]
  have hmap :
      d.map (fun o => o.x * (β * o.x + γ * o.f + o.e)) =
      d.map (fun o => (β * (o.x * o.x) + γ * (o.x * o.f)) + o.x * o.e) := by
    apply List.map_congr_left
    intro o _
    simp [Rat.mul_add, Rat.add_mul, Rat.mul_assoc, Rat.mul_comm, rat_mul_left_comm]
  rw [hmap, lsum_map_add, lsum_map_add, lsum_map_mul_left, lsum_map_mul_left]

theorem Sfy_eq {d : List Obs} {β γ : Rat} :
    Sfy β γ d = β * Sxf d + γ * Sff d + Sfeps d := by
  simp only [Sfy, Sxf, Sff, Sfeps]
  have hmap :
      d.map (fun o => o.f * (β * o.x + γ * o.f + o.e)) =
      d.map (fun o => (β * (o.x * o.f) + γ * (o.f * o.f)) + o.f * o.e) := by
    apply List.map_congr_left
    intro o _
    simp [Rat.mul_add, Rat.add_mul, Rat.mul_assoc, Rat.mul_comm, rat_mul_left_comm]
  rw [hmap, lsum_map_add, lsum_map_add, lsum_map_mul_left, lsum_map_mul_left]

/-- **Omitted-variable bias, exact identity.**
  Under `y = beta*x + gamma*f + eps`, the short-regression slope equals
  `beta + gamma*Sxf/Sxx + Sxeps/Sxx`.  The first two terms are the bias due to
  the omitted common factor; the last is the sampling noise term. -/
theorem betaHat_eq {d : List Obs} {β γ : Rat} (hSxx : Sxx d ≠ 0) :
    betaHat β γ d = β + γ * Sxf d / Sxx d + Sxeps d / Sxx d := by
  rw [betaHat, Sxy_eq]
  change (β * Sxx d + γ * Sxf d + Sxeps d) * (Sxx d)⁻¹ =
      β + γ * Sxf d * (Sxx d)⁻¹ + Sxeps d * (Sxx d)⁻¹
  rw [Rat.add_mul, Rat.add_mul]
  rw [Rat.mul_assoc β (Sxx d) (Sxx d)⁻¹, Rat.mul_inv_cancel (Sxx d) hSxx,
    Rat.mul_one]

/-- Split `beta_hat` into systematic bias plus mean-zero noise. -/
theorem betaHat_eq_expected_add_noise {d : List Obs} {β γ : Rat}
    (hSxx : Sxx d ≠ 0) :
    betaHat β γ d = expectedBetaHat β γ d + Sxeps d / Sxx d := by
  rw [betaHat_eq hSxx, expectedBetaHat]

/-- **The confound is real.**  If the common factor loads (`gamma != 0`) and is
  correlated with the content feature (`Sxf != 0`), then the systematic part of
  the omitted-variable estimator differs from `beta`.  Hence with mean-zero
  noise (`Sxeps = 0`, an explicit hypothesis standing in for E[eps|x]=0),
  `E[beta_hat] != beta`. -/
theorem omitted_variable_estimator_biased {d : List Obs} {β γ : Rat}
    (hγ : γ ≠ 0) (hxf : Sxf d ≠ 0) (hSxx : Sxx d ≠ 0) :
    expectedBetaHat β γ d ≠ β := by
  intro h
  have hzero : γ * Sxf d / Sxx d = 0 := by
    have := congrArg (fun z => z - β) h
    rw [expectedBetaHat, Rat.add_comm β (γ * Sxf d / Sxx d),
      Rat.add_sub_cancel, Rat.sub_self] at this
    exact this
  have hmul : γ * Sxf d = 0 := by
    have := congrArg (fun z => z * Sxx d) hzero
    rwa [Rat.div_mul_cancel hSxx, Rat.zero_mul] at this
  exact rat_mul_ne_zero hγ hxf hmul

/-- With the common factor included, the long regression recovers `beta`
  exactly, provided the design is non-degenerate (`det != 0`) and the noise is
  orthogonal to both regressors (`Sxeps = 0`, `Sfeps = 0`, the formal stand-in
  for E[eps | x, f] = 0). -/
theorem two_regressor_recovers {d : List Obs} {β γ : Rat}
    (hdet : det d ≠ 0) (hx : Sxeps d = 0) (hf : Sfeps d = 0) :
    betaHat2 β γ d = β := by
  rw [betaHat2, Sxy_eq, Sfy_eq, hx, hf]
  simp only [Rat.add_zero]
  have hnum :
      Sff d * (β * Sxx d + γ * Sxf d) - Sxf d * (β * Sxf d + γ * Sff d)
        = β * det d := by
    simp [det, Rat.mul_add, Rat.add_mul, Rat.mul_assoc, Rat.mul_comm,
      rat_mul_left_comm, Rat.sub_eq_add_neg, Rat.neg_add, Rat.mul_neg,
      Rat.neg_mul, Rat.add_assoc, Rat.add_comm, Rat.add_left_comm,
      Rat.add_neg_cancel, Rat.zero_add]
    exact rat_add_neg_add _ _
  rw [hnum]
  exact Rat.mul_div_cancel hdet

/-- When the design is orthogonal (`Sxf = 0`) the short regression is unbiased
  (up to the mean-zero noise term).  This delimits "in general" in the theorem
  above. -/
theorem short_regression_unbiased_of_orthogonal {d : List Obs} {β γ : Rat}
    (hSxx : Sxx d ≠ 0) (hxf : Sxf d = 0) (hxe : Sxeps d = 0) :
    betaHat β γ d = β := by
  rw [betaHat_eq hSxx, hxf, hxe]
  simp [Rat.div_def, Rat.zero_mul, Rat.add_zero]

/-! ## 2. Sufficiency of heat history

  AR(1)-style update `h_{t+1} = rho * h_t + s_t`.  The content effect is `s_t`.
  The formal statement of "s_t is independent of content x" is: for a fixed
  starting state, `s_t` is the *same* for every content value `x` (a
  deterministic stand-in for distributional independence; the probabilistic
  independence itself is an assumption, not proved here).

  Consequence: the increment `h_{t+1} - h_t = (rho - 1) h_t + s_t` is constant
  in `x`, so the conditional law of `h_{t+1}` given `h_t` does not depend on
  content.  Conversely, if `s_t` does depend on content, so does the increment:
  the assumption is not vacuous.
-/

/-- One AR(1) step. -/
def ar1Step (ρ h s : Rat) : Rat := ρ * h + s

/-- Increment decomposition. -/
theorem ar1_increment (ρ h s : Rat) :
    ar1Step ρ h s - h = (ρ - 1) * h + s := by
  simp [ar1Step, Rat.sub_eq_add_neg, Rat.add_mul, Rat.neg_mul,
    Rat.add_assoc, Rat.add_comm, Rat.add_left_comm]

/-- If the content-driven term is content-invariant, then so is the increment. -/
theorem ar1_increment_content_invariant {X : Type}
    (ρ h : Rat) (s : X → Rat) (x0 : X) (hs : ∀ x, s x = s x0) :
    ∀ x, ar1Step ρ h (s x) - h = ar1Step ρ h (s x0) - h := by
  intro x
  rw [hs x]

/-- The next state itself is content-invariant given the current state. -/
theorem ar1_next_content_invariant {X : Type}
    (ρ h : Rat) (s : X → Rat) (x0 : X) (hs : ∀ x, s x = s x0) :
    ∀ x, ar1Step ρ h (s x) = ar1Step ρ h (s x0) := by
  intro x
  rw [hs x]

/-- Conversely, a content-dependent innovation makes the increment
  content-dependent.  So "history is sufficient" is exactly the claim that the
  innovation does not depend on content. -/
theorem ar1_increment_depends_on_content {X : Type}
    (ρ h : Rat) (s : X → Rat) (x0 x : X) (hne : s x ≠ s x0) :
    ar1Step ρ h (s x) - h ≠ ar1Step ρ h (s x0) - h := by
  rw [ar1_increment, ar1_increment]
  intro hc
  apply hne
  -- cancel the common `(rho - 1) * h` on the left
  have := congrArg (fun z => z + -((ρ - 1) * h)) hc
  simpa [Rat.add_assoc, Rat.add_comm, Rat.add_left_comm, Rat.add_neg_cancel,
    Rat.add_zero] using this

/-! ## 3. Re-entry hazard

  Discrete hazards `0 <= h_k <= 1`.  The survival function is `S(0) = 1`,
  `S(k+1) = S(k) * (1 - h_k)` -- exactly `prod_{j<k} (1 - h_j)`.  It is
  non-negative, at most one, non-increasing; it is strictly decreasing when
  every hazard lies strictly between zero and one; and a constant hazard gives
  the geometric survival `(1 - h)^k`.
-/

/-- Survival through `k` discrete periods. -/
def survival (h : Nat → Rat) : Nat → Rat
  | 0 => 1
  | k + 1 => survival h k * (1 - h k)

@[simp] theorem survival_zero (h : Nat → Rat) : survival h 0 = 1 := rfl

@[simp] theorem survival_succ (h : Nat → Rat) (k : Nat) :
    survival h (k + 1) = survival h k * (1 - h k) := rfl

theorem rat_zero_lt_one : (0 : Rat) < 1 := by decide

theorem rat_zero_le_one : (0 : Rat) ≤ 1 := Rat.le_of_lt rat_zero_lt_one

/-- `0 <= 1 - h` when `h <= 1`. -/
theorem one_sub_nonneg {h : Rat} (hh : h ≤ 1) : 0 ≤ 1 - h :=
  (Rat.le_iff_sub_nonneg h 1).mp hh

/-- `1 - h <= 1` when `0 <= h`. -/
theorem one_sub_le_one {h : Rat} (hh : 0 ≤ h) : 1 - h ≤ 1 := by
  rw [Rat.sub_right_le_iff_le_add, Rat.le_iff_sub_nonneg]
  have : (1 + h) - 1 = h := by rw [Rat.add_comm, Rat.add_sub_cancel]
  rw [this]
  exact hh

/-- `S(k) >= 0`. -/
theorem survival_nonneg (h : Nat → Rat) (h0 : ∀ j, 0 ≤ h j) (h1 : ∀ j, h j ≤ 1) :
    ∀ k, 0 ≤ survival h k := by
  intro k
  induction k with
  | zero => exact rat_zero_le_one
  | succ k ih =>
      rw [survival_succ]
      exact Rat.mul_nonneg ih (one_sub_nonneg (h1 k))

/-- `S(k) <= 1`. -/
theorem survival_le_one (h : Nat → Rat) (h0 : ∀ j, 0 ≤ h j) (h1 : ∀ j, h j ≤ 1) :
    ∀ k, survival h k ≤ 1 := by
  intro k
  induction k with
  | zero => simp
  | succ k ih =>
      rw [survival_succ]
      have hnn : 0 ≤ survival h k := survival_nonneg h h0 h1 k
      have hstep : 0 ≤ 1 - h k := one_sub_nonneg (h1 k)
      calc
        survival h k * (1 - h k) ≤ 1 * (1 - h k) :=
          Rat.mul_le_mul_of_nonneg_right ih hstep
        _ ≤ 1 * 1 := Rat.mul_le_mul_of_nonneg_left (one_sub_le_one (h0 k)) rat_zero_le_one
        _ = 1 := by rw [Rat.mul_one]

/-- `S(k)` lies in `[0,1]`. -/
theorem survival_bounds (h : Nat → Rat) (h0 : ∀ j, 0 ≤ h j) (h1 : ∀ j, h j ≤ 1)
    (k : Nat) : 0 ≤ survival h k ∧ survival h k ≤ 1 :=
  ⟨survival_nonneg h h0 h1 k, survival_le_one h h0 h1 k⟩

/-- `S` is non-increasing: `S(k+1) <= S(k)`. -/
theorem survival_antitone (h : Nat → Rat) (h0 : ∀ j, 0 ≤ h j) (h1 : ∀ j, h j ≤ 1) :
    ∀ k, survival h (k + 1) ≤ survival h k := by
  intro k
  rw [survival_succ]
  calc
    survival h k * (1 - h k) ≤ survival h k * 1 :=
      Rat.mul_le_mul_of_nonneg_left (one_sub_le_one (h0 k))
        (survival_nonneg h h0 h1 k)
    _ = survival h k := Rat.mul_one _

/-- `S` is strictly decreasing when every hazard is strictly positive and
  strictly below one. -/
theorem survival_strict_antitone (h : Nat → Rat)
    (hpos : ∀ j, 0 < h j) (hlt : ∀ j, h j < 1) (k : Nat) :
    survival h (k + 1) < survival h k := by
  have hspos : ∀ j, 0 < survival h j := by
    intro j
    induction j with
    | zero => exact rat_zero_lt_one
    | succ j ih =>
        rw [survival_succ]
        exact Rat.mul_pos ih ((Rat.lt_iff_sub_pos (h j) 1).mp (hlt j))
  rw [survival_succ]
  have hlt1 : 1 - h k < 1 := by
    rw [Rat.sub_lt_iff, Rat.lt_iff_sub_pos]
    have : (1 + h k) - 1 = h k := by rw [Rat.add_comm, Rat.add_sub_cancel]
    rw [this]
    exact hpos k
  calc
    survival h k * (1 - h k) < survival h k * 1 :=
      Rat.mul_lt_mul_of_pos_left hlt1 (hspos k)
    _ = survival h k := Rat.mul_one _

/-- Constant hazard `h` gives geometric survival `(1-h)^k`. -/
theorem survival_geometric (r : Rat) (k : Nat) :
    survival (fun _ => r) k = (1 - r) ^ k := by
  induction k with
  | zero => simp
  | succ k ih =>
      rw [survival_succ, ih, Rat.pow_succ]

/-! ## 4. Sample size and sign stability (optional proposition)

  The CI half-width is `w_n = z * sigma / sqrt(n)`, characterised without
  `sqrt` by `w_n * w_n * n = c * c` (with `c = z * sigma`).  It decreases in
  `n`.  A materiality gate is a function of the point estimate only, so no
  sample size turns a sub-threshold observed effect into a material one:
  statistical significance and material significance are different gates.
-/

/-- **CI half-width decreases with `n`.**  `w n` is any positive sequence with
  `w n * w n * n = c * c` (the square of `c / sqrt n`).  Then `w (n+1) < w n`
  for every `n >= 1`.  This is the machine-checked content of "1/sqrt(n) is
  decreasing" without needing a real square root. -/
theorem ci_halfwidth_decreases
    (c : Rat) (w : Nat → Rat)
    (hwpos : ∀ n, 0 < w n)
    (hsq : ∀ n, w n * w n * (n : Rat) = c * c) :
    ∀ n : Nat, 1 ≤ n → w (n + 1) < w n := by
  intro n hn
  have hnpos_nat : 0 < n := Nat.lt_of_lt_of_le Nat.zero_lt_one hn
  have hnpos : (0 : Rat) < (n : Rat) := Rat.natCast_pos.mpr hnpos_nat
  have hcast : ((n + 1 : Nat) : Rat) = (n : Rat) + 1 := by
    rw [Rat.natCast_add]
    simp
  have hsqn : w n * w n * (n : Rat) = c * c := hsq n
  have hsqn1 : w (n + 1) * w (n + 1) * ((n : Rat) + 1) = c * c := by
    simpa [hcast] using hsq (n + 1)
  -- Prove `w(n+1) < w n` by showing `w n ≤ w(n+1)` is impossible.
  apply Rat.not_le.mp
  intro hle
  have hnn : 0 ≤ w n := Rat.le_of_lt (hwpos n)
  have hnn1 : 0 ≤ w (n + 1) := Rat.le_of_lt (hwpos (n + 1))
  have hsqle : w n * w n ≤ w (n + 1) * w (n + 1) := by
    have h1 : w n * w n ≤ w (n + 1) * w n :=
      Rat.mul_le_mul_of_nonneg_right hle hnn
    have h2 : w (n + 1) * w n ≤ w (n + 1) * w (n + 1) :=
      Rat.mul_le_mul_of_nonneg_left hle hnn1
    exact Rat.le_trans h1 h2
  have hmul : w n * w n * (n : Rat) ≤ w (n + 1) * w (n + 1) * (n : Rat) :=
    Rat.mul_le_mul_of_nonneg_right hsqle (Rat.le_of_lt hnpos)
  rw [hsqn] at hmul
  have hltn : (n : Rat) < (n : Rat) + 1 := by
    rw [Rat.lt_iff_sub_pos]
    have hsub : ((n : Rat) + 1) - (n : Rat) = 1 := by
      rw [Rat.add_comm, Rat.add_sub_cancel]
    rw [hsub]
    exact rat_zero_lt_one
  have hlt : w (n + 1) * w (n + 1) * (n : Rat) <
      w (n + 1) * w (n + 1) * ((n : Rat) + 1) :=
    Rat.mul_lt_mul_of_pos_left hltn
      (Rat.mul_pos (hwpos (n + 1)) (hwpos (n + 1)))
  rw [hsqn1] at hlt
  exact (Rat.not_lt.mpr hmul) hlt

/-- **Materiality is not a sample-size property.**  If the observed effect `δ`
  is below a fixed materiality threshold `τ`, then no number of samples makes
  it cross that threshold; increasing `n` shrinks the interval around `δ` but
  cannot move `δ`.  (The sign-test / p-value layer is a distributional
  assumption and is deliberately not formalized here.) -/
theorem materiality_gate_independent_of_n
    (δ τ : Rat) (hδ : Rat.abs δ < τ) :
    ∀ _n : Nat, ¬ τ ≤ Rat.abs δ := by
  intro _n hle
  exact (Rat.not_le.mpr hδ) hle

end Propagation


namespace Propagation

/-! ## 5. Topic-static content: rank deficiency and non-identification

  The re-entry probe (Part 1) fits a topic-static content block `C` jointly with
  a history/platform block.  This section formalises why the content coefficient
  cannot be identified once a free topic intercept is present, and what the
  identifying normalisation buys.

  Setup.  `n` observations, `k` topics, `p` content features.  Observation `i`
  belongs to topic `s.topic i`.  The content of topic `t` on feature `j` is
  `s.M t j`; because content is topic-static, the design block is

      C i j = M (topic i) j ,

  i.e. `C = D * M` where `D` is the `n x k` topic-dummy matrix.  The fitted
  value of coefficients `(beta, gamma)` is

      fit beta gamma i = beta (topic i) + sum_j M (topic i) j * gamma j
                       = (D beta)_i + (C gamma)_i .

  Everything is over `Rat`; no mathlib, no matrix library.  The finite sum is
  defined by recursion on `Fin n`, exactly as the rest of this development.
-/


/-! ### 5.0 Finite sums over `Fin` -/

/-- Sum of `g` over `Fin n`, by recursion (core has no `Finset.sum`). -/
def vsum : (n : Nat) → (Fin n → Rat) → Rat
  | 0, _ => 0
  | n + 1, g => g 0 + vsum n (fun i => g i.succ)

@[simp] theorem vsum_zero (n : Nat) :
    vsum n (fun _ => (0 : Rat)) = 0 := by
  induction n with
  | zero => rfl
  | succ n ih => simp only [vsum, ih, Rat.add_zero]

theorem vsum_congr (n : Nat) {a b : Fin n → Rat} (h : ∀ i, a i = b i) :
    vsum n a = vsum n b := by
  induction n with
  | zero => rfl
  | succ n ih =>
      have h' := ih (fun i => h i.succ)
      simp only [vsum, h 0, h']

theorem vsum_add (n : Nat) (a b : Fin n → Rat) :
    vsum n (fun i => a i + b i) = vsum n a + vsum n b := by
  induction n with
  | zero => rw [vsum, vsum, vsum, Rat.add_zero]
  | succ n ih =>
      have ih' := ih (fun i => a i.succ) (fun i => b i.succ)
      simp only [vsum, ih']
      simp [Rat.add_assoc, Rat.add_comm, Rat.add_left_comm]

theorem vsum_neg (n : Nat) (a : Fin n → Rat) :
    vsum n (fun i => -a i) = -vsum n a := by
  induction n with
  | zero => rfl
  | succ n ih =>
      have ih' := ih (fun i => a i.succ)
      simp only [vsum, ih', Rat.neg_add]

theorem vsum_sub (n : Nat) (a b : Fin n → Rat) :
    vsum n (fun i => a i - b i) = vsum n a - vsum n b := by
  have h : (fun i => a i - b i) = (fun i => a i + -b i) := by
    funext i; rw [Rat.sub_eq_add_neg]
  rw [h, vsum_add, vsum_neg, Rat.sub_eq_add_neg]

/-! ### 5.1 Elementary `Rat` facts the core does not ship -/

theorem rat_neg_inj {a b : Rat} (h : -a = -b) : a = b := by
  have := congrArg (fun x => -x) h
  simpa [Rat.neg_neg] using this

theorem rat_zero_sub (a : Rat) : 0 - a = -a := by
  rw [Rat.sub_eq_add_neg, Rat.zero_add]

theorem rat_eq_neg_of_add_eq_zero {a b : Rat} (h : a + b = 0) : a = -b := by
  have h2 : a + b - b = 0 - b := by rw [h]
  rwa [Rat.add_sub_cancel, rat_zero_sub] at h2

theorem rat_sub_eq_zero {a b : Rat} (h : a - b = 0) : a = b := by
  have h2 : a - b + b = 0 + b := by rw [h]
  rwa [Rat.sub_add_cancel, Rat.zero_add] at h2

/-! ### 5.2 Topic-static content as `C = D M` -/

/-- A topic-static content design: `topic i` is observation `i`'s topic,
`M t j` is topic `t`'s value on content feature `j`. -/
structure TopicStatic (n k p : Nat) where
  topic : Fin n → Fin k
  M : Fin k → Fin p → Rat

/-- `absorb M gamma t = sum_j M t j * gamma j`, the topic-level content score. -/
def absorb {n k p : Nat} (s : TopicStatic n k p) (γ : Fin p → Rat) : Fin k → Rat :=
  fun t => vsum p (fun j => s.M t j * γ j)

/-- The content block evaluated on observation `i`: `(C gamma)_i`. -/
def content {n k p : Nat} (s : TopicStatic n k p) (γ : Fin p → Rat) (i : Fin n) : Rat :=
  absorb s γ (s.topic i)

/-- The fitted value `(D beta)_i + (C gamma)_i`. -/
def fit {n k p : Nat} (s : TopicStatic n k p) (β : Fin k → Rat) (γ : Fin p → Rat)
    (i : Fin n) : Rat :=
  β (s.topic i) + content s γ i

/-- Residual sum of squares of the coefficient pair `(beta, gamma)` on outcome `y`. -/
def rss {n k p : Nat} (s : TopicStatic n k p) (y : Fin n → Rat)
    (β : Fin k → Rat) (γ : Fin p → Rat) : Rat :=
  vsum n (fun i => (y i - fit s β γ i) * (y i - fit s β γ i))

theorem absorb_add {n k p : Nat} (s : TopicStatic n k p) (a b : Fin p → Rat) :
    absorb s (fun j => a j + b j) = fun t => absorb s a t + absorb s b t := by
  funext t
  unfold absorb
  have h : (fun j => s.M t j * (a j + b j)) =
      (fun j => s.M t j * a j + s.M t j * b j) := by
    funext j; rw [Rat.mul_add]
  rw [h, vsum_add]

theorem absorb_neg {n k p : Nat} (s : TopicStatic n k p) (a : Fin p → Rat) :
    absorb s (fun j => -a j) = fun t => -absorb s a t := by
  funext t
  unfold absorb
  have h : (fun j => s.M t j * -a j) = (fun j => -(s.M t j * a j)) := by
    funext j; rw [Rat.mul_neg]
  rw [h, vsum_neg]

theorem absorb_sub {n k p : Nat} (s : TopicStatic n k p) (a b : Fin p → Rat) :
    absorb s (fun j => a j - b j) = fun t => absorb s a t - absorb s b t := by
  funext t
  unfold absorb
  have h : (fun j => s.M t j * (a j - b j)) =
      (fun j => s.M t j * a j - s.M t j * b j) := by
    funext j
    rw [Rat.sub_eq_add_neg, Rat.mul_add, Rat.mul_neg, Rat.sub_eq_add_neg]
  rw [h, vsum_sub]

/-! ### 5.3 Constructive non-uniqueness (the rank-deficiency statement) -/

/-- **The absorbing shift.**  Adding the topic-level content score `M gamma` to
the topic intercept and setting the content coefficient to zero leaves every
fitted value unchanged.  This is the constructive `D beta + C gamma =
D (beta + M gamma)` identity. -/
theorem fit_absorb {n k p : Nat} (s : TopicStatic n k p) (β : Fin k → Rat)
    (γ : Fin p → Rat) (i : Fin n) :
    fit s β γ i = fit s (fun t => β t + absorb s γ t) (fun _ => 0) i := by
  unfold fit content
  have h0 : absorb s (fun _ => (0 : Rat)) = fun _ => 0 := by
    funext t
    unfold absorb
    simpa [Rat.mul_zero] using vsum_zero p
  rw [h0, Rat.add_zero]

/-- **Non-identification, for any outcome `y`.**  For every coefficient pair
`(beta, gamma)` with `gamma != 0` there is a second, different pair
`(beta + M gamma, 0)` with the same fitted values, hence the same residual sum
of squares against *any* `y`.  The OLS coefficient on the content block is
therefore not identified. -/
theorem content_coefficient_not_identified {n k p : Nat} (s : TopicStatic n k p)
    (β : Fin k → Rat) (γ : Fin p → Rat) (hγ : γ ≠ fun _ => 0) (y : Fin n → Rat) :
    ∃ β' : Fin k → Rat,
      (∀ i, fit s β γ i = fit s β' (fun _ => 0) i) ∧
      (β, γ) ≠ (β', (fun _ => (0 : Rat))) ∧
      rss s y β γ = rss s y β' (fun _ => (0 : Rat)) := by
  refine ⟨fun t => β t + absorb s γ t, ?_, ?_, ?_⟩
  · intro i; exact fit_absorb s β γ i
  · intro h
    apply hγ
    simpa using congrArg Prod.snd h
  · unfold rss
    apply vsum_congr
    intro i
    exact congrArg (fun z => (y i - z) * (y i - z)) (fit_absorb s β γ i)

/-! ### 5.4 The kernel is exactly the graph of `-M` (rank deficiency `p`) -/

/-- Every topic is observed at least once, so the topic-dummy matrix has full
column rank `k`. -/
def AllObserved {n k p : Nat} (s : TopicStatic n k p) : Prop :=
  ∀ t : Fin k, ∃ i : Fin n, s.topic i = t

/-- **Exact kernel.**  If every topic is observed, the coefficient pairs that
fit zero are exactly `(-M gamma, gamma)`.  The kernel is therefore the graph of
the linear map `gamma |-> -M gamma`, an injective copy of `Rat^p`; with
`rank(D) = k` this is the rank deficiency `p` of the design `[D C]`. -/
theorem kernel_exact {n k p : Nat} (s : TopicStatic n k p) (hobs : AllObserved s)
    (β : Fin k → Rat) (γ : Fin p → Rat) :
    (∀ i, fit s β γ i = 0) ↔ β = fun t => -absorb s γ t := by
  constructor
  · intro h
    funext t
    obtain ⟨i, hi⟩ := hobs t
    have hz := h i
    unfold fit content at hz
    rw [hi] at hz
    exact rat_eq_neg_of_add_eq_zero hz
  · intro hβ i
    unfold fit content
    have hb : β (s.topic i) = -absorb s γ (s.topic i) := congrFun hβ (s.topic i)
    rw [hb, Rat.neg_add_cancel]

/-- **The kernel contains a `p`-dimensional linear copy of content space.**
`gamma |-> (-M gamma, gamma)` maps into the kernel and is injective in `gamma`
(its second coordinate is `gamma`), so the design has at least `p` directions of
rank deficiency; `kernel_exact` shows there are exactly `p` when every topic is
observed. -/
theorem kernel_contains_content_space {n k p : Nat} (s : TopicStatic n k p) :
    (∀ γ : Fin p → Rat, ∀ i : Fin n, fit s (fun t => -absorb s γ t) γ i = 0) ∧
    (∀ γ1 γ2 : Fin p → Rat,
      (fun t => -absorb s γ1 t, γ1) = (fun t => -absorb s γ2 t, γ2) →
      γ1 = γ2) := by
  constructor
  · intro γ i
    unfold fit content
    exact Rat.neg_add_cancel _
  · intro γ1 γ2 h
    exact congrArg Prod.snd h

/-- **Normalisation `beta = 0` identifies `gamma`.**  With no topic intercept
the fitted value is `(C gamma)_i`.  If the content block has trivial kernel
(full column rank `p` -- the empirical condition), then equal fitted values
force equal content coefficients: the estimator is unique. -/
theorem content_only_identified {n k p : Nat} (s : TopicStatic n k p)
    (hC : ∀ γ : Fin p → Rat, (∀ i, content s γ i = 0) → γ = fun _ => 0)
    (γ1 γ2 : Fin p → Rat)
    (h : ∀ i, fit s (fun _ => 0) γ1 i = fit s (fun _ => 0) γ2 i) :
    γ1 = γ2 := by
  have hzero : (fun j => γ1 j - γ2 j) = fun _ => 0 := by
    apply hC
    intro i
    have hi := h i
    unfold fit at hi
    simp only [Rat.zero_add] at hi
    have hsub : content s (fun j => γ1 j - γ2 j) i =
        content s γ1 i - content s γ2 i := by
      unfold content
      exact congrFun (absorb_sub s γ1 γ2) (s.topic i)
    rw [hsub, hi, Rat.sub_eq_add_neg, Rat.add_neg_cancel]
  funext j
  exact rat_sub_eq_zero (congrFun hzero j)

/-! ## 6. The omitted-variable bias identity for the common mode

  The report's bias identity is: if the true model is `y = r + a_t + b f + e`
  and one regresses the *topic mean* of `y` on the content block instead of
  controlling the common component, the omitted-variable bias equals the
  content coefficient of `z = mean_T(a) + b * mean_T(f)`.

  Formalised at the between-topic level: one observation per topic, content
  vector `x : Fin p -> Rat`, outcome `y`.  `gammaOf y j` is the OLS slope of
  outcome `y` on content feature `j`.  Because `lsum` is linear in the outcome
  vector, `gamma (c + z) = gamma c + gamma z`, so the change in the content
  coefficient between the raw regression (`c + z`) and the common-mode-removed
  regression (`c`) is exactly `gamma z`.
-/

/-- A between-topic observation: content vector and outcome. -/
structure TPoint (p : Nat) where
  x : Fin p → Rat
  y : Rat

/-- `sum_i x_ij^2`. -/
def tSxx (p : Nat) (d : List (TPoint p)) (j : Fin p) : Rat :=
  lsum (d.map (fun o => o.x j * o.x j))

/-- `sum_i x_ij * y_i`. -/
def tSxy (p : Nat) (d : List (TPoint p)) (y : TPoint p → Rat) (j : Fin p) : Rat :=
  lsum (d.map (fun o => o.x j * y o))

/-- OLS slope of outcome `y` on each content feature, one feature at a time. -/
def gammaOf (p : Nat) (d : List (TPoint p)) (y : TPoint p → Rat) : Fin p → Rat :=
  fun j => tSxy p d y j / tSxx p d j

theorem tlsum_add {p : Nat} (d : List (TPoint p)) (u v : TPoint p → Rat) :
    lsum (d.map (fun o => u o + v o)) = lsum (d.map u) + lsum (d.map v) := by
  induction d with
  | nil => simp [Rat.add_zero]
  | cons o d ih =>
      simp only [List.map_cons, lsum_cons, ih]
      simp [Rat.add_assoc, Rat.add_comm, Rat.add_left_comm]

theorem tlsum_mul_left {p : Nat} (a : Rat) (d : List (TPoint p)) (u : TPoint p → Rat) :
    lsum (d.map (fun o => a * u o)) = a * lsum (d.map u) := by
  induction d with
  | nil => simp
  | cons o d ih =>
      simp only [List.map_cons, lsum_cons, ih]
      rw [Rat.mul_add]

theorem tlsum_zero {p : Nat} (d : List (TPoint p)) :
    lsum (d.map (fun _ => (0 : Rat))) = 0 := by
  induction d with
  | nil => rfl
  | cons o d ih =>
      simp only [List.map_cons, lsum_cons]
      rw [ih, Rat.add_zero]

theorem tSxy_add {p : Nat} (d : List (TPoint p)) (y1 y2 : TPoint p → Rat) (j : Fin p) :
    tSxy p d (fun o => y1 o + y2 o) j = tSxy p d y1 j + tSxy p d y2 j := by
  unfold tSxy
  have h : (fun o => o.x j * (y1 o + y2 o)) =
      (fun o => o.x j * y1 o + o.x j * y2 o) := by
    funext o; rw [Rat.mul_add]
  rw [h, tlsum_add]

theorem tSxy_zero {p : Nat} (d : List (TPoint p)) (j : Fin p) :
    tSxy p d (fun _ => 0) j = 0 := by
  unfold tSxy
  have h : (fun (o : TPoint p) => o.x j * (fun _ => (0 : Rat)) o) = (fun _ => (0 : Rat)) := by
    funext o; rw [Rat.mul_zero]
  rw [h, tlsum_zero]

theorem gammaOf_add {p : Nat} (d : List (TPoint p)) (y1 y2 : TPoint p → Rat)
    (h : ∀ j, tSxx p d j ≠ 0) :
    gammaOf p d (fun o => y1 o + y2 o) =
      fun j => gammaOf p d y1 j + gammaOf p d y2 j := by
  funext j
  unfold gammaOf
  rw [tSxy_add]
  have hd : tSxx p d j ≠ 0 := h j
  calc (tSxy p d y1 j + tSxy p d y2 j) / tSxx p d j
      = (tSxy p d y1 j + tSxy p d y2 j) * (tSxx p d j)⁻¹ := Rat.div_def _ _
    _ = tSxy p d y1 j * (tSxx p d j)⁻¹ + tSxy p d y2 j * (tSxx p d j)⁻¹ :=
        Rat.add_mul _ _ _
    _ = tSxy p d y1 j / tSxx p d j + tSxy p d y2 j / tSxx p d j := by
        rw [Rat.div_def, Rat.div_def]

theorem gammaOf_zero {p : Nat} (d : List (TPoint p)) (h : ∀ j, tSxx p d j ≠ 0) :
    gammaOf p d (fun _ => 0) = fun _ => 0 := by
  funext j
  unfold gammaOf
  rw [tSxy_zero, Rat.div_def, Rat.zero_mul]

/-- **Bias identity (vector form).**  With raw outcome `c + z` and
common-mode-removed outcome `c`, the raw coefficient vector minus the removed
one is exactly the coefficient vector of the contamination `z`.  The noise
term `e` is shown separately: it contributes `gamma e`, which is zero under
the mean-zero/orthogonality condition used in the report. -/
theorem bias_identity {p : Nat} (d : List (TPoint p)) (c z e : TPoint p → Rat)
    (h : ∀ j, tSxx p d j ≠ 0) :
    gammaOf p d (fun o => (c o + z o) + e o) =
      fun j => gammaOf p d c j + gammaOf p d z j + gammaOf p d e j := by
  have h1 := gammaOf_add d c z h
  have h2 := gammaOf_add d (fun o => c o + z o) e h
  rw [h2, h1]

/-- **The report's identity.**  `gamma_raw - gamma_cmr = gamma_z`. -/
theorem bias_equals_z {p : Nat} (d : List (TPoint p)) (c z : TPoint p → Rat)
    (h : ∀ j, tSxx p d j ≠ 0) :
    (fun j => gammaOf p d (fun o => c o + z o) j - gammaOf p d c j) =
      gammaOf p d z := by
  funext j
  have h1 := congrFun (gammaOf_add d c z h) j
  rw [h1, Rat.add_comm (gammaOf p d c j) (gammaOf p d z j), Rat.add_sub_cancel]

/-- **Bias identity for the true model `y = r + a_t + b f + e`.**  Here every
observation is a topic, `a` and `f` are the topic's attendance means of the
board level and the common factor, and `z = a + b * f` is the contamination.
`c = r` is the part that is controlled in both specifications. -/
theorem bias_identity_true_model {p : Nat} (d : List (TPoint p))
    (r a f b e : TPoint p → Rat) (h : ∀ j, tSxx p d j ≠ 0) :
    gammaOf p d (fun o => (r o + (a o + b o * f o)) + e o) =
      fun j => gammaOf p d r j + gammaOf p d (fun o => a o + b o * f o) j
        + gammaOf p d e j :=
  bias_identity d r (fun o => a o + b o * f o) e h

/-- Noise-free corollary of the true-model identity: the whole difference
between the raw and common-mode-removed content coefficients is the content
coefficient of `z = a + b * f`. -/
theorem bias_identity_true_model_noise_free {p : Nat} (d : List (TPoint p))
    (r a f b : TPoint p → Rat) (h : ∀ j, tSxx p d j ≠ 0) :
    (fun j => gammaOf p d (fun o => r o + (a o + b o * f o)) j - gammaOf p d r j) =
      gammaOf p d (fun o => a o + b o * f o) := by
  have hb := bias_equals_z d r (fun o => a o + b o * f o) h
  -- `bias_equals_z` is stated with `(c + z)`; the concrete model is
  -- `r + (a + b f)`, definitionally the same term.
  exact hb

end Propagation

namespace Propagation

/-- **Rank deficiency, packaged.**  When every topic is observed, the kernel of
`(beta, gamma) |-> D beta + C gamma` is exactly the graph of
`gamma |-> -M gamma`: a subspace isomorphic to `Fin p -> Rat`, i.e. of
dimension `p`, inside the `(k + p)`-dimensional coefficient space, while the
topic-dummy matrix `D` has rank `k`.  Therefore `rank [D C] = k` and the rank
deficiency of the design is exactly `p` (the width of the content block:
`p = 70` in the re-entry design).  The `p` directions are independent because
the map `gamma |-> (-M gamma, gamma)` is injective (read off the second
coordinate). -/
theorem rank_deficiency_content
    {n k p : Nat} (s : TopicStatic n k p) (hobs : AllObserved s) :
    (∀ (β : Fin k → Rat) (γ : Fin p → Rat),
        (∀ i, fit s β γ i = 0) ↔ β = fun t => -absorb s γ t) ∧
    (∀ γ : Fin p → Rat, ∀ i : Fin n,
        fit s (fun t => -absorb s γ t) γ i = 0) ∧
    (∀ γ1 γ2 : Fin p → Rat,
        (fun t => -absorb s γ1 t, γ1) = (fun t => -absorb s γ2 t, γ2) →
        γ1 = γ2) := by
  refine ⟨kernel_exact s hobs, ?_, ?_⟩
  · exact (kernel_contains_content_space s).1
  · exact (kernel_contains_content_space s).2

end Propagation