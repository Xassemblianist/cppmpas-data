# RGNL*, RGCPNL*: vertical level counts other than 55

RG24's (`RGNL<levels>`, `mesoscale_reference`) and RGCP24's (`RGCPNL<levels>`, `convection_permitting`) packages with another
`config_nvertlevels` in `namelist.init_atmosphere`. `namelist.atmosphere`, the streams, the mesh (x1.10242), the first
guess and `config_dt` = 600 s are RG24's.

| Levels | Model top | Remainder by 2 / by 4 | Why |
| --- | --- | --- | --- |
| 26 | 30 km | 0 / 2 | init_atmosphere's default count; below 33, the count from which the single build vectorises the Exner loop of `atm_init_coupled_diagnostics` |
| 41 | 25 km | 1 / 1 | the count MPAS's 41-level vertical grid was made for; a lower top, so more layers above it in the longwave radiation |
| 41 (`RGNL41T30`, `RGCPNL41T30`) | 30 km | 1 / 1 | the same count under the default top |
| 54 | 30 km | 0 / 2 | the remainder 2 above 33 levels; below 55, MPAS's 41-level grid coefficients |
| 55 | 25 km | 1 / 3 | RG24's count with the lower top alone |
| 80 | 40 km | 0 / 0 | the remainder 0; a higher top, so fewer layers above it |
| 100 | 30 km | 0 / 0 | the most levels CPPMPAS's column work arrays hold for both suites |

RG24 and RGCP24 themselves (55 levels, 30 km) have the remainder 1 by 2 and 3 by 4. With `config_tc_vertical_grid` MPAS
takes other stretching coefficients from 55 levels up (`mpas_init_atm_cases.F:3124-3132`). `config_hybrid_top_z` is
set to the model top, as in RG.

Runs: steps 0-10 with the bisection and initdump streams, a 24 h forecast with history and diagnostics every 3 h and the
checkpoint at 12:00, and the restart phase from it to 24:00. `RGNL41P48` and `RGCPNL41P48` make every model run on
RGNP48's 48 blocks (one of every size from 1 to 40 cells, eight of 1177 or 1178; `ci/rgpn/README.md`).

`RGNL41M120` and `RGCPNL41M120` are the 41 levels to 30 km on NCAR's 120-km quasi-uniform mesh x1.40962: RG120's and RGCP120's
package (`ci/rg120/README.md`, `config_dt` = 720 s, `config_len_disp` = 120000 m) with `config_nvertlevels` = 41. Steps 0-10, a 6 h
forecast with history and diagnostics every 3 h and the checkpoint at 03:00, and the restart phase from it to 06:00 with
output every hour. RGNL41T30 and RGCPNL41T30 differ from them in the mesh and what follows from it (time step, diffusion length).

`RGNL41T30P4`, `RGNL80T30P4`, `RGCPNL41T30P4` and `RGCPNL80T30P4` are 41 and 80 levels to 30 km with every model run on RGP4's four
ranks. (`RGNL80T30` and `RGCPNL80T30`, the same on one rank, are their base.)

`RGCPF06L80` is RGCPF06 (`convection_permitting` on a limited area of 6 km cells, `ci/rgcpf/README.md`) with 80 levels to its 30 km, in
the initial state and in the boundary files: steps 0-10, a 12 h forecast with the checkpoint at 05:00 and the restart phase from it.

## SCNL26, SCNL45, SCNL63: Kessler

SC's package (the supercell, Kessler, no physics suite, 40 levels) with `config_nvertlevels` = 26, 45 and 63, the remainders
2, 1 and 3 by 4 (SC's 40: 0); 26 is below the 33 levels of the single build's Exner loop. Steps and forecast are SC's.

## SCSED: Kessler's split sedimentation

SC's rain falls at most a small part of a layer in its 3 s step, so Kessler never splits its sedimentation there. SCSED is SC with
every distance of its mesh times 20 (11 km cells, `scale_plane`), `config_dt` = 60 s and `config_len_disp` times 20, and rain in the initial
state: 15 g/kg up to 12 km, 1 g/kg at 20 km, falling to nothing 300 km from the centre (`make_rain`, applied to init_atmosphere's
output before the first model run). MPAS itself is unchanged. The forecast ends after 15 minutes (history
every 5, checkpoint at 00:08): later the updraft is too fast for the step (over 20 m/s after 25 minutes) and MPAS crashes. SCSED26, SCSED45 and SCSED63 are the same with other level counts.
