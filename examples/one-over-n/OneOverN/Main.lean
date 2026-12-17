import OneOverN.Archimedes
import OneOverN.Tail

/-!
# 1/n tends to 0

The main theorem, from the three lemmas before it.
-/

open Filter Topology

namespace OneOverN

/-- **The sequence $1/n$ tends to $0$.** -/
theorem tendsto_zero : Tendsto a atTop (𝓝 0) := by
  rw [Metric.tendsto_atTop]
  intro ε hε
  obtain ⟨N, hN, hNε⟩ := exists_small hε
  refine ⟨N, fun n hn => ?_⟩
  rw [Real.dist_eq, sub_zero, abs_of_nonneg (a_nonneg n)]
  exact tail_small hN hNε hn

end OneOverN
