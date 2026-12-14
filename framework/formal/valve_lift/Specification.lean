import Mathlib.Analysis.SpecialFunctions.Trigonometric.Basic

/-!
# Frozen mathematical specification: ideal valve curtain area

This specification uses one common reference diameter, with diameter and lift in
the same length unit. The physical use domain is `0 < diameter` and `0 ≤ lift`.
The definitions are an ideal geometric screen. They do not assert that a real
valve seat has this diameter or that this screen is its minimum flow section.
No pressure-loss, natural-lift, CFD, or design-optimality claim is made here.

The proposition definitions below are the fixed proof obligations. Repair may
change proof bodies in `Proofs.lean`, but must not change this file. A changed
definition, assumption, or proposition requires a new specification version.
-/

namespace ValveLift

noncomputable section

def boreArea (diameter : ℝ) : ℝ := Real.pi * diameter ^ 2 / 4

def curtainArea (diameter lift : ℝ) : ℝ := Real.pi * diameter * lift

def areaRatio (diameter lift : ℝ) : ℝ :=
  curtainArea diameter lift / boreArea diameter

def BoreAreaPositive : Prop :=
  ∀ diameter : ℝ, 0 < diameter → 0 < boreArea diameter

def CurtainAreaNonnegative : Prop :=
  ∀ diameter lift : ℝ, 0 < diameter → 0 ≤ lift → 0 ≤ curtainArea diameter lift

def AreaRatioIdentity : Prop :=
  ∀ diameter lift : ℝ, 0 < diameter → areaRatio diameter lift = 4 * lift / diameter

def EqualAreaThreshold : Prop :=
  ∀ diameter lift : ℝ, 0 < diameter →
    (boreArea diameter ≤ curtainArea diameter lift ↔ diameter / 4 ≤ lift)

def CurtainAreaMonotone : Prop :=
  ∀ diameter lift₁ lift₂ : ℝ, 0 < diameter → lift₁ ≤ lift₂ →
    curtainArea diameter lift₁ ≤ curtainArea diameter lift₂

def EqualAreaRatioOne : Prop :=
  ∀ diameter : ℝ, 0 < diameter → areaRatio diameter (diameter / 4) = 1

end

end ValveLift
