import Mathlib.Analysis.SpecificLimits.Basic

/-!
# The sequence 1/n

The sequence $a_n = 1/n$ and two simple facts about it.
-/

namespace OneOverN

/-- The sequence $a_n = 1/n$. In Lean, division by zero gives zero, so $a_0 = 0$. -/
noncomputable def a (n : ℕ) : ℝ := 1 / n

/-- Every term is non-negative: $0 \le a_n$. -/
theorem a_nonneg (n : ℕ) : 0 ≤ a n := by
  unfold a
  positivity

/-- The terms decrease: if $1 \le m \le n$ then $a_n \le a_m$. -/
theorem a_antitone {m n : ℕ} (hm : 1 ≤ m) (hmn : m ≤ n) : a n ≤ a m := by
  unfold a
  have hm' : (0 : ℝ) < m := by exact_mod_cast hm
  have hmn' : (m : ℝ) ≤ n := by exact_mod_cast hmn
  exact one_div_le_one_div_of_le hm' hmn'

end OneOverN
