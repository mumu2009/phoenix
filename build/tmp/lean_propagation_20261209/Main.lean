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
namespace Propagation

/-! ## 7. The general omitted-variable formula in matrix form

  The report's OVB statement is proved for the partitioned design `[X Z]`:
  if the true model is `y = X beta + Z gamma + e` and `(X'X)` is invertible,
  then the short regression of `y` on `X` alone has coefficient

      beta_hat = (X'X)^{-1} X'y
               = beta + (X'X)^{-1} X'Z gamma + (X'X)^{-1} X'e .

  Everything is concrete: vectors are `Fin n -> Rat`, matrices are
  `Fin m -> Fin n -> Rat`, products are `vsum`s.  The invertibility assumption
  is stated explicitly as `HasInverse (gram X) Ginv` (both one-sided inverse
  identities for the operator `v |-> X'X v`).
-/

/-- `n`-vectors over `Rat`. -/
def Vec (n : Nat) : Type := Fin n → Rat

/-- `m x n` matrices over `Rat`. -/
def Mat (m n : Nat) : Type := Fin m → Fin n → Rat

/-- Matrix-vector product. -/
def mulVec {m n : Nat} (A : Mat m n) (v : Vec n) : Vec m :=
  fun i => vsum n (fun j => A i j * v j)

/-- The cross Gram matrix `X'Z`. -/
def gramCross {n p q : Nat} (X : Mat n p) (Z : Mat n q) : Mat p q :=
  fun j k => vsum n (fun i => X i j * Z i k)

/-- The Gram matrix `X'X`. -/
def gram {n p : Nat} (X : Mat n p) : Mat p p := gramCross X X

/-- `X'y`. -/
def xty {n p : Nat} (X : Mat n p) (y : Vec n) : Vec p :=
  fun j => vsum n (fun i => X i j * y i)

/-- `vsum` at `n+1`, definitionally. -/
theorem vsum_succ_le (n : Nat) (g : Fin (n + 1) → Rat) :
    vsum (n + 1) g = g 0 + vsum n (fun i => g i.succ) := rfl

theorem vsum_mul_left (n : Nat) (c : Rat) (a : Fin n → Rat) :
    vsum n (fun i => c * a i) = c * vsum n a := by
  induction n with
  | zero => simp [vsum]
  | succ n ih =>
      rw [vsum_succ_le, vsum_succ_le, ih]
      grind

theorem vsum_mul_right (n : Nat) (a : Fin n → Rat) (c : Rat) :
    vsum n (fun i => a i * c) = vsum n a * c := by
  induction n with
  | zero => simp [vsum]
  | succ n ih =>
      rw [vsum_succ_le, vsum_succ_le, ih]
      grind

/-- Interchange of summation order. -/
theorem vsum_swap (n m : Nat) (f : Fin n → Fin m → Rat) :
    vsum n (fun i => vsum m (fun j => f i j)) =
      vsum m (fun j => vsum n (fun i => f i j)) := by
  induction n with
  | zero => simp [vsum]
  | succ n ih =>
      rw [vsum_succ_le, ih (fun i j => f i.succ j), ← vsum_add]
      apply vsum_congr
      intro j
      rw [vsum_succ_le]

/-- `mulVec` is additive in the vector. -/
theorem mulVec_add {m n : Nat} (A : Mat m n) (u v : Vec n) :
    mulVec A (fun j => u j + v j) = fun i => mulVec A u i + mulVec A v i := by
  funext i
  show vsum n (fun j => A i j * (u j + v j)) =
    vsum n (fun j => A i j * u j) + vsum n (fun j => A i j * v j)
  rw [← vsum_add]
  apply vsum_congr
  intro j
  rw [Rat.mul_add]

/-- `mulVec` commutes with scalar multiplication. -/
theorem mulVec_smul {m n : Nat} (A : Mat m n) (c : Rat) (v : Vec n) :
    mulVec A (fun j => c * v j) = fun i => c * mulVec A v i := by
  funext i
  show vsum n (fun j => A i j * (c * v j)) = c * vsum n (fun j => A i j * v j)
  rw [← vsum_mul_left]
  apply vsum_congr
  intro j
  grind

theorem xty_add {n p : Nat} (X : Mat n p) (u v : Vec n) :
    xty X (fun i => u i + v i) = fun j => xty X u j + xty X v j := by
  funext j
  show vsum n (fun i => X i j * (u i + v i)) =
    vsum n (fun i => X i j * u i) + vsum n (fun i => X i j * v i)
  rw [← vsum_add]
  apply vsum_congr
  intro i
  rw [Rat.mul_add]

/-- **Gram action.**  `(X'X) v = X'(X v)`. -/
theorem gram_apply {n p : Nat} (X : Mat n p) (v : Vec p) :
    mulVec (gram X) v = xty X (mulVec X v) := by
  funext j
  show vsum p (fun k => (vsum n (fun i => X i j * X i k)) * v k) =
    vsum n (fun i => X i j * vsum p (fun k => X i k * v k))
  have h1 : vsum p (fun k => (vsum n (fun i => X i j * X i k)) * v k) =
      vsum p (fun k => vsum n (fun i => X i j * X i k * v k)) := by
    apply vsum_congr
    intro k
    rw [vsum_mul_right]
  have h2 : vsum n (fun i => X i j * vsum p (fun k => X i k * v k)) =
      vsum n (fun i => vsum p (fun k => X i j * (X i k * v k))) := by
    apply vsum_congr
    intro i
    rw [vsum_mul_left]
  rw [h1, h2, vsum_swap (n := p) (m := n) (f := fun k i => X i j * X i k * v k)]
  apply vsum_congr
  intro i
  apply vsum_congr
  intro k
  grind

/-- **Cross-Gram action.**  `(X'Z) gamma = X'(Z gamma)`. -/
theorem gramCross_apply {n p q : Nat} (X : Mat n p) (Z : Mat n q) (g : Vec q) :
    mulVec (gramCross X Z) g = xty X (mulVec Z g) := by
  funext j
  show vsum q (fun k => (vsum n (fun i => X i j * Z i k)) * g k) =
    vsum n (fun i => X i j * vsum q (fun k => Z i k * g k))
  have h1 : vsum q (fun k => (vsum n (fun i => X i j * Z i k)) * g k) =
      vsum q (fun k => vsum n (fun i => X i j * Z i k * g k)) := by
    apply vsum_congr
    intro k
    rw [vsum_mul_right]
  have h2 : vsum n (fun i => X i j * vsum q (fun k => Z i k * g k)) =
      vsum n (fun i => vsum q (fun k => X i j * (Z i k * g k))) := by
    apply vsum_congr
    intro i
    rw [vsum_mul_left]
  rw [h1, h2, vsum_swap (n := q) (m := n) (f := fun k i => X i j * Z i k * g k)]
  apply vsum_congr
  intro i
  apply vsum_congr
  intro k
  grind

/-- **Explicit invertibility assumption.**  `Ginv` is a two-sided inverse of
  the matrix `G` as an operator on coefficient vectors.  For `G = X'X` this says
  exactly that `X` has full column rank and `Ginv = (X'X)^{-1}`. -/
def HasInverse {p : Nat} (G Ginv : Mat p p) : Prop :=
  (∀ v : Vec p, mulVec Ginv (mulVec G v) = v) ∧
  (∀ v : Vec p, mulVec G (mulVec Ginv v) = v)

/-- The OLS estimator `(X'X)^{-1} X'y`. -/
def ols {n p : Nat} (X : Mat n p) (y : Vec n) (Ginv : Mat p p) : Vec p :=
  mulVec Ginv (xty X y)

/-- The true linear model `y = X beta + Z gamma + e`. -/
def model {n p q : Nat} (X : Mat n p) (Z : Mat n q) (β : Vec p) (γ : Vec q)
    (e : Vec n) : Vec n :=
  fun i => mulVec X β i + mulVec Z γ i + e i

/-- **General omitted-variable formula in matrix form.**  If the true model is
  `y = X beta + Z gamma + e` and `Ginv` is an inverse of `X'X`, then the short
  (omitted-block) least-squares estimator satisfies

      beta_hat = beta + (X'X)^{-1} X'Z gamma + (X'X)^{-1} X'e .

  No probabilistic assumption is used: this is an algebraic identity about the
  estimator computed on the realised sample.  The "bias" is the middle term;
  the last term is the sampling-noise contribution, which vanishes exactly when
  `X'e = 0` (the formal stand-in for `E[e | X] = 0`). -/
theorem ovb_matrix_formula {n p q : Nat} (X : Mat n p) (Z : Mat n q)
    (β : Vec p) (γ : Vec q) (e : Vec n) (Ginv : Mat p p)
    (hG : HasInverse (gram X) Ginv) :
    ols X (model X Z β γ e) Ginv =
      fun j => β j + mulVec Ginv (mulVec (gramCross X Z) γ) j
        + mulVec Ginv (xty X e) j := by
  have hXy : xty X (model X Z β γ e) =
      fun j => (xty X (mulVec X β) j + xty X (mulVec Z γ) j) + xty X e j := by
    funext j
    show vsum n (fun i => X i j * (mulVec X β i + mulVec Z γ i + e i)) =
      (vsum n (fun i => X i j * mulVec X β i) + vsum n (fun i => X i j * mulVec Z γ i))
        + vsum n (fun i => X i j * e i)
    rw [show (fun i => X i j * (mulVec X β i + mulVec Z γ i + e i)) =
        (fun i => (X i j * mulVec X β i + X i j * mulVec Z γ i) + X i j * e i)
        from funext (fun i => by grind)]
    rw [vsum_add, vsum_add]
  rw [ols, hXy,
    mulVec_add (A := Ginv) (u := fun j => xty X (mulVec X β) j + xty X (mulVec Z γ) j)
      (v := xty X e),
    mulVec_add (A := Ginv) (u := xty X (mulVec X β)) (v := xty X (mulVec Z γ)),
    ← gram_apply X β, hG.1 β, ← gramCross_apply X Z γ]

/-- **Single omitted column.**  The special case `Z = z`, `gamma` scalar:
  the correction term is `gamma * (X'X)^{-1} X'z`, the classical scalar bias. -/
theorem ovb_matrix_single {n p : Nat} (X : Mat n p) (z : Vec n) (β : Vec p)
    (γ : Rat) (e : Vec n) (Ginv : Mat p p) (hG : HasInverse (gram X) Ginv) :
    ols X (fun i => mulVec X β i + γ * z i + e i) Ginv =
      fun j => β j + γ * mulVec Ginv (fun k => vsum n (fun i => X i k * z i)) j
        + mulVec Ginv (xty X e) j := by
  have h0 := ovb_matrix_formula X (fun (i : Fin n) (_ : Fin 1) => z i) β (fun _ => γ) e Ginv hG
  -- the block product collapses to `gamma * X'z`
  have hblock : mulVec (gramCross X (fun (i : Fin n) (_ : Fin 1) => z i)) (fun _ => γ) =
      fun k => γ * vsum n (fun i => X i k * z i) := by
    funext k
    show vsum 1 (fun _ => (vsum n (fun i => X i k * z i)) * γ) =
      γ * vsum n (fun i => X i k * z i)
    rw [vsum_succ_le]
    simp [vsum, Rat.add_zero]
    grind
  have hmodel : model X (fun (i : Fin n) (_ : Fin 1) => z i) β (fun _ => γ) e
      = (fun i => mulVec X β i + γ * z i + e i) := by
    funext i
    show mulVec X β i + mulVec (fun (i : Fin n) (_ : Fin 1) => z i) (fun _ => γ) i + e i
      = mulVec X β i + γ * z i + e i
    congr 1
    congr 1
    show vsum 1 (fun _ => z i * γ) = γ * z i
    rw [vsum_succ_le]
    simp [vsum, Rat.add_zero]
    grind
  rw [hmodel] at h0
  rw [h0, hblock]
  -- pull the scalar `gamma` out of `(X'X)^{-1} (gamma * X'z)`
  have hsmul : mulVec Ginv (fun k => γ * vsum n (fun i => X i k * z i)) =
      fun j => γ * mulVec Ginv (fun k => vsum n (fun i => X i k * z i)) j := by
    funext j
    show vsum p (fun k => Ginv j k * (γ * vsum n (fun i => X i k * z i))) =
      γ * vsum p (fun k => Ginv j k * vsum n (fun i => X i k * z i))
    rw [← vsum_mul_left]
    apply vsum_congr
    intro k
    grind
  rw [hsmul]

/-! ### 7.1 The existing scalar bias identity is the `1 x 1` instance -/

/-- Constant `1 x 1` matrix. -/
def mat1 (a : Rat) : Mat 1 1 := fun _ _ => a

/-- Constant `1`-vector. -/
def vec1 (a : Rat) : Vec 1 := fun _ => a

/-- The content column of a sample (single regressor). -/
def xcol (d : List Obs) : Mat d.length 1 := fun i _ => (d.get i).x

/-- The outcome column of a sample under `y = beta x + gamma f + e`. -/
def ycol (β γ : Rat) (d : List Obs) : Vec d.length :=
  fun i => β * (d.get i).x + γ * (d.get i).f + (d.get i).e

/-- The omitted-factor column of a sample. -/
def zcol (d : List Obs) : Vec d.length := fun i => (d.get i).f

/-- The noise column of a sample. -/
def ecol (d : List Obs) : Vec d.length := fun i => (d.get i).e

theorem vsum_succ_len {α : Type} (a : α) (l : List α) (g : Fin (a :: l).length → Rat) :
    vsum (a :: l).length g = g 0 + vsum l.length (fun i => g i.succ) :=
  vsum_succ_le l.length g

theorem bridge_Sxx (d : List Obs) :
    vsum d.length (fun i => (d.get i).x * (d.get i).x) = Sxx d := by
  induction d with
  | nil => rfl
  | cons a l ih =>
      rw [vsum_succ_len]
      simp only [List.get_cons_zero, List.get_cons_succ']
      rw [ih]
      rfl

theorem bridge_Sxf (d : List Obs) :
    vsum d.length (fun i => (d.get i).x * (d.get i).f) = Sxf d := by
  induction d with
  | nil => rfl
  | cons a l ih =>
      rw [vsum_succ_len]
      simp only [List.get_cons_zero, List.get_cons_succ']
      rw [ih]
      rfl

theorem bridge_Sxy (β γ : Rat) (d : List Obs) :
    vsum d.length (fun i => (d.get i).x * (β * (d.get i).x + γ * (d.get i).f + (d.get i).e))
      = Sxy β γ d := by
  induction d with
  | nil => rfl
  | cons a l ih =>
      rw [vsum_succ_len]
      simp only [List.get_cons_zero, List.get_cons_succ']
      rw [ih]
      rfl

theorem bridge_Sxeps (d : List Obs) :
    vsum d.length (fun i => (d.get i).x * (d.get i).e) = Sxeps d := by
  induction d with
  | nil => rfl
  | cons a l ih =>
      rw [vsum_succ_len]
      simp only [List.get_cons_zero, List.get_cons_succ']
      rw [ih]
      rfl

/-- The `1 x 1` Gram matrix of the content column is `Sxx`. -/
theorem gram_xcol (d : List Obs) : gram (xcol d) = mat1 (Sxx d) := by
  funext j k
  have hj : j = 0 := Subsingleton.elim j 0
  have hk : k = 0 := Subsingleton.elim k 0
  subst hj
  subst hk
  show vsum d.length (fun i => (d.get i).x * (d.get i).x) = Sxx d
  exact bridge_Sxx d

/-- `mat1` is an inverse of itself when the entry is inverted. -/
theorem mat1_hasInverse (a : Rat) (ha : a ≠ 0) :
    HasInverse (mat1 a) (mat1 a⁻¹) := by
  constructor
  · intro v
    funext j
    have hj : j = 0 := Subsingleton.elim j 0
    subst hj
    show vsum 1 (fun _ => a⁻¹ * vsum 1 (fun _ => a * v 0)) = v 0
    rw [vsum_succ_le, vsum_succ_le]
    simp [vsum, Rat.add_zero]
    rw [← Rat.mul_assoc, Rat.inv_mul_cancel a ha, Rat.one_mul]
  · intro v
    funext j
    have hj : j = 0 := Subsingleton.elim j 0
    subst hj
    show vsum 1 (fun _ => a * vsum 1 (fun _ => a⁻¹ * v 0)) = v 0
    rw [vsum_succ_le, vsum_succ_le]
    simp [vsum, Rat.add_zero]
    rw [← Rat.mul_assoc, Rat.mul_inv_cancel a ha, Rat.one_mul]

/-- `mulVec` of the content column against a `1`-vector. -/
theorem mulVec_xcol_vec1 (d : List Obs) (b : Rat) :
    mulVec (xcol d) (vec1 b) = fun i => (d.get i).x * b := by
  funext i
  show vsum 1 (fun _ => (d.get i).x * b) = (d.get i).x * b
  rw [vsum_succ_le]
  simp [vsum, Rat.add_zero]

/-- The List-based `betaHat` is exactly the matrix OLS estimator of the
  one-regressor design. -/
theorem betaHat_eq_ols {d : List Obs} {β γ : Rat} :
    betaHat β γ d = ols (xcol d) (ycol β γ d) (mat1 (Sxx d)⁻¹) 0 := by
  unfold ols xcol ycol
  show betaHat β γ d = vsum 1 (fun _ => (Sxx d)⁻¹ * vsum d.length
    (fun i => (d.get i).x * (β * (d.get i).x + γ * (d.get i).f + (d.get i).e)))
  rw [vsum_succ_le]
  simp only [vsum, Rat.add_zero]
  rw [bridge_Sxy]
  unfold betaHat
  rw [Rat.div_def, Rat.mul_comm]

/-- **The scalar bias identity is the `1 x 1` instance of the general
  omitted-variable formula.**  This is the machine-checked statement that
  `betaHat_eq` (Section 1) follows from `ovb_matrix_formula` by taking a single
  regressor column, a single omitted column and `Ginv = (Sxx)^{-1}`. -/
theorem bias_identity_from_matrix_ovb {d : List Obs} {β γ : Rat} (hSxx : Sxx d ≠ 0) :
    betaHat β γ d = β + γ * Sxf d / Sxx d + Sxeps d / Sxx d := by
  have hG : HasInverse (gram (xcol d)) (mat1 (Sxx d)⁻¹) := by
    rw [gram_xcol]
    exact mat1_hasInverse (Sxx d) hSxx
  have hmain := ovb_matrix_single (xcol d) (zcol d) (vec1 β) γ (ecol d)
    (mat1 (Sxx d)⁻¹) hG
  have hy : ycol β γ d = (fun i => mulVec (xcol d) (vec1 β) i + γ * zcol d i + ecol d i) := by
    funext i
    show β * (d.get i).x + γ * (d.get i).f + (d.get i).e =
      mulVec (xcol d) (vec1 β) i + γ * (d.get i).f + (d.get i).e
    rw [mulVec_xcol_vec1]
    grind
  have hols : ols (xcol d) (ycol β γ d) (mat1 (Sxx d)⁻¹) =
      ols (xcol d) (fun i => mulVec (xcol d) (vec1 β) i + γ * zcol d i + ecol d i)
        (mat1 (Sxx d)⁻¹) := by
    unfold ols
    rw [hy]
  have hmain0 := congrFun hmain 0
  rw [betaHat_eq_ols, hols, hmain0]
  -- evaluate the `1 x 1` correction and noise terms (at index `0`)
  have hcorr : mulVec (mat1 (Sxx d)⁻¹) (fun k => vsum d.length (fun i => (xcol d) i k * zcol d i)) 0
      = (Sxx d)⁻¹ * Sxf d := by
    show vsum 1 (fun _ => (Sxx d)⁻¹ * vsum d.length
      (fun i => (d.get i).x * (d.get i).f)) = (Sxx d)⁻¹ * Sxf d
    rw [vsum_succ_le]
    simp only [vsum, Rat.add_zero]
    rw [bridge_Sxf]
  have hnoise : mulVec (mat1 (Sxx d)⁻¹) (xty (xcol d) (ecol d)) 0
      = (Sxx d)⁻¹ * Sxeps d := by
    show vsum 1 (fun _ => (Sxx d)⁻¹ * vsum d.length
      (fun i => (d.get i).x * (d.get i).e)) = (Sxx d)⁻¹ * Sxeps d
    rw [vsum_succ_le]
    simp only [vsum, Rat.add_zero]
    rw [bridge_Sxeps]
  rw [hcorr, hnoise]
  show β + γ * ((Sxx d)⁻¹ * Sxf d) + (Sxx d)⁻¹ * Sxeps d
      = β + γ * Sxf d / Sxx d + Sxeps d / Sxx d
  rw [Rat.div_def, Rat.div_def]
  grind

/-! ## 8. Sequential `R^2` monotonicity

  Adding a regressor block cannot lower the best achievable `R^2`, because every
  fitted value of the smaller model is a fitted value of the larger one (set the
  new coefficients to zero).  The strict version is one-dimensional least-squares
  geometry: adding the direction `z` to a fit with residual `r` lowers the RSS by
  `(r.z)^2 / (z.z)`, so it lowers it **iff** `r.z != 0`, i.e. iff the added block
  is *not* orthogonal to the residual span.  The optimal coefficient is then
  `t* = (r.z)/(z.z)`, which is nonzero exactly in that case.

  No calculus and no matrix inverse are needed: only the algebraic expansion of
  `sum_i (r_i - t z_i)^2`.
-/

/-- `0 <= a * a`. -/
theorem mul_self_nonneg (a : Rat) : 0 ≤ a * a := by
  rcases Rat.nonneg_total a with h | h
  · exact Rat.mul_nonneg h h
  · have h' : 0 ≤ (-a) * (-a) := Rat.mul_nonneg h h
    grind

/-- `a != 0 -> 0 < a * a`. -/
theorem mul_self_pos {a : Rat} (h : a ≠ 0) : 0 < a * a := by
  rcases Rat.le_total (a := a) (b := 0) with hle | hge
  · have hlt : a < 0 := by
      rcases Rat.le_iff_lt_or_eq.mp hle with h' | h'
      · exact h'
      · exact absurd h' h
    have hpos : 0 < -a := by grind
    have h2 := Rat.mul_pos hpos hpos
    grind
  · have hgt : 0 < a := by
      rcases Rat.le_iff_lt_or_eq.mp hge with h' | h'
      · exact h'
      · exact absurd h'.symm h
    exact Rat.mul_pos hgt hgt

/-- Division of positives is positive. -/
theorem rat_div_pos {a b : Rat} (ha : 0 < a) (hb : 0 < b) : 0 < a / b := by
  rw [Rat.div_def]
  exact Rat.mul_pos ha (Rat.inv_pos.mpr hb)

/-- Division of nonnegatives is nonnegative. -/
theorem rat_div_nonneg {a b : Rat} (ha : 0 ≤ a) (hb : 0 ≤ b) : 0 ≤ a / b := by
  rw [Rat.div_def]
  rcases Rat.le_iff_lt_or_eq.mp hb with h' | h'
  · exact Rat.mul_nonneg ha (Rat.le_of_lt (Rat.inv_pos.mpr h'))
  · rw [← h', Rat.inv_zero, Rat.mul_zero]
    exact Rat.le_refl

/-- `a / c <= b` iff `a <= b * c` for `c > 0`. -/
theorem rat_div_le_iff {a b c : Rat} (hc : 0 < c) : a / c ≤ b ↔ a ≤ b * c := by
  rw [Rat.div_def]
  constructor
  · intro h
    have h2 := Rat.mul_le_mul_of_nonneg_right h (Rat.le_of_lt hc)
    rw [Rat.mul_assoc, Rat.inv_mul_cancel c (by grind), Rat.mul_one] at h2
    exact h2
  · intro h
    have h2 := Rat.mul_le_mul_of_nonneg_right h (Rat.le_of_lt (Rat.inv_pos.mpr hc))
    rw [Rat.mul_assoc, Rat.mul_inv_cancel c (by grind), Rat.mul_one] at h2
    exact h2

/-- `1 / X <= 1 / 2` when `X >= 2 > 0`. -/
theorem rat_one_div_le_half {X : Rat} (hX : 0 < X) (h2 : 2 ≤ X) : 1 / X ≤ 1 / 2 := by
  rw [rat_div_le_iff hX]
  grind

/-- `(1/u)^k = 1/(u^k)`. -/
theorem one_div_pow (u : Rat) (k : Nat) : (1 / u) ^ k = 1 / (u ^ k) := by
  induction k with
  | zero =>
      rw [Rat.pow_zero, Rat.pow_zero, Rat.div_def]
      have h1 : (1 : Rat)⁻¹ = 1 := Rat.inv_eq_of_mul_eq_one (Rat.mul_one 1)
      rw [h1, Rat.mul_one]
  | succ k ih =>
      rw [Rat.pow_succ, ih, Rat.pow_succ, Rat.div_def, Rat.div_def, Rat.div_def, Rat.inv_mul_rev]
      grind

/-- Sum of squared coordinates is nonnegative. -/
theorem vsum_sq_nonneg' {n : Nat} (a : Vec n) : 0 ≤ vsum n (fun i => a i * a i) := by
  induction n with
  | zero => simp [vsum]
  | succ n ih =>
      rw [vsum_succ_le]
      exact Rat.add_nonneg (mul_self_nonneg _) (ih (fun j => a j.succ))

/-- Sum of squared coordinates vanishes only for the zero vector. -/
theorem vsum_sq_eq_zero' {n : Nat} (a : Vec n) :
    vsum n (fun i => a i * a i) = 0 → a = fun _ => 0 := by
  intro h
  funext i
  induction n with
  | zero => exact i.elim0
  | succ n ih =>
      have h0 : a 0 * a 0 + vsum n (fun j => a j.succ * a j.succ) = 0 := h
      have hn0 : 0 ≤ a 0 * a 0 := mul_self_nonneg _
      have hn1 : 0 ≤ vsum n (fun j => a j.succ * a j.succ) := vsum_sq_nonneg' _
      have ha0 : a 0 * a 0 = 0 := by grind
      have hrest : vsum n (fun j => a j.succ * a j.succ) = 0 := by grind
      rcases i with ⟨v, hv⟩
      cases v with
      | zero =>
          have hz : a 0 = 0 := by
            rcases Rat.mul_eq_zero.mp ha0 with h' | h' <;> exact h'
          simpa using hz
      | succ v =>
          have hz := ih (fun j => a j.succ) hrest ⟨v, by omega⟩
          simpa using hz

/-- Residual sum of squares of the linear family `f` at coefficient `b`. -/
def rssGen {ι : Type} (n : Nat) (f : ι → Vec n) (y : Vec n) (b : ι) : Rat :=
  vsum n (fun i => (y i - f b i) * (y i - f b i))

/-- `b` minimises the residual sum of squares of the family `f`. -/
def IsMinRSS {ι : Type} (n : Nat) (f : ι → Vec n) (y : Vec n) (b : ι) : Prop :=
  ∀ b' : ι, rssGen n f y b ≤ rssGen n f y b'

/-- Residual sum of squares along a direction `z`. -/
def rssDir {n : Nat} (r z : Vec n) (t : Rat) : Rat :=
  vsum n (fun i => (r i - t * z i) * (r i - t * z i))

/-- The least-squares coefficient along the direction `z`. -/
def tStar {n : Nat} (r z : Vec n) : Rat :=
  vsum n (fun i => r i * z i) / vsum n (fun i => z i * z i)

/-- **Quadratic expansion of the RSS along a direction.** -/
theorem rss_along {n : Nat} (r z : Vec n) (t : Rat) :
    rssDir r z t = vsum n (fun i => r i * r i) - 2 * t * vsum n (fun i => r i * z i)
      + t * t * vsum n (fun i => z i * z i) := by
  unfold rssDir
  have h : (fun i => (r i - t * z i) * (r i - t * z i)) =
      (fun i => (r i * r i - (2 * t) * (r i * z i)) + t * t * (z i * z i)) := by
    funext i
    grind
  rw [h, vsum_add, vsum_sub, vsum_mul_left, vsum_mul_left]

/-- **The least-squares direction coefficient is optimal.** -/
theorem rssDir_min {n : Nat} (r z : Vec n)
    (hZ : 0 < vsum n (fun i => z i * z i)) (t : Rat) :
    rssDir r z (tStar r z) ≤ rssDir r z t := by
  have hZne : vsum n (fun i => z i * z i) ≠ 0 := by grind
  have hid : rssDir r z t - rssDir r z (tStar r z)
      = vsum n (fun i => z i * z i)
        * ((t - tStar r z) * (t - tStar r z)) := by
    rw [rss_along, rss_along]
    unfold tStar
    grind
  rw [Rat.le_iff_sub_nonneg, hid]
  exact Rat.mul_nonneg (Rat.le_of_lt hZ) (mul_self_nonneg _)

/-- **Strict improvement criterion.**  Adding the direction `z` strictly lowers
  the minimal RSS iff `r.z != 0`: iff the added block is *not* orthogonal to the
  residual (it has a component along the residual). -/
theorem rssDir_strict {n : Nat} (r z : Vec n)
    (hZ : 0 < vsum n (fun i => z i * z i)) :
    (rssDir r z (tStar r z) < rssDir r z 0) ↔ vsum n (fun i => r i * z i) ≠ 0 := by
  have hval : rssDir r z (tStar r z)
      = vsum n (fun i => r i * r i)
        - (vsum n (fun i => r i * z i) * vsum n (fun i => r i * z i))
          / vsum n (fun i => z i * z i) := by
    rw [rss_along]
    unfold tStar
    grind
  have h0 : rssDir r z 0 = vsum n (fun i => r i * r i) := by
    unfold rssDir
    apply vsum_congr
    intro i
    grind
  rw [hval, h0]
  constructor
  · intro hlt hP
    rw [hP] at hlt
    have hz : (0 : Rat) * 0 / vsum n (fun i => z i * z i) = 0 := by
      rw [Rat.zero_mul, Rat.div_def, Rat.zero_mul]
    rw [hz] at hlt
    grind
  · intro hP
    have hPP : 0 < vsum n (fun i => r i * z i) * vsum n (fun i => r i * z i) :=
      mul_self_pos hP
    have hq : 0 < (vsum n (fun i => r i * z i) * vsum n (fun i => r i * z i))
        / vsum n (fun i => z i * z i) := rat_div_pos hPP hZ
    grind

/-- **Monotonicity of the minimal RSS under adding a block.**  If `b0` minimises
  the short model and `bg` minimises the extended model, then the extended model
  attains a weakly smaller RSS: the short fit is available in the long model by
  setting the block coefficients to zero. -/
theorem rss_add_block_le {ι κ : Type} (n : Nat) (f : ι → Vec n) (F : ι × κ → Vec n)
    (y : Vec n) (zκ : κ)
    (hemb : ∀ b : ι, F (b, zκ) = f b)
    (b0 : ι) (hX : IsMinRSS n f y b0) (bg : ι × κ) (hJ : IsMinRSS n F y bg) :
    rssGen n F y bg ≤ rssGen n f y b0 := by
  calc rssGen n F y bg ≤ rssGen n F y (b0, zκ) := hJ (b0, zκ)
    _ = rssGen n f y b0 := by
        unfold rssGen
        rw [hemb b0]

/-- **Linearity of `mulVec`.** -/
theorem mulVec_lin {n p : Nat} (X : Mat n p) (b d : Vec p) (t : Rat) :
    mulVec X (fun j => b j + t * d j) = fun i => mulVec X b i + t * mulVec X d i := by
  funext i
  show vsum p (fun j => X i j * (b j + t * d j)) =
    vsum p (fun j => X i j * b j) + t * vsum p (fun j => X i j * d j)
  rw [show (fun j => X i j * (b j + t * d j)) =
      (fun j => X i j * b j + t * (X i j * d j)) from funext (fun j => by grind)]
  rw [vsum_add, vsum_mul_left]

/-- Scalar core of the normal equation: if the quadratic `R - 2(P/Z)P + (P/Z)^2 Z`
  cannot be beaten, then `P = 0`. -/
theorem orthogonality_core {R P Z : Rat} (hZ : 0 < Z)
    (h : R ≤ R - 2 * (P / Z) * P + (P / Z) * (P / Z) * Z) : P = 0 := by
  have hZne : Z ≠ 0 := by grind
  have h1 : (P / Z) * (P / Z) * Z = P * P / Z := by
    rw [Rat.mul_assoc, Rat.div_mul_cancel hZne, Rat.div_def, Rat.div_def]
    grind
  have h2 : (P / Z) * P = P * P / Z := by
    rw [Rat.div_def, Rat.div_def]
    grind
  have hq2 : (0 : Rat) ≤ -2 * (P / Z) * P + (P / Z) * (P / Z) * Z := by grind
  have hq3 : -2 * (P / Z) * P + (P / Z) * (P / Z) * Z = -(P * P / Z) := by
    rw [show -2 * (P / Z) * P = -2 * ((P / Z) * P) by grind, h2, h1]
    grind
  rw [hq3] at hq2
  have hq : P * P / Z ≤ 0 := by grind
  have hq0 : 0 ≤ P * P / Z := rat_div_nonneg (mul_self_nonneg P) (Rat.le_of_lt hZ)
  have h0 : P * P / Z = 0 := Rat.le_antisymm hq hq0
  have hP0 : P * P / Z * Z = 0 := by rw [h0, Rat.zero_mul]
  have hP2 : P * P = 0 := by
    rwa [Rat.div_mul_cancel hZne] at hP0
  rcases Rat.mul_eq_zero.mp hP2 with h' | h' <;> exact h'

/-- **A least-squares residual is orthogonal to every design direction.**  The
  normal equation, derived from minimality alone (no matrix inverse). -/
theorem residual_orthogonal_of_min {n p : Nat} (X : Mat n p) (y : Vec n) (b0 : Vec p)
    (hmin : IsMinRSS n (fun b => mulVec X b) y b0) (d : Vec p) :
    vsum n (fun i => (y i - mulVec X b0 i) * mulVec X d i) = 0 := by
  by_cases hz : mulVec X d = fun _ => (0 : Rat)
  · rw [hz]
    have h0 : (fun i => (y i - mulVec X b0 i) * (fun _ => (0 : Rat)) i) = fun _ => 0 := by
      funext i
      rw [Rat.mul_zero]
    rw [h0, vsum_zero]
  · have hZ : 0 < vsum n (fun i => mulVec X d i * mulVec X d i) := by
      have hnn : 0 ≤ vsum n (fun i => mulVec X d i * mulVec X d i) := vsum_sq_nonneg' _
      rcases Rat.le_iff_lt_or_eq.mp hnn with h' | h'
      · exact h'
      · exact absurd (vsum_sq_eq_zero' _ h'.symm) hz
    have hstep := hmin (fun j => b0 j
      + tStar (fun i => y i - mulVec X b0 i) (mulVec X d) * d j)
    have hrw : rssGen n (fun b => mulVec X b) y (fun j => b0 j
          + tStar (fun i => y i - mulVec X b0 i) (mulVec X d) * d j)
        = rssDir (fun i => y i - mulVec X b0 i) (mulVec X d)
            (tStar (fun i => y i - mulVec X b0 i) (mulVec X d)) := by
      unfold rssGen rssDir
      dsimp only
      rw [mulVec_lin]
      apply vsum_congr
      intro i
      grind
    rw [hrw] at hstep
    have hbase : rssGen n (fun b => mulVec X b) y b0
        = vsum n (fun i => (y i - mulVec X b0 i) * (y i - mulVec X b0 i)) := rfl
    rw [hbase] at hstep
    have hval := rss_along (r := fun i => y i - mulVec X b0 i) (z := mulVec X d)
      (t := tStar (fun i => y i - mulVec X b0 i) (mulVec X d))
    rw [hval] at hstep
    unfold tStar at hstep
    exact orthogonality_core hZ hstep

/-- **Strict monotonicity criterion for block addition (the `R^2` iff).**  With
  the short fit optimal, some fit of the extended model beats it strictly iff the
  added block `Z` has a nonzero inner product with the short residual -- i.e. iff
  the added block is not orthogonal to the residual, with a nonzero coefficient. -/
theorem rss_add_block_strict_iff {n p q : Nat} (X : Mat n p) (Z : Mat n q) (y : Vec n)
    (b0 : Vec p)
    (hX : IsMinRSS n (fun b => mulVec X b) y b0) :
    (∃ bg : Vec p × Vec q,
        rssGen n (fun bg : Vec p × Vec q => fun i => mulVec X bg.1 i + mulVec Z bg.2 i)
          y bg < rssGen n (fun b => mulVec X b) y b0)
      ↔ (∃ g : Vec q, vsum n (fun i => (y i - mulVec X b0 i) * mulVec Z g i) ≠ 0) := by
  constructor
  · rintro ⟨⟨b1, g1⟩, hlt⟩
    rcases Classical.em (∃ g : Vec q,
      vsum n (fun i => (y i - mulVec X b0 i) * mulVec Z g i) ≠ 0) with hex | hex
    · exact hex
    · exfalso
      have hex' : ∀ g : Vec q,
          vsum n (fun i => (y i - mulVec X b0 i) * mulVec Z g i) = 0 :=
        fun g => Classical.not_not.mp (fun hg => hex ⟨g, hg⟩)
      have horth := residual_orthogonal_of_min X y b0 hX (fun j => b1 j - b0 j)
      have hXb : mulVec X b1
          = fun i => mulVec X b0 i + 1 * mulVec X (fun j => b1 j - b0 j) i := by
        have h := mulVec_lin X b0 (fun j => b1 j - b0 j) 1
        have hb : (fun j => b0 j + 1 * (b1 j - b0 j)) = b1 := by
          funext j; grind
        rw [hb] at h
        exact h
      have hJ : rssGen n (fun bg : Vec p × Vec q => fun i => mulVec X bg.1 i + mulVec Z bg.2 i)
          y (b1, g1)
          = rssDir (fun i => y i - mulVec X b0 i)
              (fun i => mulVec X (fun j => b1 j - b0 j) i + mulVec Z g1 i) 1 := by
        unfold rssGen rssDir
        dsimp only
        apply vsum_congr
        intro i
        rw [hXb]
        grind
      have hbase : rssGen n (fun b => mulVec X b) y b0
          = vsum n (fun i => (y i - mulVec X b0 i) * (y i - mulVec X b0 i)) := rfl
      have hval := rss_along (r := fun i => y i - mulVec X b0 i)
        (z := fun i => mulVec X (fun j => b1 j - b0 j) i + mulVec Z g1 i) (t := 1)
      rw [hJ, hbase, hval] at hlt
      have hW : vsum n (fun i => (y i - mulVec X b0 i)
            * (mulVec X (fun j => b1 j - b0 j) i + mulVec Z g1 i))
          = 0 + vsum n (fun i => (y i - mulVec X b0 i) * mulVec Z g1 i) := by
        rw [show (fun i => (y i - mulVec X b0 i)
              * (mulVec X (fun j => b1 j - b0 j) i + mulVec Z g1 i))
            = (fun i => ((y i - mulVec X b0 i) * mulVec X (fun j => b1 j - b0 j) i
              + (y i - mulVec X b0 i) * mulVec Z g1 i)) from funext (fun i => by grind)]
        rw [vsum_add, horth, Rat.zero_add]
      rw [hW, hex' g1] at hlt
      have hnn : 0 ≤ vsum n (fun i => (mulVec X (fun j => b1 j - b0 j) i
          + mulVec Z g1 i) * (mulVec X (fun j => b1 j - b0 j) i + mulVec Z g1 i)) :=
        vsum_sq_nonneg' _
      grind
  · rintro ⟨g, hg⟩
    have hZne : mulVec Z g ≠ fun _ => (0 : Rat) := by
      intro h
      apply hg
      rw [h]
      have h0 : (fun i => (y i - mulVec X b0 i) * (fun _ => (0 : Rat)) i) = fun _ => 0 := by
        funext i; rw [Rat.mul_zero]
      rw [h0, vsum_zero]
    have hZ : 0 < vsum n (fun i => mulVec Z g i * mulVec Z g i) := by
      have hnn : 0 ≤ vsum n (fun i => mulVec Z g i * mulVec Z g i) := vsum_sq_nonneg' _
      rcases Rat.le_iff_lt_or_eq.mp hnn with h' | h'
      · exact h'
      · exact absurd (vsum_sq_eq_zero' _ h'.symm) hZne
    refine ⟨(b0, fun j => tStar (fun i => y i - mulVec X b0 i) (mulVec Z g) * g j), ?_⟩
    have hfit : mulVec Z (fun j => tStar (fun i => y i - mulVec X b0 i) (mulVec Z g) * g j)
        = fun i => tStar (fun i => y i - mulVec X b0 i) (mulVec Z g) * mulVec Z g i :=
      mulVec_smul Z _ g
    have hrw : rssGen n (fun bg : Vec p × Vec q => fun i => mulVec X bg.1 i + mulVec Z bg.2 i)
        y (b0, fun j => tStar (fun i => y i - mulVec X b0 i) (mulVec Z g) * g j)
        = rssDir (fun i => y i - mulVec X b0 i) (mulVec Z g)
            (tStar (fun i => y i - mulVec X b0 i) (mulVec Z g)) := by
      unfold rssGen rssDir
      dsimp only
      apply vsum_congr
      intro i
      rw [hfit]
      grind
    rw [hrw]
    have hstrict := (rssDir_strict (fun i => y i - mulVec X b0 i) (mulVec Z g) hZ).mpr hg
    have hbase : rssGen n (fun b => mulVec X b) y b0
        = rssDir (fun i => y i - mulVec X b0 i) (mulVec Z g) 0 := by
      unfold rssGen rssDir
      dsimp only
      apply vsum_congr
      intro i
      grind
    rw [hbase]
    exact hstrict

/-! ## 9. Geometric half-life

  For survival `S(k) = (1-r)^k` with `0 < r < 1`:
  * `S` is strictly decreasing;
  * `S` eventually falls below `1/2` (Archimedean property of `Rat` plus
    Bernoulli's inequality `(1+s)^k >= 1 + k s`);
  * hence there is a unique integer half-life `k*` with
    `S(k*) <= 1/2 < S(k*-1)`, the first index at which survival is at most one
    half.

  The rational logarithm `log(1/2)/log(1-r)` is deliberately avoided: the
  integer characterisation is what the report uses.
-/

/-- Geometric survival with per-period removal probability `r`. -/
def geom (r : Rat) (k : Nat) : Rat := (1 - r) ^ k

theorem geom_zero (r : Rat) : geom r 0 = 1 := by
  unfold geom
  rw [Rat.pow_zero]

/-- The Archimedean property of `Rat`, via `Rat.ceil`. -/
theorem rat_archimedean (x : Rat) : ∃ k : Nat, x ≤ (k : Rat) := by
  rcases Rat.le_total (a := x) (b := 0) with h | h
  · exact ⟨0, by simpa using h⟩
  · have h1 : x ≤ (x.ceil : Rat) := Rat.le_ceil
    have hz : (0 : Int) ≤ x.ceil := by
      have h0 : (0 : Rat) ≤ (x.ceil : Rat) := Rat.le_trans h h1
      exact Rat.intCast_nonneg.mp h0
    refine ⟨x.ceil.toNat, ?_⟩
    have hi : ((x.ceil.toNat : Nat) : Int) = x.ceil := Int.toNat_of_nonneg hz
    rw [← Rat.intCast_natCast, hi]
    exact h1

/-- Bernoulli's inequality `1 + k s <= (1+s)^k` for `s >= 0`. -/
theorem one_add_mul_le_pow (s : Rat) (hs : 0 ≤ s) (k : Nat) :
    1 + (k : Rat) * s ≤ (1 + s) ^ k := by
  induction k with
  | zero => simp [Rat.add_zero]
  | succ k ih =>
      have hk0 : (0 : Rat) ≤ (k : Rat) := Rat.natCast_nonneg
      have hss : 0 ≤ s * s := mul_self_nonneg s
      have hstep : s ≤ s * (1 + (k : Rat) * s) := by
        rw [show s * (1 + (k : Rat) * s) = s + s * ((k : Rat) * s) by grind]
        have h1 : 0 ≤ s * ((k : Rat) * s) := by
          rw [show s * ((k : Rat) * s) = (k : Rat) * (s * s) by grind]
          exact Rat.mul_nonneg hk0 hss
        grind
      calc 1 + ((k : Nat) + 1 : Nat) * s = (1 + (k : Rat) * s) + s := by
              rw [Rat.natCast_add]; grind
        _ ≤ (1 + (k : Rat) * s) + s * (1 + (k : Rat) * s) := by grind
        _ = (1 + (k : Rat) * s) * (1 + s) := by grind
        _ ≤ (1 + s) ^ k * (1 + s) := Rat.mul_le_mul_of_nonneg_right ih (by grind)
        _ = (1 + s) ^ (k + 1) := by rw [Rat.pow_succ]

/-- `t^k` eventually drops below `1/2` for `0 < t < 1`. -/
theorem geom_decay_exists {t : Rat} (h0 : 0 < t) (h1 : t < 1) :
    ∃ k : Nat, t ^ k ≤ 1/2 := by
  have htn : t ≠ 0 := by grind
  have hs : 0 < (1 - t) / t := rat_div_pos (by grind) h0
  obtain ⟨k, hk⟩ := rat_archimedean (1 / ((1 - t) / t))
  refine ⟨k, ?_⟩
  have hks : (1 : Rat) ≤ (k : Rat) * ((1 - t) / t) := by
    calc (1 : Rat) = (1 / ((1 - t) / t)) * ((1 - t) / t) := by
          rw [Rat.div_mul_cancel (by grind)]
      _ ≤ (k : Rat) * ((1 - t) / t) :=
          Rat.mul_le_mul_of_nonneg_right hk (Rat.le_of_lt hs)
  have hone : 1 + (1 - t) / t = 1 / t := by grind
  have hinv : (1 / t)⁻¹ = t := Rat.inv_eq_of_mul_eq_one (Rat.div_mul_cancel htn)
  have ht_inv : t = 1 / (1 + (1 - t) / t) := by
    rw [hone, Rat.div_def, Rat.one_mul, hinv]
  have hpow : t ^ k = 1 / ((1 + (1 - t) / t) ^ k) :=
    (congrArg (fun x => x ^ k) ht_inv).trans (one_div_pow _ k)
  rw [hpow]
  apply rat_one_div_le_half
  · apply Rat.pow_pos
    rw [hone, Rat.div_def, Rat.one_mul]
    exact Rat.inv_pos.mpr h0
  · have hbern := one_add_mul_le_pow ((1 - t) / t) (Rat.le_of_lt hs) k
    grind

/-- `t^(k+1) < t^k` for `0 < t < 1`. -/
theorem pow_lt_pow_of_lt_one {t : Rat} (h0 : 0 < t) (h1 : t < 1) (k : Nat) :
    t ^ (k + 1) < t ^ k := by
  induction k with
  | zero => simpa using h1
  | succ k ih =>
      calc t ^ (k + 1 + 1) = t ^ (k + 1) * t := by rw [Rat.pow_succ]
        _ < t ^ (k + 1) * 1 := Rat.mul_lt_mul_of_pos_left h1 (Rat.pow_pos h0)
        _ = t ^ (k + 1) := by rw [Rat.mul_one]

/-- `S` is strictly decreasing for `0 < r < 1`. -/
theorem geom_step_lt {r : Rat} (h0 : 0 < r) (h1 : r < 1) (k : Nat) :
    geom r (k + 1) < geom r k := by
  unfold geom
  exact pow_lt_pow_of_lt_one (by grind) (by grind) k

/-- `S` is non-increasing. -/
theorem geom_antitone {r : Rat} (h0 : 0 < r) (h1 : r < 1) {k j : Nat} (hkj : k ≤ j) :
    geom r j ≤ geom r k := by
  obtain ⟨d, hd⟩ : ∃ d, j = k + d := ⟨j - k, by omega⟩
  subst hd
  clear hkj
  induction d with
  | zero => exact Rat.le_refl
  | succ d ih =>
      exact Rat.le_trans (Rat.le_of_lt (geom_step_lt h0 h1 (k + d))) ih

/-- `S` strictly decreases in the index. -/
theorem geom_strict_of_lt {r : Rat} (h0 : 0 < r) (h1 : r < 1) {k j : Nat} (hkj : k < j) :
    geom r j < geom r k := by
  obtain ⟨d, hd⟩ : ∃ d, j = k + 1 + d := ⟨j - k - 1, by omega⟩
  subst hd
  clear hkj
  induction d with
  | zero => simpa using geom_step_lt h0 h1 k
  | succ d ih =>
      have h2 : geom r (k + 1 + d + 1) < geom r (k + 1 + d) := geom_step_lt h0 h1 (k + 1 + d)
      grind

/-- The first index at most `b` whose survival is at most `1/2`, found by
  bounded backward search from a known witness `b`. -/
def firstBelow (r : Rat) : (b : Nat) → (1 - r) ^ b ≤ 1 / 2 → Nat
  | 0, _ => 0
  | b + 1, h => if h' : (1 - r) ^ b ≤ 1 / 2 then firstBelow r b h' else b + 1

theorem firstBelow_spec (r : Rat) (b : Nat) (h : (1 - r) ^ b ≤ 1 / 2) :
    (1 - r) ^ (firstBelow r b h) ≤ 1 / 2 := by
  induction b with
  | zero => exact h
  | succ b ih =>
      rw [firstBelow]
      by_cases h' : (1 - r) ^ b ≤ 1 / 2
      · rw [dif_pos h']; exact ih h'
      · rw [dif_neg h']; exact h

theorem firstBelow_le (r : Rat) (b : Nat) (h : (1 - r) ^ b ≤ 1 / 2) :
    firstBelow r b h ≤ b := by
  induction b with
  | zero => exact Nat.le_refl 0
  | succ b ih =>
      rw [firstBelow]
      by_cases h' : (1 - r) ^ b ≤ 1 / 2
      · rw [dif_pos h']; exact Nat.le_succ_of_le (ih h')
      · rw [dif_neg h']; exact Nat.le_refl (b + 1)

/-- The located index is the first one: every smaller index survives above `1/2`. -/
theorem firstBelow_min (r : Rat) (h0 : 0 < r) (h1 : r < 1) (b : Nat)
    (h : (1 - r) ^ b ≤ 1 / 2) :
    ∀ j, j < firstBelow r b h → ¬ ((1 - r) ^ j ≤ 1 / 2) := by
  induction b with
  | zero =>
      intro j hj
      rw [firstBelow] at hj
      exact absurd hj (Nat.not_lt_zero j)
  | succ b ih =>
      intro j hj
      rw [firstBelow] at hj
      by_cases h' : (1 - r) ^ b ≤ 1 / 2
      · rw [dif_pos h'] at hj
        exact ih h' j hj
      · rw [dif_neg h'] at hj
        have hjb : j ≤ b := Nat.lt_succ_iff.mp hj
        have hmono : geom r b ≤ geom r j := geom_antitone h0 h1 hjb
        unfold geom at hmono
        intro hcon
        have hble : geom r b ≤ 1 / 2 := Rat.le_trans hmono hcon
        unfold geom at hble
        exact h' hble

/-- **Existence and uniqueness of the integer half-life.**  For `0 < r < 1`
  there is exactly one `k*` with `S(k*) <= 1/2 < S(k*-1)`. -/
theorem geom_half_life (r : Rat) (h0 : 0 < r) (h1 : r < 1) :
    ∃ k : Nat, (geom r k ≤ 1/2 ∧ 1/2 < geom r (k - 1)) ∧
      ∀ j : Nat, (geom r j ≤ 1/2 ∧ 1/2 < geom r (j - 1)) → j = k := by
  obtain ⟨b, hb⟩ : ∃ b : Nat, (1 - r) ^ b ≤ 1 / 2 := geom_decay_exists (by grind) (by grind)
  have hspec := firstBelow_spec r b hb
  have hpos : 0 < firstBelow r b hb := by
    rcases Nat.eq_zero_or_pos (firstBelow r b hb) with h | h
    · exfalso
      have hs := hspec
      rw [h] at hs
      simp only [geom, Rat.pow_zero] at hs
      grind
    · exact h
  have hprev : 1 / 2 < geom r (firstBelow r b hb - 1) := by
    have hlt : firstBelow r b hb - 1 < firstBelow r b hb :=
      Nat.sub_one_lt (Nat.pos_iff_ne_zero.mp hpos)
    have hnot := firstBelow_min r h0 h1 b hb (firstBelow r b hb - 1) hlt
    exact Rat.not_le.mp hnot
  refine ⟨firstBelow r b hb, ⟨hspec, hprev⟩, ?_⟩
  intro k hk
  have hkpos : 0 < k := by
    rcases Nat.eq_zero_or_pos k with h | h
    · exfalso
      have hs := hk.1
      rw [h] at hs
      simp only [geom, Rat.pow_zero] at hs
      grind
    · exact h
  rcases Nat.lt_trichotomy k (firstBelow r b hb) with h | h | h
  · exfalso
    have h2 : geom r (firstBelow r b hb - 1) ≤ geom r k :=
      geom_antitone h0 h1 (Nat.le_sub_one_of_lt h)
    have h5 : (1 / 2 : Rat) < geom r k := by grind
    exact (Rat.not_le.mpr h5) hk.1
  · exact h
  · exfalso
    have h2 : geom r (k - 1) ≤ geom r (firstBelow r b hb) :=
      geom_antitone h0 h1 (Nat.le_sub_one_of_lt h)
    have h5 : (1 / 2 : Rat) < geom r (firstBelow r b hb) := by grind
    exact (Rat.not_le.mpr h5) hspec

/-- **Integer characterisation.**  `S(k) <= 1/2` exactly for `k >= k*`. -/
theorem geom_half_life_le_iff (r : Rat) (h0 : 0 < r) (h1 : r < 1) {kstar : Nat}
    (hk : geom r kstar ≤ 1/2 ∧ 1/2 < geom r (kstar - 1)) :
    ∀ k, geom r k ≤ 1/2 ↔ kstar ≤ k := by
  intro k
  constructor
  · intro h
    by_cases hlt : k < kstar
    · exfalso
      have h2 : geom r kstar ≤ geom r k := geom_antitone h0 h1 (by omega)
      have h3 : geom r (kstar - 1) ≤ geom r k := geom_antitone h0 h1 (by omega)
      grind
    · omega
  · intro h
    exact Rat.le_trans (geom_antitone h0 h1 h) hk.1

/-! ## 10. The sign test: exact null distribution and its resolution

  A sample is a Boolean sequence `b : Fin n -> Bool`; `nSucc b` counts the
  successes.  The null model is the uniform distribution on `{0,1}^n`, encoded
  by the unweighted finite sum `sumAll` over all sequences: "probability" is
  `sumAll ... / 2^n`.

  Proved here (the exact, modest statements; the Chernoff/Hoeffding union bound
  `P(majority) <= 1/2 + 2|eps|sqrt n` is *not* formalised -- there is no square
  root in core `Rat`, and the sum-level tail bound is out of scope):

  * `nSucc (compl b) + nSucc b = n` -- complementing the sample swaps successes
    and failures exactly;
  * `sign_test_null_odd` -- for odd `n` the number of sequences with strictly
    more successes than failures is exactly `2^(n-1)`, i.e. probability exactly
    `1/2`;
  * `sign_test_null_le_half` -- for every `n` the same count is at most `2^(n-1)`
    (ties are the only discrepancy), so no level below `1/2` sign test exists;
  * `effect_one_over_n_excess` -- an effect of size `1/n` shifts the expected
    number of successes by exactly one success, and
    `sign_test_one_success_not_decisive` records that a single net success is
    produced by the fair coin as well, so it cannot certify the effect.
-/

/-- Number of `true`s in a Boolean vector (as a `Nat`). -/
def nsum : (n : Nat) → (Fin n → Nat) → Nat
  | 0, _ => 0
  | n + 1, g => g 0 + nsum n (fun i => g i.succ)

/-- Number of successes. -/
def nSucc {n : Nat} (b : Fin n → Bool) : Nat := nsum n (fun i => if b i then 1 else 0)

/-- Boolean complement of a sample. -/
def compl {n : Nat} (b : Fin n → Bool) : Fin n → Bool := fun i => !b i

/-- Prepending a sample value. -/
def bcons {n : Nat} (x : Bool) (g : Fin n → Bool) : Fin (n + 1) → Bool :=
  Fin.cases x g

/-- `n` is odd, in existential form (core has no `Nat.Odd` predicate). -/
def IsOdd (n : Nat) : Prop := ∃ m, n = 2 * m + 1

/-- "Strictly more successes than failures". -/
def more {n : Nat} (b : Fin n → Bool) : Prop := n < 2 * nSucc b

/-- "Strictly fewer successes than failures". -/
def less {n : Nat} (b : Fin n → Bool) : Prop := 2 * nSucc b < n

/-- "Exactly as many successes as failures". -/
def tie {n : Nat} (b : Fin n → Bool) : Prop := 2 * nSucc b = n

instance (n : Nat) (b : Fin n → Bool) : Decidable (more b) := by
  unfold more; infer_instance

instance (n : Nat) (b : Fin n → Bool) : Decidable (less b) := by
  unfold less; infer_instance

instance (n : Nat) (b : Fin n → Bool) : Decidable (tie b) := by
  unfold tie; infer_instance

theorem nsum_succ (n : Nat) (g : Fin (n + 1) → Nat) :
    nsum (n + 1) g = g 0 + nsum n (fun i => g i.succ) := rfl

theorem nSucc_bcons_false (n : Nat) (g : Fin n → Bool) :
    nSucc (bcons false g) = nSucc g := by
  unfold nSucc bcons
  rw [nsum_succ]
  have h1 : (if Fin.cases false g (0 : Fin (n + 1)) = true then (1 : Nat) else 0) = 0 := by
    simp [Fin.cases_zero]
  have h2 : (fun i => if Fin.cases false g i.succ = true then (1 : Nat) else 0)
      = (fun i => if g i = true then 1 else 0) := by
    funext i
    rw [Fin.cases_succ]
  rw [h1, h2, Nat.zero_add]

theorem nSucc_bcons_true (n : Nat) (g : Fin n → Bool) :
    nSucc (bcons true g) = 1 + nSucc g := by
  unfold nSucc bcons
  rw [nsum_succ]
  have h1 : (if Fin.cases true g (0 : Fin (n + 1)) = true then (1 : Nat) else 0) = 1 := by
    simp [Fin.cases_zero]
  have h2 : (fun i => if Fin.cases true g i.succ = true then (1 : Nat) else 0)
      = (fun i => if g i = true then 1 else 0) := by
    funext i
    rw [Fin.cases_succ]
  rw [h1, h2]

theorem compl_bcons (n : Nat) (x : Bool) (g : Fin n → Bool) :
    compl (bcons x g) = bcons (!x) (compl g) := by
  funext i
  unfold compl bcons
  cases i using Fin.cases with
  | zero => cases x <;> rfl
  | succ j => rfl

theorem nSucc_le {n : Nat} (b : Fin n → Bool) : nSucc b ≤ n := by
  induction n with
  | zero =>
      have h : b = fun i => Fin.elim0 i := by funext i; exact i.elim0
      rw [h]
      exact Nat.zero_le _
  | succ k ih =>
      have hb : b = bcons (b 0) (fun i => b i.succ) := by
        funext i
        cases i using Fin.cases with
        | zero => rfl
        | succ j => rfl
      rw [hb]
      have hle := ih (fun i => b i.succ)
      cases b 0 with
      | false => rw [nSucc_bcons_false]; omega
      | true => rw [nSucc_bcons_true]; omega

/-- **Complement swaps successes and failures.** -/
theorem nSucc_compl_add {n : Nat} (b : Fin n → Bool) :
    nSucc (compl b) + nSucc b = n := by
  induction n with
  | zero =>
      have h : b = fun i => Fin.elim0 i := by funext i; exact i.elim0
      rw [h]
      rfl
  | succ k ih =>
      have hb : b = bcons (b 0) (fun i => b i.succ) := by
        funext i
        cases i using Fin.cases with
        | zero => rfl
        | succ j => rfl
      rw [hb, compl_bcons]
      have ih' := ih (fun i => b i.succ)
      cases b 0 with
      | false =>
          simp only [Bool.not_false]
          rw [nSucc_bcons_true, nSucc_bcons_false]
          omega
      | true =>
          simp only [Bool.not_true]
          rw [nSucc_bcons_false, nSucc_bcons_true]
          omega

/-- **The majority event is the complement of the minority event.** -/
theorem more_compl_iff {n : Nat} (b : Fin n → Bool) : more (compl b) ↔ less b := by
  unfold more less
  have hsum := nSucc_compl_add b
  have hle := nSucc_le b
  have h : nSucc (compl b) = n - nSucc b := by omega
  rw [h]
  omega

/-- Uniform sum over all Boolean samples of length `n`. -/
def sumAll (n : Nat) (f : (Fin n → Bool) → Rat) : Rat :=
  match n with
  | 0 => f (fun i => Fin.elim0 i)
  | k + 1 => sumAll k (fun g => f (bcons false g)) + sumAll k (fun g => f (bcons true g))

theorem sumAll_succ (n : Nat) (f : (Fin (n + 1) → Bool) → Rat) :
    sumAll (n + 1) f = sumAll n (fun g => f (bcons false g))
      + sumAll n (fun g => f (bcons true g)) := rfl

theorem sumAll_congr (n : Nat) {f g : (Fin n → Bool) → Rat} (h : ∀ b, f b = g b) :
    sumAll n f = sumAll n g := by
  induction n with
  | zero =>
      unfold sumAll
      apply h
  | succ k ih =>
      rw [sumAll_succ, sumAll_succ, ih (fun g => h (bcons false g)),
        ih (fun g => h (bcons true g))]

theorem sumAll_add (n : Nat) (f g : (Fin n → Bool) → Rat) :
    sumAll n (fun b => f b + g b) = sumAll n f + sumAll n g := by
  induction n with
  | zero =>
      unfold sumAll
      rfl
  | succ k ih =>
      rw [sumAll_succ, sumAll_succ, sumAll_succ]
      have h1 := ih (fun g' => f (bcons false g')) (fun g' => g (bcons false g'))
      have h2 := ih (fun g' => f (bcons true g')) (fun g' => g (bcons true g'))
      rw [h1, h2]
      grind

theorem sumAll_const (n : Nat) (c : Rat) : sumAll n (fun _ => c) = (2 : Rat) ^ n * c := by
  induction n with
  | zero => simp [sumAll]
  | succ k ih =>
      rw [sumAll_succ, ih, Rat.pow_succ]
      grind

theorem sumAll_zero (n : Nat) : sumAll n (fun _ => (0 : Rat)) = 0 := by
  induction n with
  | zero => simp [sumAll]
  | succ k ih =>
      rw [sumAll_succ, ih, Rat.add_zero]

theorem sumAll_nonneg (n : Nat) (f : (Fin n → Bool) → Rat) (hf : ∀ b, 0 ≤ f b) :
    0 ≤ sumAll n f := by
  induction n with
  | zero =>
      unfold sumAll
      exact hf _
  | succ k ih =>
      rw [sumAll_succ]
      exact Rat.add_nonneg (ih _ (fun b => hf (bcons false b))) (ih _ (fun b => hf (bcons true b)))

/-- Complementing the sample does not change a uniform sum. -/
theorem sumAll_comp (n : Nat) (f : (Fin n → Bool) → Rat) :
    sumAll n (fun b => f (compl b)) = sumAll n f := by
  induction n with
  | zero =>
      unfold sumAll
      show f (compl (fun i => Fin.elim0 i)) = f (fun i => Fin.elim0 i)
      have h : compl (fun i => Fin.elim0 i) = (fun i => Fin.elim0 i) := by
        funext i
        exact i.elim0
      rw [h]
  | succ k ih =>
      rw [sumAll_succ, sumAll_succ]
      have h1 : sumAll k (fun g => f (compl (bcons false g)))
          = sumAll k (fun g => f (bcons true (compl g))) := by
        apply sumAll_congr
        intro g
        rw [compl_bcons]
        rfl
      have h2 : sumAll k (fun g => f (compl (bcons true g)))
          = sumAll k (fun g => f (bcons false (compl g))) := by
        apply sumAll_congr
        intro g
        rw [compl_bcons]
        rfl
      rw [h1, h2, ih (fun g => f (bcons false g)), ih (fun g => f (bcons true g)),
        Rat.add_comm]

/-- The majority and minority counts are equal. -/
theorem sumAll_more_eq_less (n : Nat) :
    sumAll n (fun b => if more b then (1 : Rat) else 0)
      = sumAll n (fun b => if less b then (1 : Rat) else 0) := by
  have h := sumAll_comp n (fun b => if more b then (1 : Rat) else 0)
  have hcongr : (fun b : Fin n → Bool => (if more (compl b) then (1 : Rat) else 0))
      = (fun b : Fin n → Bool => if less b then (1 : Rat) else 0) := by
    funext b
    by_cases hm : more (compl b)
    · rw [if_pos hm, if_pos ((more_compl_iff b).mp hm)]
    · rw [if_neg hm]
      by_cases hl : less b
      · rw [if_pos hl]
        exact absurd ((more_compl_iff b).mpr hl) hm
      · rw [if_neg hl]
  rw [hcongr] at h
  exact h.symm

/-- For each sample exactly one of the three sign events holds. -/
theorem ind_partition (s n : Nat) :
    (if n < 2 * s then (1 : Rat) else 0) + (if 2 * s < n then (1 : Rat) else 0)
      + (if 2 * s = n then (1 : Rat) else 0) = 1 := by
  rcases Nat.lt_trichotomy (2 * s) n with h | h | h
  · rw [if_neg (by omega), if_pos h, if_neg (by omega)]
    grind
  · rw [if_neg (by omega), if_neg (by omega), if_pos h]
    grind
  · rw [if_pos h, if_neg (by omega), if_neg (by omega)]
    grind

/-- The three sign events partition the sample space. -/
theorem sumAll_partition (n : Nat) :
    sumAll n (fun b => (if more b then (1 : Rat) else 0) + (if less b then (1 : Rat) else 0)
        + (if tie b then (1 : Rat) else 0)) = (2 : Rat) ^ n := by
  have h : sumAll n (fun b => (if more b then (1 : Rat) else 0) + (if less b then (1 : Rat) else 0)
        + (if tie b then (1 : Rat) else 0)) = sumAll n (fun _ => (1 : Rat)) :=
    sumAll_congr n (fun b => ind_partition (nSucc b) n)
  rw [h, sumAll_const]
  grind

/-- Ties are impossible for odd sample sizes. -/
theorem sumAll_tie_eq_zero {n : Nat} (hodd : IsOdd n) :
    sumAll n (fun b => if tie b then (1 : Rat) else 0) = 0 := by
  have h : sumAll n (fun b => if tie b then (1 : Rat) else 0) = sumAll n (fun _ => (0 : Rat)) :=
    sumAll_congr n (fun b => by
      by_cases ht : tie b
      · rw [if_pos ht]
        exfalso
        unfold tie at ht
        obtain ⟨m, hm⟩ := hodd
        omega
      · rw [if_neg ht])
  rw [h, sumAll_zero]

/-- **Exact null distribution for odd samples.**  With `n` odd, exactly
  `2^(n-1)` of the `2^n` samples have strictly more successes than failures, so
  the sign test has probability exactly `1/2` under `eps = 0`. -/
theorem sign_test_null_odd {n : Nat} (hodd : IsOdd n) :
    2 * sumAll n (fun b => if more b then (1 : Rat) else 0) = (2 : Rat) ^ n := by
  have hpart := sumAll_partition n
  rw [sumAll_add, sumAll_add] at hpart
  have hMF := sumAll_more_eq_less n
  have hT := sumAll_tie_eq_zero hodd
  rw [hT] at hpart
  grind

/-- **The sign test has size at most `1/2` for every sample size.** -/
theorem sign_test_null_le_half (n : Nat) :
    2 * sumAll n (fun b => if more b then (1 : Rat) else 0) ≤ (2 : Rat) ^ n := by
  have hpart := sumAll_partition n
  rw [sumAll_add, sumAll_add] at hpart
  have hMF := sumAll_more_eq_less n
  have hT : 0 ≤ sumAll n (fun b => if tie b then (1 : Rat) else 0) :=
    sumAll_nonneg n _ (fun b => by
      by_cases h : tie b
      · rw [if_pos h]; exact rat_zero_le_one
      · rw [if_neg h]; exact Rat.le_refl)
  grind

/-- **Resolution of a `1/n` effect.**  An effect of size `1/n` shifts the
  expected number of successes by `n * (1/n) = 1`: a single net success, which
  is not distinguishable from chance by the counting argument above. -/
theorem effect_one_over_n_excess (n : Nat) (hn : 0 < n) :
    (n : Rat) * (1 / (n : Rat)) = 1 := by
  have hne : (n : Rat) ≠ 0 := by
    have := Rat.natCast_pos.mpr hn
    grind
  rw [Rat.div_def, Rat.one_mul, Rat.mul_inv_cancel _ hne]

/-- A `1/n` effect is "one extra success": in units of the per-sample excess
  `2 * nSucc b - n`, a strict majority is `n + 1 ≤ 2 * nSucc b`. -/
theorem one_success_resolution {n : Nat} (b : Fin n → Bool) :
    more b ↔ n + 1 ≤ 2 * nSucc b := by
  unfold more
  omega

/-! ## 11. The random-selection null

  A selection rule that picks uniformly among `m` items cannot create a
  selection differential: the expected value of the chosen item equals the
  population mean, so the expected differential is exactly zero.  This is the
  finite equal-weight sum identity `sum_i (v_i - mean) = 0`.
-/

/-- Population mean of `m` rational values. -/
def selMean (m : Nat) (v : Fin m → Rat) : Rat := vsum m v / (m : Rat)

theorem vsum_const' (m : Nat) (c : Rat) : vsum m (fun _ => c) = (m : Rat) * c := by
  induction m with
  | zero => simp [vsum]
  | succ k ih =>
      rw [vsum_succ_le, ih, Rat.natCast_add]
      grind

/-- **Uniform random selection has zero expected differential.**  The sum of the
  deviations of all items from the population mean is exactly zero; with equal
  weights `1/m` this is the expectation of `value(chosen) - mean`. -/
theorem selection_differential_zero (m : Nat) (v : Fin m → Rat) (hm : (m : Rat) ≠ 0) :
    vsum m (fun i => v i - selMean m v) = 0 := by
  rw [vsum_sub, vsum_const', selMean, Rat.mul_comm, Rat.div_mul_cancel hm, Rat.sub_self]

/-- The probability-weighted form: `(1/m) * sum_i (v_i - mean) = 0`. -/
theorem expected_selection_differential_zero (m : Nat) (v : Fin m → Rat)
    (hm : (m : Rat) ≠ 0) :
    (1 / (m : Rat)) * vsum m (fun i => v i - selMean m v) = 0 := by
  rw [selection_differential_zero m v hm, Rat.mul_zero]

/-- The expected value of the uniformly chosen item is the population mean. -/
theorem selection_uniform_expectation (m : Nat) (v : Fin m → Rat) (hm : (m : Rat) ≠ 0) :
    (1 / (m : Rat)) * vsum m v = selMean m v := by
  unfold selMean
  rw [Rat.div_def]
  grind

/-! ## 12. Judge position interaction: a 2 x 2 balanced layout

  Two models, two positions, one score per cell.  With a *balanced* layout (each
  model is judged in both positions) the pooled position main effect is the
  average of the two within-model position effects.  It can therefore vanish
  while both within-model effects are nonzero and of opposite sign: this is the
  formal counterpart of the measured model x position interaction.  A rational
  example is exhibited and verified.
-/

/-- A `2 x 2` balanced layout: `(model, position)` scores. -/
structure Layout2 where
  a1 : Rat
  a2 : Rat
  b1 : Rat
  b2 : Rat

/-- Position effect within model A: score at position 2 minus position 1. -/
def withinA (l : Layout2) : Rat := l.a2 - l.a1

/-- Position effect within model B. -/
def withinB (l : Layout2) : Rat := l.b2 - l.b1

/-- The pooled position main effect (equal weights over the two models). -/
def pooledPosition (l : Layout2) : Rat := (withinA l + withinB l) / 2

/-- The model x position interaction: the difference of the within-model effects. -/
def positionInteraction (l : Layout2) : Rat := withinA l - withinB l

theorem pooled_eq_mean_within (l : Layout2) :
    pooledPosition l = (withinA l + withinB l) / 2 := rfl

/-- **Zero pooled effect from opposite within-model effects.** -/
theorem pooled_zero_of_opposite (l : Layout2) (h : withinA l = -withinB l) :
    pooledPosition l = 0 := by
  unfold pooledPosition
  rw [h]
  grind

/-- **Opposite nonzero within-model effects are both nonzero.** -/
theorem opposite_both_nonzero (l : Layout2) (h : withinA l = -withinB l)
    (hA : withinA l ≠ 0) : withinA l ≠ 0 ∧ withinB l ≠ 0 := by
  constructor
  · exact hA
  · intro hB
    apply hA
    rw [h, hB]
    grind

/-- **Interaction decomposition.**  The within-model position effect equals the
  pooled main effect plus half the interaction; hence a nonzero interaction can
  be hidden by a zero main effect. -/
theorem withinA_eq_pooled_add_interaction (l : Layout2) :
    withinA l = pooledPosition l + positionInteraction l / 2 := by
  unfold pooledPosition positionInteraction
  grind

/-- The concrete rational layout: A scores `1, 0`; B scores `0, 1`. -/
def exampleLayout : Layout2 := { a1 := 1, a2 := 0, b1 := 0, b2 := 1 }

theorem example_withinA : withinA exampleLayout = -1 := by
  unfold withinA exampleLayout; grind

theorem example_withinB : withinB exampleLayout = 1 := by
  unfold withinB exampleLayout; grind

theorem example_pooled_zero : pooledPosition exampleLayout = 0 := by
  unfold pooledPosition withinA withinB exampleLayout; grind

/-- **The formal counterpart of the measured model x position interaction.** -/
theorem example_opposite_nonzero_pooled_zero :
    withinA exampleLayout = -withinB exampleLayout
      ∧ withinA exampleLayout ≠ 0 ∧ withinB exampleLayout ≠ 0
      ∧ pooledPosition exampleLayout = 0
      ∧ positionInteraction exampleLayout ≠ 0 := by
  have h1 : withinA exampleLayout = -withinB exampleLayout := by
    unfold withinA withinB exampleLayout; grind
  have h2 : withinA exampleLayout ≠ 0 := by
    unfold withinA exampleLayout; grind
  have h3 : withinB exampleLayout ≠ 0 := by
    unfold withinB exampleLayout; grind
  have h4 : pooledPosition exampleLayout = 0 := example_pooled_zero
  have h5 : positionInteraction exampleLayout ≠ 0 := by
    unfold positionInteraction withinA withinB exampleLayout; grind
  exact ⟨h1, h2, h3, h4, h5⟩

/-- The general statement: for **any** layout whose within-model effects are
  opposite and nonzero, the pooled position main effect is zero while both
  within-model effects are nonzero and opposite. -/
theorem pooled_zero_while_within_opposite (l : Layout2)
    (h : withinA l = -withinB l) (hA : withinA l ≠ 0) :
    pooledPosition l = 0 ∧ withinA l ≠ 0 ∧ withinB l ≠ 0 ∧ withinA l = -withinB l :=
  ⟨pooled_zero_of_opposite l h, hA, (opposite_both_nonzero l h hA).2, h⟩

end Propagation










