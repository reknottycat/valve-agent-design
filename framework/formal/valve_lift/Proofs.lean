import Specification
import Mathlib.Tactic.FieldSimp
import Mathlib.Tactic.NormNum
import Mathlib.Tactic.Ring

namespace ValveLift

theorem boreArea_positive : BoreAreaPositive := by
  intro diameter hD
  unfold boreArea
  exact div_pos (mul_pos Real.pi_pos (sq_pos_of_pos hD)) (by norm_num)

theorem curtainArea_nonnegative : CurtainAreaNonnegative := by
  intro diameter lift hD hh
  unfold curtainArea
  exact mul_nonneg (le_of_lt (mul_pos Real.pi_pos hD)) hh

theorem areaRatio_identity : AreaRatioIdentity := by
  intro diameter lift hD
  unfold areaRatio curtainArea boreArea
  field_simp [Real.pi_ne_zero, ne_of_gt hD]
  ring

theorem equalArea_threshold : EqualAreaThreshold := by
  intro diameter lift hD
  have hpd : 0 < Real.pi * diameter := mul_pos Real.pi_pos hD
  have hid : boreArea diameter = (Real.pi * diameter) * (diameter / 4) := by
    unfold boreArea
    ring
  rw [hid]
  exact mul_le_mul_left hpd

theorem curtainArea_monotone : CurtainAreaMonotone := by
  intro diameter lift₁ lift₂ hD h12
  unfold curtainArea
  exact mul_le_mul_of_nonneg_left h12 (le_of_lt (mul_pos Real.pi_pos hD))

theorem equalArea_ratio_one : EqualAreaRatioOne := by
  intro diameter hD
  rw [areaRatio_identity diameter (diameter / 4) hD]
  field_simp [ne_of_gt hD]

end ValveLift
