# Changed input files, the aerosols' climatology, and streams that no reference has

Definitions: from `twelve_steps` on in `ci/cases.py`. None has run.

**Changed input files.** One run of 12 steps without a restart; the states after steps 1, 2 and 10 stay. MPAS itself is unchanged.

| Case | Base | Change | The job fails if |
| --- | --- | --- | --- |
| RGNOSST, RGCPNOSST | RGN, RGCPN | the init file has no `sst`; MPAS warns and starts with 0 | `sst` is not 0 at the start |
| RGCDF1, RGCDF2 | RGN | the init file in NetCDF's classic format and in the one with 64-bit offsets | the file does not begin with `CDF\001` or `CDF\002` |
| RGSOIL5, RGSOIL6, RGSOIL7, RGSOIL8, RGCPSOIL8 | RGN, RGCPN | 5 to 8 layers in the ground | the checkpoint has another number, or the temperature of one of MPAS's four layers or of the lowest one did not change in more than half of the land (the added layers between start with one temperature and may stay) |
| RGNMPRUC, RGNMPRUCD10 | RGNMP | Noah-MP's table with `SLTYPE = "STAS_RUC"`, at 720 and 600 s | the table has no such place, or more than one |
| RGNMTEXTRA, RGNMTORDER, RGNMTUNUSED | RGNMP | the table with a group that nothing reads, with two groups exchanged, with a changed value of the set not in use | the same |
| RGOVSW, RGCPOVSW | RGOV, RGCPOV | the history holds `xtime` and `swdnb` only, every 4 of 20 steps | `swdnb` is 0 everywhere at a time after the start |

**RGLW14** (RGN, 12 steps, the history every 6 with `plrad` in it): RRTMG's longwave adds max(nint(p / 4 hPa), 1) layers above the model's top (`module_ra_rrtmg_lw.F:11822`). RG's top at 30 km has 7 to 13 hPa, so 2 or 3
layers. `scale_columns` multiplies the pressure and the density of each column by exp(a + b sin(latitude)), which keeps the hydrostatic balance, so that some columns get 1 layer (below 6 hPa) and others 4 (from 14 hPa).
Where the factor is above 1 the water vapour is divided by it. The surface pressure and the climate are no real place's; the wind is not adjusted to the new pressure gradient. The job fails if the change disturbs the balance, or if
no cell has 1 or none has 4 layers in the changed file and after steps 6 and 12. MPAS may be unstable; then there is no reference.

init_atmosphere makes four soil layers and stops with any other number, so `rewrite_init` adds them to its file: each 0.5 m thick, with the temperature and the water of the fourth. The atmosphere takes the
number from the file. `dz` stays 0 in all layers: MPAS 8.4.2 writes it and sets it nowhere, and the atmosphere does not read it. This is a test of the program, not a soil of any place.

RGNMTEXTRA, RGNMTORDER and RGNMTUNUSED must give what RGNMP gives: MPAS opens the table anew for each group and reads it by its name. Their states after steps 1, 2 and 10 can be compared with RGNMP's.
No job checks this, nor that RGNMPRUC differs. The comparisons, once the cases are published, each in both precisions:

| Left | Right | Files | Must be |
| --- | --- | --- | --- |
| RGNMTEXTRA, RGNMTORDER, RGNMTUNUSED | RGNMP (`mpas842-*-rgnmp-002`) | the states after steps 1, 2 and 10 | the same in every variable |
| RGNMPRUC | RGNMP | the same | different after step 10 |

RGNMPRUCD10 has no partner: RGNMP has no reference with 600 s. It takes the same table as RGNMPRUC. The left cases hold these states in `forecast/`, RGNMP in `steps/`, and the other files differ in length:
`refcompare` as it is compares whole cases, so these pairs need a comparison of the three files alone.

**Aerosols.** RGCPTHAW and RGCPTHAI are RGTHAW and RGTHAI with `convection_permitting` and 600 s: 6 h, the checkpoint at 03:10, the restart run from it.

**Streams.**

| Case | Base | Streams | Runs |
| --- | --- | --- | --- |
| RGPOHG | RGTHAG | `ci/rgpo` | 24 steps, and 24 from step 12 |
| RGPOHR | RGTHA | `ci/rgpo` | 12 steps, and 5 from step 7 |
| RGPOK, RGPOCU, RGCPPOK, RGCPPOCU | RGKF, RGOSCU, RGCPKF, RGCPOSCU | `ci/rgpop4` | 24 steps |
| RGPOM60, RGPOPM120 | RG60, RGCP120 | `ci/rgpop4` | 12 steps |

All of them fail if a stream lacks a time or has a value that is not finite. RGPOHG and RGPOHR fail if an aerosol's optical depth is 0 after the first record of `pool` or in `fin`, the end of the run: RGPOHR's restart run
ends one step after its last `pool` record. The others fail if `rucuten_Edge` is missing or not as the convection scheme leaves it: MPAS always writes it, but only the two Tiedtke schemes fill it
(`mpas_atmphys_todynamics.F:450-463`), so here it is not 0 in RGPOM60 only. With Kain-Fritsch and Grell-Freitas there must be convective rain at the end, with the convection off none. the number of their
variables is printed, since it is not known before. RGPOM60 has one trial, in a job of its own; its disk and RGPOPM120's swap are estimates.
