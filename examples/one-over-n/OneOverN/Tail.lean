import OneOverN.Sequence

/-!
# The tail of the sequence

Once a term is small, all later terms are small too.
-/

namespace OneOverN

/-- If $N \ge 1$ and $a_N < \varepsilon$, then $a_n < \varepsilon$ for every $n \ge N$. -/
theorem tail_small {ε : ℝ} {N n : ℕ} (hN : 1 ≤ N) (hNε : a N < ε) (hn : N ≤ n) : a n < ε :=
  lt_of_le_of_lt (a_antitone hN hn) hNε

end OneOverN
