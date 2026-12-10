import Proofs

/- This deliberately changes D / 4 to D / 3. It must not compile. -/
example :
    ∀ diameter lift : ℝ, 0 < diameter →
      (ValveLift.boreArea diameter ≤ ValveLift.curtainArea diameter lift ↔
        diameter / 3 ≤ lift) :=
  ValveLift.equalArea_threshold
