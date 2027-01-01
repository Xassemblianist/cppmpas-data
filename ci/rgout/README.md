# The clock's ends, the alarm of the physics diagnostics and the dynamics' own arrays

Each case is its base with the streams and clock below, one rank, a few steps. `ci/cases.py` (`CLOCK_ENDS`, `DIAG_ALARMS`, `DYNAMICS_FIELDS`) defines them,
`validate_outputs` checks that MPAS did what the case is for.

## Clock: `output` and `diagnostics` every step, `first` at `initial_only`, `last` at `final_only`

| Case | Base | `config_run_duration` | `config_stop_time` | MPAS (`mpas_atm_core.F:329-357`, `mpas_timekeeping.F`) |
|---|---|---|---|---|
| `RGZERO`, `RGLZERO` | RGR, RGL | 0 | none | no step; the four streams once at the start; RGLZERO reads the first boundary record |
| `RGEQUAL` | RGR | none | the start | the same |
| `RGEQUALR` | RGR's checkpoint at 01:00, `config_start_time = 'file'` | none | the start | no step; `first` and `last` alone |
| `RGWARN` | RGR | 600 s | 1200 s | one step and a warning: the duration counts |
| `RGOVER`, `RGDOVER` | RGR | none, 1 s | 1 s, none | one whole step of 600 s; `last.$s.nc` has the clock's end in its name (`last.01.nc`) and 600 s in `xtime` |

## Physics diagnostics: four steps, the radar and humidity fields in the stream `state`

The alarm rings at the shorter of the intervals of `output` and `diagnostics`, or at the one there is (`mpas_atmphys_manager.F:615-644`); between two rings the arrays stay.
`RG` (WSM6), `RGCP` (Thompson), `RGCPTHA` (aerosol-aware Thompson), each with the tails:

| Tail | `output` | `diagnostics` | `state` |
|---|---|---|---|
| `AUX`, `AUXREV`, `AUXSAME` | 2, 3, 2 steps | 3, 2, 2 steps | every step |
| `AUXOFF`, `AUXDIA`, `AUXNONE` | 2 steps, none, none | none, 2 steps, none | every step |
| `AUXONCE` | 2 steps | 3 steps | `final_only` |
| `MAX` | every step | none | every step, without `w_velocity_max` |

## The dynamics' arrays: two steps, one file with the start and both steps

| Case | Base | Fields |
|---|---|---|
| `RGHIST` | RG | the coefficients of the vertical solver, the saved state, the averaged fluxes, the tendencies, `east` and `north`; `tend_w_pgf` and `tend_w_buoy` are never assigned |
| `RGIAUH` | RGIAU | `u_amb`, `rho_amb`, `theta_amb` |
| `RGNGWOUT` | RGNGW | `LATS`, `DAYS`, `ABSMF`: the table of the non-stationary gravity wave drag, without a time, with the dimensions of its own file |
| `RGLHIST` | RGL | the eight `lbc_*` tendencies: zero at the start |
| `SCLESH`, `SCTKEH` | SCLES, SCTKE | `bn2`, the eddy viscosities, `prandtl_3d_inv` (Smagorinsky never assigns it) |

`RGINACTD`, `RGINACTR` (not run yet): `RGAUX` with `packages="iau"` on `diagnostics` or `restart` and `config_IAU_option = 'off'`: no file is
written, but the alarm of `diagnostics` still sets `refl10cm_1km_max` back, and that of `restart` still writes `restart_timestamp`
(`mpas_atm_core.F:879-902`; the packages are looked at in the write alone, `mpas_stream_manager.F:3135-3138`). `RGINACTD`'s `diagnostics` lists
`w_velocity_max`, which else only the stream `late` has, at the end: it holds the last step's maximum. `RGRECDIA`: `output` every 4 steps,
`diagnostics` every 2 with `record_interval` of one, the interval of the physics' diagnostics (`mpas_atmphys_manager.F:615-645`).
