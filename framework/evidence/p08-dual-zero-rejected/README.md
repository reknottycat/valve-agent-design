# polyDualMesh0 copy-only diagnostic — not CFD release
Official1912 polyDualMesh, 0degree numerical feature-angle parameter, no overwrite/no scaling/no solver. Source graded266705-tet nativecase unchanged by SHAmanifest. Single nativeconversion4.850s/515817472BpeakRSS, unique1/polyMesh. New101802cells,967259faces;132patchnames/order/nonempty preserved. Inlet/outletareas agree at floatingpoint precision;bbox unchanged; signed totalvolume unchanged .06370189622722695m3.

STOP: fluid_proxy cellZone is empty. Originalzone covered exactly266705sourcecells once. Official1912 meshDualiser.C regular point→dualcell addCell uses zoneID−1 (lines1030–1036/1098–1104); multicell branch inherits zone. Thus recoverablemetadata issue is plausible; no zone edited yet.

Additional readonly diagnostics are NOT nativequality verdicts: polygon fan/divergence produces71nonpositivecells,min−3.729577952230149e−8m3. Nonplanar/concavepolygon interpretation must be reviewed;no automatic accept/reject claim from this custommetric. Boundarychecks inspect allvertices bothdirections and atmost300newfacecentroidsperpatch. Nearest12trianglecentroid shortlist gives witness distances or upperbounds only, NOT globalnearest/Hausdorff proof. Reversemax upperbound.0004405206885m; forwardnear roundoff. No continuoussurfaceproof or originalCADgapqualification completed. Stop pendingparentreview;no checkMesh executed.

Outputfootprint incident: -case does not setcwd; featureOBJ diagnostics were written in scratchcwd. Copied to evidence/cwd-diagnostics, no cleanup elsewhere. Future runner now explicitlysets cwd=newroot. HarmlessPython subprocess test proved explicitcwd/env and relativeoutputcontainment (evidence/cwd-preflight), no native rerun. An initial test used missing /usr/local/bin/python, then corrected to actualsys.executable. Initialfidelity parser hit inspect.py stdlibnamecollision; renamedinspect_case.py. Parser handles multiline OpenFOAMfaces and total967259count. Scripts/logs preservepartial failures.

Read-only zone source: https://sources.debian.org/data/main/o/openfoam/1912.200626-3/applications/utilities/mesh/manipulation/polyDualMesh/meshDualiser.C

## Final native diagnostic (separately authorized)
checkMesh explicitly inspected -time1 with explicitcwd/env; no zone repair. **Failed10** despite exit0. Native55zero/negativevolume cells,min−2.72497149083334e−8m3; maxnonorthogonality174.5467588deg/983errors; maxskew1098.862364/14299highskewfaces;5877incorrectfacepyramids;84260concavecells. Numericalpolyhedralmethod failed on this0degreecandidate, notmerelymetadata loss. Native5.928s,765849600BpeakRSS; sourceanddualcorehashesunchanged. Stop: no param retry, zone editing or CFD. Previous custom71nonpositivecell count is NOT substituted for official55; differentdecomposition metrics explicitly retained.


> **2026-12-28 归档状态：** 本文原始观察与结论不变。大体积历史代理网格/数值场/混合包已从当前 Git 树迁出；原件按固定提交、SHA-256 与合卷顺序恢复，日志与轻量证据按统一索引追溯。 [历史证据归档与恢复](../../docs/rd-foundation/retired-mesh-evidence/README.md)。
