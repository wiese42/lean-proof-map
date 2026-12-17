import OneOverN.Sequence

/-!
# Archimedes

The terms of the sequence get as small as we like.
-/

namespace OneOverN

/-- For every $\varepsilon > 0$ there is an $N \ge 1$ with $a_N < \varepsilon$, because the real
numbers are Archimedean: some natural number exceeds $1/\varepsilon$. -/
theorem exists_small {ε : ℝ} (hε : 0 < ε) : ∃ N : ℕ, 1 ≤ N ∧ a N < ε := by
  obtain ⟨N, hN⟩ := exists_nat_gt (1 / ε)
  have hN0 : (0 : ℝ) < N := lt_trans (one_div_pos.mpr hε) hN
  refine ⟨N, by exact_mod_cast hN0, ?_⟩
  unfold a
  rw [div_lt_iff₀ hN0]
  rw [div_lt_iff₀ hε] at hN
  linarith [mul_comm (N : ℝ) ε]

end OneOverN
