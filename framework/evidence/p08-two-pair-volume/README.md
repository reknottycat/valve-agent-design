# Two-pair correction: actual3D generation and basic topology readback PASS, quality NOT accepted

Onefresh3D generation with originalcoarseglobalsettings and exact validated guide4mm/retainer1mm completeboundarycontrols. SourceCAD hashunchanged. AbortOnError0 enables fullerrors; success determined byactual savedMSHreadback, notreturncode. Gmsh performed its existingdefault optimization insidegenerate; noextraoptimization calls,retries orflowcalculations.

## Actual saved mesh
230553tetrahedra,85918nodes. Allsignedtetvolumes strictlypositive, minimum8.8900945e-6mm³; independentcoordinate crossproduct calculation.165428boundarytetfaces matchsurface triangles exactly, no missing/extra/duplicateboundarytriangles.378392internalfaces eachincidentto2tets. Physicalrolemap132/132matches originalsourceIDs; inlet79/outlet34 retained. Actualfullmeshfile namedfresh-local-surface.msh forscriptlineage; despitefilename it contains type4tetrahedra, confirmedreadback.

82.5584s wall,528420864bytes sampledRSS;180s/2GiB/4GiB caps nothit. Complete28faceclosure9491triangles,165428surface triangles.

## Local geometry remains verified on finalactualsurface
Bothguidecylinders retain maxfacet inwarderrors~.118536/.124473mm<.2;guide separationlowerbound~.881464mm. Bothretainercylinders retain~.007174/.006039mm<.02;retainer separationlowerbound~.092826mm. See preciseverification.json. These arelocalizedgeometryguards, notCFDdiscretizationaccuracycertification.

## Unclosed quality/accuracy concerns
Gmshwarning:172ill-shapedtets remain,0errors. This uses Gmsh's own warningmetric, not necessarily minSICNthreshold.
IndependentminSICN percentiles(min,P1,P5,P50,P95,max):.00252843,.0235265,.0389772,.106729,.843389,.999808. None nonpositive, but many lowqualityelements.
Totalvolume63702489.81644mm³ vsCAD64142426.1438mm³,relativeerror−.00685874 (−.685874%). This largelyreflects coarseglobalcurvedgeometry; no acceptance threshold asserted.
NoCFD, nativecheckMesh, boundarylayer/wallresolution assessment, globalmesh-independence, physicalflowvalidation orengineeringrelease. Source is explicitlya seal-omittedproxy; do notclaimfinalmanufacturinggeometryqualification.

## Deliverable boundary
Claim: identifiedPLCguideandretainercrossings repaired sufficiently forglobaltetmeshgeneration andbasicboundarytopology/positive-volume validation.
Do NOTclaim: allengineeringvalidationfinished, finalflowresults, orproductionready. Nextqualitywork should locate poorcells and assess their relevance to narrowregions beforeblindglobalrefinement; notexecutedhere.

Evidence includesactualMSH, allscripts,rawlog includingwarning, monitors, source/rolemap, full-facetanalysis, coordinate-basedtetvolumes, faceincidences,qualitydistribution andsourcehash.


> **2026-12-28 归档状态：** 本文原始观察与结论不变。大体积历史代理网格/数值场/混合包已从当前 Git 树迁出；原件按固定提交、SHA-256 与合卷顺序恢复，日志与轻量证据按统一索引追溯。 [历史证据归档与恢复](../../docs/rd-foundation/retired-mesh-evidence/README.md)。
