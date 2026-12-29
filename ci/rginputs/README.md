# Changed input files, the aerosols' climatology, and streams that no reference has

Definitions: from `twelve_steps` on in `ci/cases.py`. None has run.

**Changed input files.** One run of 12 steps without a restart; the states after steps 1, 2 and 10 stay. MPAS itself is unchanged.

| Case | Base | Change | The job fails if |
| --- | --- | --- | --- |
| RGNOSST, RGCPNOSST | RGN, RGCPN | the init file has no `sst`; MPAS warns and starts with 0 | `sst` is not 0 at the start |
| RGCDF1, RGCDF2 | RGN | the init file in NetCDF's classic format and in the one with 64-bit offsets | the file does not begin with `CDF\001` or `CDF\002` |
| RGSOIL5, RGSOIL6, RGSOIL7, RGSOIL8, RGCPSOIL8 | RGN, RGCPN | 5 to 8 layers in the ground | the checkpoint has another number, or the lowest layer's temperature did not change |
| RGNMPRUC, RGNMPRUCD10 | RGNMP | Noah-MP's table with `SLTYPE = "STAS_RUC"`, at 720 and 600 s | the table has no such place, or more than one |
| RGNMTEXTRA, RGNMTORDER, RGNMTUNUSED | RGNMP | the table with a group that nothing reads, with two groups exchanged, with a changed value of the set not in use | the same |
| RGOVSW, RGCPOVSW | RGOV, RGCPOV | the history holds `xtime` and `swdnb` only, every 4 of 20 steps | `swdnb` is 0 everywhere at a time after the start |

init_atmosphere makes four soil layers and stops with any other number, so `rewrite_init` adds them to its file: each 0.5 m thick, with the temperature and the water of the fourth. The atmosphere takes the
number from the file. This is a test of the program, not a soil of any place.

RGNMTEXTRA, RGNMTORDER and RGNMTUNUSED must give what RGNMP gives: MPAS opens the table anew for each group and reads it by its name. Their states after steps 1, 2 and 10 can be compared with RGNMP's.

**Aerosols.** RGCPTHAW and RGCPTHAI are RGTHAW and RGTHAI with `convection_permitting` and 600 s: 6 h, the checkpoint at 03:10, the restart run from it.

**Streams.**

| Case | Base | Streams | Runs |
| --- | --- | --- | --- |
| RGPOHG | RGTHAG | `ci/rgpo` | 24 steps, and 24 from step 12 |
| RGPOHR | RGTHA | `ci/rgpo` | 12 steps, and 5 from step 7 |
| RGPOK, RGPOCU, RGCPPOK, RGCPPOCU | RGKF, RGOSCU, RGCPKF, RGCPOSCU | `ci/rgpop4` | 24 steps |
| RGPOM60, RGPOPM120 | RG60, RGCP120 | `ci/rgpop4` | 12 steps |

RGPOHG and RGPOHR fail if an aerosol's optical depth is 0 at the end of a run. The cases with `ci/rgpop4`'s streams fail if a stream lacks a time or has a value that is not finite; the number of their
variables is printed, since it is not known before. RGPOM60 has one trial, in a job of its own; its disk and RGPOPM120's swap are estimates.
