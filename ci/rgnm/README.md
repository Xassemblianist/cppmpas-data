# RGNMA ... RGNMH: the config_noahmp_iopt_* options of the Noah-MP land surface scheme

Each case is RGNMP's package (`ci/rgnmp/README.md`: RG's 240-km x1.10242 mesh and init, RGSST's generated namelist and
streams with `config_lsm_scheme = 'sf_noahmp'`, a 24 h forecast with history every 6 h, diagnostics every 3 h and the
restart every 12 h, then the restart phase from `restart.2026-10-12_12.00.00.nc` to 24:00) with values of the
`&physics_lsm_noahmp` options changed in place (`ci/cases.py` `NOAHMP_CASES`; RGNMP's namelist writes all 23 at their
Registry defaults). The restart phase runs in every case, so each changed value is also checked across a restart.

| Case | dveg | crs | btr | runsrf | runsub | sfc | frz | inf | rad | alb | snf | tksno | tbot | stc | gla | rsf | soil |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| RGNMP (defaults) | 4 | 1 | 1 | 3 | 3 | 1 | 1 | 1 | 3 | 1 | 1 | 1 | 2 | 1 | 1 | 4 | 1 |
| RGNMA | 1 | 2 | 2 | 1 | 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 1 | 2 | 2 | 1 | 2 |
| RGNMB | 2 | 1 | 3 | 2 | 2 | 1 | 1 | 1 | 2 | 1 | 3 | 3 | 2 | 3 | 1 | 2 | 3 |
| RGNMC | 3 | 2 | 1 | 4 | 4 | 2 | 2 | 1 | 3 | 2 | 4 | 4 | 1 | 1 | 2 | 3 | 1 |
| RGNMD | 5 | 1 | 2 | 5 | 3 | 1 | 1 | 2 | 1 | 1 | 5 | 5 | 2 | 2 | 1 | 4 | 2 |
| RGNME | 6 | 2 | 3 | 6 | 6 | 1 | 2 | 1 | 2 | 2 | 2 | 2 | 1 | 3 | 2 | 1 | 3 |
| RGNMF | 7 | 1 | 1 | 7 | 7 | 2 | 1 | 2 | 1 | 1 | 3 | 3 | 2 | 1 | 1 | 2 | 1 |
| RGNMG | 8 | 2 | 2 | 3 | 8 | 1 | 2 | 2 | 2 | 2 | 4 | 4 | 1 | 2 | 2 | 3 | 2 |
| RGNMH | 9 | 1 | 3 | 1 | 1 | 2 | 1 | 1 | 1 | 1 | 5 | 5 | 2 | 3 | 1 | 1 | 3 |

pedo stays 1, infdv 1, crop, irr, irrm and tdrn 0 in every case (below).

## How MPAS uses the options (v8.4.2)

`mpas_atmphys_lsm_noahmpinit.F:144-214` reads them; `drivers/mpas/ConfigVarInTransferMod.F90:38-60` copies them into
the Noah-MP namelist type. Files below are under `src/core_atmosphere/physics/physics_noahmp/` (src/ unless named).

| Option | Values the code has | Where |
| --- | --- | --- |
| dveg | 1-9 (else `stop`) | PhenologyMainMod.F90:73 (LAI from the table: 1, 3, 4), :94 (LAI as read: 7, 8, 9; MPAS's `lai` is the scheme's own state), :135-144 (vegetation fraction: input 1, 6, 7; from LAI 2, 3, 8; annual maximum 4, 5, 9), :158 (dynamic vegetation 2, 5, 6: BiochemNatureVegMain, NoahmpMainMod.F90:110) |
| crs | 1, 2 | SurfaceEnergyFluxVegetatedMod.F90:249 (Ball-Berry), :255 (Jarvis) |
| btr | 1, 2, 3 | SoilWaterTranspirationMod.F90:59, 63, 70 |
| runsrf | 1-8 | SoilWaterMainMod.F90:143-150, 166-169 |
| runsub | 1-8 | SoilWaterMainMod.F90:137, 192-252; SoilWaterDiffusionRichardsMod.F90:91-133; SoilMoistureSolverMod.F90:91; drivers/mpas/NoahmpInitMainMod.F90:145, 246 (6, 7, 8 take every branch of 3) |
| sfc | 1, 2 | SurfaceEnergyFluxVegetatedMod.F90:230-231, 400; SurfaceEnergyFluxBareGroundMod.F90:131-132, 204 |
| frz | 1, 2 | SoilSnowWaterPhaseChangeMod.F90:118, 124 |
| inf | 1, 2 | SoilWaterDiffusionRichardsMod.F90:85, 94 |
| rad | 1, 2, 3 | CanopyRadiationTwoStreamMod.F90:105, 118, 122 |
| alb | 1, 2 | SurfaceAlbedoMod.F90:122-123, SurfaceAlbedoGlacierMod.F90:63-64 (SnowAgingBats runs in daylight whatever alb) |
| snf | 1-5 | AtmosForcingMod.F90:89-168 |
| tksno | 1-5 | SnowThermalPropertyMod.F90:66-75 |
| tbot | 1, 2 | SoilSnowThermalDiffusionMod.F90:94-97, GlacierThermalDiffusionMod.F90:94-97 |
| stc | 1, 2, 3 | EnergyMainMod.F90:318, EnergyMainGlacierMod.F90:151, SoilSnowThermalDiffusionMod.F90:112-115, GlacierThermalDiffusionMod.F90:112-115, SurfaceEnergyFlux*Mod.F90 (184-188, 370-374) |
| gla | 1, 2 | GlacierPhaseChangeMod.F90:130-420, SnowpackHydrologyGlacierMod.F90:74-94, WaterMainGlacierMod.F90:118-141, SurfaceEnergyFluxGlacierMod.F90:148, 188 |
| rsf | 1-4 | ResistanceGroundEvaporationMod.F90:63-80 |
| soil | 1, 2, 3 (4: MPAS stops) | drivers/mpas/ConfigVarInTransferMod.F90:114-123 (2: soilcl1-4 per layer; 3: isltyp); drivers/mpas/WaterVarInTransferMod.F90:223-235 (3: soilcomp's sand and clay through PedoTransferSR2006 when pedo = 1); mpas_atmphys_lsm_noahmpinit.F:309-320 (soilcomp, soilcl1-4 read only when soil > 1; RG's static file has them) |
| pedo | 1 (any other value: no pedotransfer) | drivers/mpas/WaterVarInTransferMod.F90:230 (only with soil 3) |
| infdv | 1, 2, 3 | RunoffSurfaceDynamicVicMod.F90:102-106 (only with runsrf 8) |
| crop, irr, irrm, tdrn | 0 only | mpas_atmphys_lsm_noahmpinit.F:208-212 (`physics_error_fatal`) |

Not run here:
- runsrf 8 (and so infdv): RunoffSurfaceDynamicVicMod.F90 reads the local DepthYTmp before setting it when the
  infiltration capacity is below the water input, so its result is not defined.
- runsub 5 (and its SoilMoistureToWT, SoilMoistureEqui, ShallowWaterTableMMF): MPAS never calls
  NoahmpGroundwaterInitMain and never reads the MMF fields (fdepth, eqzwt, rivercond, smoiseq), which stay at
  undefined_real (-9999).
- soil 4, crop, irr, irrm, tdrn: MPAS stops at init.

## Why the options of one case can run together

Each option switches its own statements; none turns off the code of another, so no value masks another: the
vegetation options select LAI and the vegetation fraction (dveg), the stomatal resistance (crs), the soil-moisture
factor of transpiration (btr) and the ground evaporation resistance (rsf); the runoff options the surface runoff
(runsrf) and the drainage / groundwater (runsub), both called on every land point every step; sfc the exchange
coefficients of both the vegetated and the bare part; frz and inf the frozen-soil water; rad, alb, snf, tksno, tbot,
stc and gla their own radiation, snow, temperature and glacier statements; soil the soil category per layer and its
parameters. runsrf and runsub are set to the same value where MPAS's driver expects it
(ConfigVarInTransferMod.F90:161: a warning, no change), except RGNMD (runsrf 5, TOPMODEL with the MMF water table,
over runsub 3: runsub 5 is not run) and RGNMG (runsub 8 over runsrf 3: runsrf 8 is not run).
