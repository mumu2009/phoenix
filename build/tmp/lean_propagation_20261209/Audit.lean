import Main

open Propagation

/-! Axiom audit, part 1: the original v10.1 propagation development. -/

#print axioms lsum_map_add
#print axioms lsum_map_mul_left
#print axioms Sxy_eq
#print axioms Sfy_eq
#print axioms betaHat_eq
#print axioms betaHat_eq_expected_add_noise
#print axioms omitted_variable_estimator_biased
#print axioms two_regressor_recovers
#print axioms short_regression_unbiased_of_orthogonal
#print axioms ar1_increment
#print axioms ar1_increment_content_invariant
#print axioms ar1_next_content_invariant
#print axioms ar1_increment_depends_on_content
#print axioms survival_nonneg
#print axioms survival_le_one
#print axioms survival_bounds
#print axioms survival_antitone
#print axioms survival_strict_antitone
#print axioms survival_geometric
#print axioms ci_halfwidth_decreases
#print axioms materiality_gate_independent_of_n

/-! Axiom audit, part 2: the broadened development (2026-12-11). -/

-- Section 7: general OVB in matrix form
#print axioms ovb_matrix_formula
#print axioms ovb_matrix_single
#print axioms betaHat_eq_ols
#print axioms bias_identity_from_matrix_ovb
#print axioms gram_apply
#print axioms gramCross_apply
#print axioms mat1_hasInverse

-- Section 8: sequential R^2 monotonicity
#print axioms rss_along
#print axioms rssDir_min
#print axioms rssDir_strict
#print axioms rss_add_block_le
#print axioms residual_orthogonal_of_min
#print axioms rss_add_block_strict_iff

-- Section 9: geometric half-life
#print axioms rat_archimedean
#print axioms one_add_mul_le_pow
#print axioms geom_decay_exists
#print axioms geom_step_lt
#print axioms geom_antitone
#print axioms geom_strict_of_lt
#print axioms firstBelow_spec
#print axioms firstBelow_le
#print axioms firstBelow_min
#print axioms geom_half_life
#print axioms geom_half_life_le_iff

-- Section 10: sign test
#print axioms nSucc_compl_add
#print axioms more_compl_iff
#print axioms sumAll_partition
#print axioms sumAll_more_eq_less
#print axioms sumAll_tie_eq_zero
#print axioms sign_test_null_odd
#print axioms sign_test_null_le_half
#print axioms effect_one_over_n_excess
#print axioms one_success_resolution

-- Section 11: random-selection null
#print axioms selection_differential_zero
#print axioms expected_selection_differential_zero
#print axioms selection_uniform_expectation

-- Section 12: judge position interaction
#print axioms pooled_zero_of_opposite
#print axioms opposite_both_nonzero
#print axioms withinA_eq_pooled_add_interaction
#print axioms example_opposite_nonzero_pooled_zero
#print axioms pooled_zero_while_within_opposite
