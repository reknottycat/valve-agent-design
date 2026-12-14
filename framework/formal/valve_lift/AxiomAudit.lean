import Proofs

example : ValveLift.BoreAreaPositive := ValveLift.boreArea_positive
example : ValveLift.CurtainAreaNonnegative := ValveLift.curtainArea_nonnegative
example : ValveLift.AreaRatioIdentity := ValveLift.areaRatio_identity
example : ValveLift.EqualAreaThreshold := ValveLift.equalArea_threshold
example : ValveLift.CurtainAreaMonotone := ValveLift.curtainArea_monotone
example : ValveLift.EqualAreaRatioOne := ValveLift.equalArea_ratio_one

#print axioms ValveLift.boreArea_positive
#print axioms ValveLift.curtainArea_nonnegative
#print axioms ValveLift.areaRatio_identity
#print axioms ValveLift.equalArea_threshold
#print axioms ValveLift.curtainArea_monotone
#print axioms ValveLift.equalArea_ratio_one
